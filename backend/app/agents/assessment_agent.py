from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
from typing import Any
import uuid
from bson import ObjectId
import httpx
from dotenv import load_dotenv
from app.agents.planner_agent import infer_learner_level
from app.database import db, progress_collection
from app.services.rag_engine import CHAPTER_TOPIC_MAP

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"

EXCLUDED_MODEL_KEYWORDS = (
    "whisper", "tts", "guard", "safeguard", "embed", "moderation", "vision",
)

LEVEL_STATE_PROFILES: dict[str, dict[str, Any]] = {
    "beginner": {
        "inferred_level": "beginner",
        "learning_pace": "guided_slow",
        "hint_scaffolding": "high",
        "question_cognitive_depth": "foundational",
        "dominant_depth": "level_1",
    },
    "intermediate": {
        "inferred_level": "intermediate",
        "learning_pace": "moderate",
        "hint_scaffolding": "moderate",
        "question_cognitive_depth": "applied",
        "dominant_depth": "level_2",
    },
    "advanced": {
        "inferred_level": "advanced",
        "learning_pace": "fast",
        "hint_scaffolding": "low",
        "question_cognitive_depth": "analytical",
        "dominant_depth": "level_3",
    },
}


def _clean_plain_text(raw: str) -> str:
    txt = str(raw or "")
    txt = re.sub(r"\\text\{([^}]*)\}", r"\1", txt)
    txt = re.sub(r"\\frac\{([^}]*)\}\{([^}]*)\}", r"(\1) / (\2)", txt)
    txt = txt.replace("\\[", "").replace("\\]", "").replace("\\(", "").replace("\\)", "")
    txt = txt.replace("\\times", "x").replace("\\cdot", "x").replace("\\minus", "-")
    txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", txt)
    txt = re.sub(r"__([^_]+)__", r"\1", txt)
    txt = re.sub(r"`([^`]+)`", r"\1", txt)
    txt = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", txt)
    txt = txt.replace("**", "").replace("##", "")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _strip_br_tags(text: str) -> str:
    return re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)


def _extract_json_object(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    match = re.search(r"\{[\s\S]*\}", cleaned)
    if not match:
        raise ValueError("Model response did not contain a valid JSON object.")
    return json.loads(match.group(0), strict=False)


def _build_ask_quiz_variety_instruction(level: str) -> str:
    """
    Used ONLY in Ask CRAFT interactive quizzes (chat-based).
    """
    if level == "beginner":
        return (
            "QUESTION VARIETY FOR BEGINNER:\n"
            "Pick ONE of the following question types:\n"
            "- 4-option MCQ (A, B, C, D) about basic C++ syntax or fundamental concepts\n"
            "- Output prediction: show a simple 5-8 line C++ snippet and ask what it prints\n"
            "- Fill-in-the-blank: show a short snippet with one missing keyword/operator\n"
            "Keep the question simple and beginner-friendly."
        )
    if level == "intermediate":
        return (
            "QUESTION VARIETY FOR INTERMEDIATE:\n"
            "Pick ONE of the following question types:\n"
            "- 4-option MCQ (A, B, C, D) testing a C++ concept or common pitfall\n"
            "- Output prediction: show a 10-18 line snippet with loops, conditionals, or functions\n"
            "- Scenario-based question: describe a practical requirement and ask which C++ construct fits best\n"
            "- Debug challenge: show a short snippet with one bug and ask the student to spot it"
        )
    return (
        "QUESTION VARIETY FOR ADVANCED:\n"
        "Pick ONE of the following question types:\n"
        "- Scenario-based design problem requiring deeper C++ reasoning\n"
        "- Subtle bug / optimization challenge: show code with a boundary flaw or inefficiency\n"
        "- Edge-case analysis: show code and ask what happens on boundary inputs or undefined behavior"
    )


def _build_workspace_coding_calibration(level: str) -> str:
    """
    Used ONLY in Practice Workspace coding challenge generation.
    Always produces a runnable std::cin -> std::cout C++20 task calibrated to the student's tier.
    """
    if level == "beginner":
        return (
            "WORKSPACE CODING CHALLENGE CALIBRATION (BEGINNER):\n"
            "- The student writes a complete C++ program reading from std::cin and printing to std::cout.\n"
            "- Keep logic simple: 1 or 2 clear inputs, one straightforward formula or basic condition, no tricky edge traps."
        )
    if level == "intermediate":
        return (
            "WORKSPACE CODING CHALLENGE CALIBRATION (INTERMEDIATE):\n"
            "- The student writes a complete C++ program reading from std::cin and printing to std::cout.\n"
            "- Use practical multi-step logic (2-3 inputs, branching, loops, arrays/vectors, or helper functions)."
        )
    return (
        "WORKSPACE CODING CHALLENGE CALIBRATION (ADVANCED):\n"
        "- The student writes a complete C++ program reading from std::cin and printing to std::cout.\n"
        "- Design an analytical problem with structured constraints, boundary/edge-case handling, and clean algorithmic logic."
    )


class AssessmentAgent:
    """
    Assessment Agent (The Examiner / Mastery Tracker):
    - Generates level-calibrated interactive quizzes in Ask CRAFT and runnable C++20
      coding challenges in Practice Workspace.
    - Updates topic-wise mastery scores in `progress` and dynamically promotes/demotes
      the student's 3-tier level ('beginner', 'intermediate', 'advanced') in MongoDB.
    """

    def _get_api_key(self) -> str:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        return (os.getenv("GROQ_API_KEY") or "").strip().strip('"').strip("'")

    async def _discover_available_models(self, api_key: str) -> list[str]:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        configured = (os.getenv("GROQ_MODEL") or "").strip().strip('"').strip("'")

        discovered: list[str] = []
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.get(
                    GROQ_MODELS_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code == 200:
                    for item in resp.json().get("data", []):
                        mid = str(item.get("id") or "").strip()
                        if not mid:
                            continue
                        low = mid.lower()
                        if any(bad in low for bad in EXCLUDED_MODEL_KEYWORDS):
                            continue
                        discovered.append(mid)
        except Exception:
            pass

        preferred_order = [
            configured,
            "llama-3.3-70b-versatile",
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3-32b",
            "meta-llama/llama-4-scout-17b-16e-instruct",
            "gemma2-9b-it",
        ]

        ordered: list[str] = []
        if discovered:
            for pref in preferred_order:
                if pref and pref in discovered and pref not in ordered:
                    ordered.append(pref)
            for mid in discovered:
                if mid not in ordered:
                    ordered.append(mid)
        else:
            for pref in preferred_order:
                if pref and pref not in ordered:
                    ordered.append(pref)

        return ordered[:6]

    def build_ask_quiz_messages(
        self,
        original_query: str,
        plan: dict,
        chunks: list[dict],
        chat_history: list[dict],
        session_language: str,
        learner_state: dict | None = None,
    ) -> list[dict[str, str]]:
        learner_state = learner_state or {}
        level = plan.get("inferred_level") or infer_learner_level(learner_state)

        context_blocks = [
            f"[Syllabus Reference {i}: {ch.get('title', 'Curriculum')}]\n{ch.get('content', '')}"
            for i, ch in enumerate(chunks[:4], start=1)
        ]
        grounded_context = "\n\n---\n\n".join(context_blocks)

        variety_instruction = _build_ask_quiz_variety_instruction(level)

        system_prompt = (
            "You are CRAFT's Assessment Agent (The Examiner / Mastery Tracker), grounded in the verified C++ curriculum below.\n"
            "NEVER use raw HTML tags like `<br>` or `<b>`, and NEVER begin with meta-announcements.\n"
            f"{variety_instruction}\n"
            f"**Task Structure:** {plan['structure_hint']}\n"
            f"**Language & Adaptation:** {plan['adaptation_directive']}\n\n"
            f"RETRIEVED SYLLABUS CONTEXT:\n{grounded_context}"
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        recent_turns = chat_history[-4:]
        for idx, turn in enumerate(recent_turns):
            role = turn.get("role")
            content = _strip_br_tags((turn.get("content") or "").strip())
            if role in ("user", "assistant") and content:
                is_latest_turn = idx == len(recent_turns) - 1
                limit = 3600 if is_latest_turn else 1600
                messages.append({"role": role, "content": content[-limit:]})

        user_msg_content = original_query.strip()
        if session_language == "Roman Urdu":
            user_msg_content = f"{user_msg_content}\n(Reply strictly in Roman Urdu)"

        messages.append({"role": "user", "content": user_msg_content})
        return messages

    @staticmethod
    def _level_guidance(
        learner_state: dict | None,
        diagnostic_profile: dict | None = None,
    ) -> tuple[str, str, str]:
        level = infer_learner_level(learner_state)
        weak_tags = [
            item.get("tag", "")
            for item in (diagnostic_profile or {}).get("recurring_error_tags", [])
            if item.get("tag")
        ]
        weakness_clause = (
            f" Reinforce concepts related to recent student error tags: {', '.join(weak_tags[:2])}."
            if weak_tags
            else ""
        )

        if level == "advanced":
            tier = "Advanced"
            rule = (
                "Design an ADVANCED analytical coding problem with structured constraints, edge-case handling, "
                "and deeper chapter concepts while keeping instructions unambiguous."
                + weakness_clause
            )
        elif level == "intermediate":
            tier = "Intermediate"
            rule = (
                "Design an INTERMEDIATE practical coding problem using 2-3 inputs, branching/loops/arrays/functions "
                "appropriate for the chapter, and clear real-world logic."
                + weakness_clause
            )
        else:
            tier = "Beginner"
            rule = (
                "Keep the coding problem SIMPLE and BEGINNER-FRIENDLY: use only 1 or 2 clear integer/number inputs, "
                "one straightforward formula or step, no unit-conversion traps, and a clear output."
                + weakness_clause
            )

        return level, f"{tier} Level", rule

    async def generate_personalized_challenge(
        self,
        chapter_index: int,
        rag_chunks: list[dict],
        learner_state: dict | None = None,
        diagnostic_profile: dict | None = None,
        exclude_titles: list[str] | None = None,
    ) -> dict[str, Any]:
        meta = CHAPTER_TOPIC_MAP.get(chapter_index, CHAPTER_TOPIC_MAP[1])
        chapter_title = meta["title"]
        track = meta["track"]
        topics = meta.get("topics", [])
        exclude_titles = exclude_titles or []

        level_key, level_label, level_rule = self._level_guidance(
            learner_state, diagnostic_profile
        )
        api_key = self._get_api_key()

        if not api_key or api_key.startswith("yahan_"):
            raise ValueError(
                "GROQ_API_KEY is missing in backend/.env. Please add your active Groq API key and restart the backend server."
            )

        workspace_calibration = _build_workspace_coding_calibration(level_key)
        focus_topic = random.choice(topics) if topics else chapter_title
        unique_seed = uuid.uuid4().hex[:8]

        context_text = "\n\n".join(
            f"[{c.get('title', 'Lesson')}]\n{c.get('content', '')[:550]}"
            for c in rag_chunks[:3]
        )

        avoid_block = ""
        if exclude_titles:
            formatted_prev = ", ".join(f'"{t}"' for t in exclude_titles[-15:])
            avoid_block = (
                f"\nDo NOT repeat or imitate these previous challenge titles: [{formatted_prev}]. "
                "Create a completely fresh everyday scenario.\n"
            )

        system_prompt = (
            "You are CRAFT's Assessment Agent (The Examiner / Mastery Tracker). "
            "You generate runnable C++20 coding challenges calibrated to the student's level and chapter.\n"
            "Write all text in clean plain English (NO markdown **, NO ##, NO LaTeX).\n"
            f"{workspace_calibration}\n"
            "Respond with ONLY a valid JSON object."
        )

        user_prompt = (
            f"Target Chapter {chapter_index}: {chapter_title} ({track})\n"
            f"Sub-Topic: {focus_topic} (Seed: {unique_seed})\n"
            f"Difficulty Tier: {level_label}\n"
            f"Mastery Calibration Rule: {level_rule}\n"
            f"{avoid_block}\n"
            "Return ONLY a JSON object with these exact keys:\n"
            "{\n"
            '  "title": "Short clear challenge title",\n'
            '  "problem_statement": "Clear 2-4 sentence description with exact simple rule/formula",\n'
            '  "input_format": "Exact description of inputs read via std::cin",\n'
            '  "output_format": "Exact description of output printed via std::cout",\n'
            '  "sample_stdin": "Concrete sample input (e.g. 150 20)",\n'
            '  "expected_stdout": "Exact expected output for sample_stdin",\n'
            '  "hidden_stdin": "Second distinct test input",\n'
            '  "hidden_expected_stdout": "Exact expected output for hidden_stdin",\n'
            '  "edge_case_note": "One short sentence on a simple edge case",\n'
            '  "reference_solution_cpp": "Complete clean compilable C++20 code"\n'
            "}\n\n"
            f"SYLLABUS CONTEXT:\n{context_text}"
        )

        models_to_try = await self._discover_available_models(api_key)
        last_error = "Unknown Groq API error"

        for model_name in models_to_try:
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.post(
                        GROQ_CHAT_URL,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model_name,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            "temperature": 0.75,
                            "max_tokens": 1600,
                        },
                    )
                    if resp.status_code != 200:
                        last_error = f"HTTP {resp.status_code} on {model_name}: {resp.text[:200]}"
                        continue

                    raw = (
                        resp.json()
                        .get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", "")
                    )
                    parsed = _extract_json_object(raw)

                    title = _clean_plain_text(parsed.get("title") or "")
                    problem_statement = _clean_plain_text(parsed.get("problem_statement") or "")
                    if not title or not problem_statement:
                        last_error = f"Incomplete JSON from {model_name}"
                        continue

                    return {
                        "chapter_index": chapter_index,
                        "chapter_title": chapter_title,
                        "track": track,
                        "adapted_pace": level_label,
                        "adapted_level": level_key,
                        "title": title,
                        "problem_statement": problem_statement,
                        "input_format": _clean_plain_text(parsed.get("input_format") or ""),
                        "output_format": _clean_plain_text(parsed.get("output_format") or ""),
                        "sample_stdin": str(parsed.get("sample_stdin") or "").strip(),
                        "expected_stdout": str(parsed.get("expected_stdout") or "").strip(),
                        "hidden_stdin": str(parsed.get("hidden_stdin") or "").strip(),
                        "hidden_expected_stdout": str(parsed.get("hidden_expected_stdout") or "").strip(),
                        "edge_case_note": _clean_plain_text(parsed.get("edge_case_note") or ""),
                        "reference_solution_cpp": str(parsed.get("reference_solution_cpp") or "").strip(),
                    }
            except Exception as exc:
                last_error = f"{model_name}: {exc}"
                continue

        raise ValueError(f"Personalized Challenge Generation failed ({last_error}).")

    async def update_mastery_from_execution(
        self,
        current_user: dict,
        chapter_index: int,
        status_verdict: str,
        error_tags: list[str] | None = None,
    ) -> dict[str, Any]:
        raw_id = current_user.get("_id")
        oid = (
            ObjectId(raw_id)
            if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
            else raw_id
        )
        passed = status_verdict == "passed"
        now = datetime.now(timezone.utc)

        if chapter_index not in CHAPTER_TOPIC_MAP:
            return {"updated": False, "chapter_index": chapter_index}

        try:
            progress_doc = await progress_collection.find_one(
                {"user_id": {"$in": [oid, str(raw_id)]}}
            )
            if not progress_doc:
                return {"updated": False, "chapter_index": chapter_index}

            chapters = progress_doc.get("chapters", [])
            target_rec = next(
                (c for c in chapters if int(c.get("chapter_index", 0)) == chapter_index),
                None,
            )
            if not target_rec:
                return {"updated": False, "chapter_index": chapter_index}

            prev_attempts = int(target_rec.get("workspace_attempts", 0)) + 1
            prev_passed = int(target_rec.get("workspace_passed", 0)) + (1 if passed else 0)
            prev_score = int(target_rec.get("workspace_mastery_score", 0))

            delta = 25 if passed else -5
            new_score = max(0, min(100, prev_score + delta))

            await progress_collection.update_one(
                {"_id": progress_doc["_id"], "chapters.chapter_index": chapter_index},
                {
                    "$set": {
                        "chapters.$.workspace_attempts": prev_attempts,
                        "chapters.$.workspace_passed": prev_passed,
                        "chapters.$.workspace_mastery_score": new_score,
                        "chapters.$.last_error_tags": (error_tags or [])[:4],
                        "chapters.$.last_practiced_at": now,
                        "updated_at": now,
                    }
                },
            )
            return {
                "updated": True,
                "chapter_index": chapter_index,
                "workspace_mastery_score": new_score,
                "workspace_attempts": prev_attempts,
                "workspace_passed": prev_passed,
            }
        except Exception:
            return {"updated": False, "chapter_index": chapter_index}

    async def update_learner_level_from_performance(
        self,
        current_user: dict,
        consecutive_pass_count: int,
        consecutive_fail_count: int,
    ) -> dict[str, Any]:
        """
        Automatically promotes/demotes the student's 3-tier level ('beginner', 'intermediate', 'advanced')
        after 3 consecutive passes or 3 consecutive failures, persisting to BOTH `users.learner_state`
        and `learning_profile` in MongoDB.
        """
        raw_id = current_user.get("_id")
        oid = (
            ObjectId(raw_id)
            if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
            else raw_id
        )
        learner_state = current_user.get("learner_state", {})
        current_level = infer_learner_level(learner_state)

        tier_order = ["beginner", "intermediate", "advanced"]
        idx = tier_order.index(current_level)
        new_level = current_level
        direction = None

        if consecutive_pass_count >= 3 and idx < 2:
            new_level = tier_order[idx + 1]
            direction = "promoted"
        elif consecutive_fail_count >= 3 and idx > 0:
            new_level = tier_order[idx - 1]
            direction = "supported"

        if new_level == current_level:
            return {
                "level_updated": False,
                "old_level": current_level,
                "new_level": current_level,
            }

        profile_cfg = LEVEL_STATE_PROFILES[new_level]
        now_iso = datetime.now(timezone.utc).isoformat()
        reason = (
            f"Promoted from {current_level.title()} to {new_level.title()} after 3 consecutive verified passes."
            if direction == "promoted"
            else f"Adapted from {current_level.title()} to {new_level.title()} guided mode after 3 consecutive failed attempts."
        )

        users_coll = db["users"]
        learning_profile_coll = db["learning_profile"]

        try:
            await users_coll.update_one(
                {"_id": oid},
                {
                    "$set": {
                        "learner_state.inferred_level": profile_cfg["inferred_level"],
                        "learner_state.learning_pace": profile_cfg["learning_pace"],
                        "learner_state.hint_scaffolding": profile_cfg["hint_scaffolding"],
                        "learner_state.question_cognitive_depth": profile_cfg["question_cognitive_depth"],
                        "learner_state.question_profile.dominant_depth": profile_cfg["dominant_depth"],
                        "learner_state.last_level_adapted_at": now_iso,
                        "learner_state.last_adaptation_reason": reason,
                    }
                },
            )
            await learning_profile_coll.update_one(
                {"user_id": {"$in": [oid, str(raw_id)]}},
                {
                    "$set": {
                        "inferred_level": profile_cfg["inferred_level"],
                        "learning_pace": profile_cfg["learning_pace"],
                        "hint_scaffolding": profile_cfg["hint_scaffolding"],
                        "question_cognitive_depth": profile_cfg["question_cognitive_depth"],
                        "question_profile.dominant_depth": profile_cfg["dominant_depth"],
                        "last_level_adapted_at": now_iso,
                        "last_adaptation_reason": reason,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
        except Exception:
            pass

        return {
            "level_updated": True,
            "direction": direction,
            "old_level": current_level,
            "new_level": new_level,
            "reason": reason,
        }

    def summarize_diagnostic_profile(
        self, submissions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        tag_counts: dict[str, int] = {}
        total_runs = len(submissions)
        passed_runs = 0

        for sub in submissions:
            if sub.get("status_verdict") == "passed":
                passed_runs += 1
            for tag in sub.get("error_tags", []):
                if tag and tag != "clean_execution":
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1

        sorted_weaknesses = sorted(
            tag_counts.items(), key=lambda item: item[1], reverse=True
        )
        return {
            "agent": "Assessment Agent",
            "total_workspace_runs": total_runs,
            "passed_runs": passed_runs,
            "recurring_error_tags": [
                {"tag": tag, "count": count} for tag, count in sorted_weaknesses[:5]
            ],
        }


assessment_agent = AssessmentAgent()