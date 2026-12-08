from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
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

# Chapter Base Mastery Weights (0.60 to 1.00 by curriculum difficulty - internal backend only)
CHAPTER_MASTERY_WEIGHTS: dict[int, float] = {
    1: 0.60,
    2: 0.65,
    3: 0.70,
    4: 0.75,
    5: 0.78,
    6: 0.80,
    7: 0.82,
    8: 0.84,
    9: 0.85,
    10: 0.88,
    11: 0.90,
    12: 0.92,
    13: 0.94,
    14: 0.96,
    15: 0.98,
    16: 0.99,
    17: 1.00,
}

# Beginner never gets full coding/debugging editor tasks; only simple trace/blank tasks.
BEGINNER_PART_B_TYPES = [
    "predict_output",
    "fill_in_the_blanks",
]

ROTATING_PART_B_TYPES = [
    "scenario",
    "predict_output",
    "error_finding",
    "fill_in_the_blanks",
]

CLEAN_CPP_SKELETON = "#include <iostream>\n\nint main() {\n    \n    return 0;\n}"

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


def classify_tier_from_mastery(score: float) -> str:
    """
    Internal Mastery Cutoffs (0.00 - 1.00):
      0.00 - 0.39 -> beginner
      0.40 - 0.75 -> intermediate
      0.76 - 1.00 -> advanced
    """
    if score >= 0.76:
        return "advanced"
    if score >= 0.40:
        return "intermediate"
    return "beginner"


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


def _strip_cpp_comments(code: str) -> str:
    """
    Strips all // line comments and /* */ block comments from C++ code while
    preserving string and character literals so zero bug hints or output clues leak.
    """
    if not code:
        return ""
    pattern = re.compile(
        r'("(?:\\.|[^"\\])*")|(\'(?:\\.|[^\'\\])*\')|(/\*[\s\S]*?\*/)|(//[^\n]*)',
        re.MULTILINE,
    )

    def _replacer(match: re.Match) -> str:
        if match.group(1) or match.group(2):
            return match.group(0)
        return ""

    cleaned = pattern.sub(_replacer, code)
    lines = [ln.rstrip() for ln in cleaned.splitlines()]
    result_lines: list[str] = []
    blank_streak = 0
    for ln in lines:
        if not ln.strip():
            blank_streak += 1
            if blank_streak <= 1:
                result_lines.append("")
        else:
            blank_streak = 0
            result_lines.append(ln)
    return "\n".join(result_lines).strip()


def _normalize_code_for_compare(code: str) -> str:
    stripped = _strip_cpp_comments(code or "")
    return re.sub(r"\s+", "", stripped)


def _question_fingerprint(text: str) -> str:
    value = str(text or "").lower()
    value = re.sub(r"```[\s\S]*?```", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _is_duplicate_question(candidate: str, previous: list[str], threshold: float = 0.78) -> bool:
    candidate_fp = _question_fingerprint(candidate)
    if not candidate_fp:
        return True
    candidate_tokens = set(candidate_fp.split())
    for old in previous:
        old_fp = _question_fingerprint(old)
        if not old_fp:
            continue
        if candidate_fp == old_fp:
            return True
        old_tokens = set(old_fp.split())
        union = candidate_tokens | old_tokens
        jaccard = len(candidate_tokens & old_tokens) / len(union) if union else 1.0
        sequence = SequenceMatcher(None, candidate_fp, old_fp).ratio()
        if max(jaccard, sequence) >= threshold:
            return True
    return False


def _extract_json_object(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    match = re.search(r"\{[\s\S]*\}", cleaned)
    if not match:
        raise ValueError("Model response did not contain a valid JSON object.")
    return json.loads(match.group(0), strict=False)


def _build_allowed_chapters_summary(chapter_index: int | None) -> str:
    if not chapter_index or chapter_index not in CHAPTER_TOPIC_MAP:
        return "Foundational C++ concepts across unlocked chapters."
    allowed = [
        f"Ch {idx}: {CHAPTER_TOPIC_MAP[idx]['title']}"
        for idx in sorted(CHAPTER_TOPIC_MAP.keys())
        if idx <= chapter_index
    ]
    return "; ".join(allowed)


def _build_ask_quiz_variety_instruction(level: str) -> str:
    if level == "beginner":
        return (
            "QUESTION VARIETY FOR BEGINNER:\n"
            "Pick ONE of the following question types:\n"
            "- 4-option MCQ (A, B, C, D) about basic C++ syntax or fundamental concepts\n"
            "- Output prediction: show a simple 4-7 line C++ snippet and ask what it prints\n"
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


def _build_part_b_calibration(part_b_type: str, level: str, is_final_exam: bool = False) -> str:
    level_rules = {
        "beginner": "Keep code very short (4-8 lines), direct 1-step logic, and strictly within the current chapter's taught syntax.",
        "intermediate": "Use practical multi-step logic (14-24 lines) with branching, loops, arrays, or functions.",
        "advanced": "Include deeper C++ semantics, OOP/references, boundary conditions, or optimization.",
    }
    lvl_note = level_rules.get(level, level_rules["beginner"])
    exam_clause = (
        " This is the FINAL CERTIFICATION CAPSTONE CHALLENGE: combine multiple C++ concepts cleanly."
        if is_final_exam and level != "beginner"
        else ""
    )

    if part_b_type == "scenario":
        return (
            f"PART B TYPE = 'scenario' (Runnable C++20 Coding Scenario). {lvl_note}{exam_clause}\n"
            "- Give a realistic mini problem where the student writes a complete C++20 program reading from std::cin and printing to std::cout.\n"
            "- Set `starter_code` ONLY to `#include <iostream>\\n\\nint main() {\\n    \\n    return 0;\\n}` — NEVER write the solution inside `starter_code`.\n"
            "- Provide sample_stdin, expected_stdout, hidden_stdin, hidden_expected_stdout, and complete compilable reference_solution_cpp."
        )
    if part_b_type == "error_finding":
        return (
            f"PART B TYPE = 'error_finding' (Debug & Fix C++20 Code). {lvl_note}\n"
            "- Provide a complete C++20 program in `starter_code` containing 2 deliberate syntax/logic/initialization bugs.\n"
            "- STRICT ANTI-LEAK RULE: NEVER put ANY comments (`//` or `/* */`) anywhere in `starter_code`! `starter_code` MUST be buggy and MUST differ from `reference_solution_cpp`.\n"
            "- Provide the fixed, compilable C++20 program in `reference_solution_cpp` that produces `expected_stdout` on `sample_stdin` and `hidden_expected_stdout` on `hidden_stdin`."
        )
    if part_b_type == "predict_output":
        return (
            f"PART B TYPE = 'predict_output' (Trace & Predict Console Output). {lvl_note}\n"
            "- Provide a complete, self-contained C++20 code snippet (no std::cin needed) in `code_snippet` with ZERO comments.\n"
            "- Set `starter_code` to empty string \"\".\n"
            "- Put the exact console output in `expected_answer` (use \\n if multi-line)."
        )
    return (
        f"PART B TYPE = 'fill_in_the_blanks' (Complete Missing C++ Code). {lvl_note}\n"
        "- Provide a C++20 snippet in `code_snippet` (with ZERO comments) containing 1 blank marked as `____`.\n"
        "- Set `starter_code` to empty string \"\".\n"
        "- Put the exact missing keyword/operator/token in `expected_answer`."
    )


class AssessmentAgent:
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

    async def generate_structured_assessment(
        self,
        chapter_index: int | None,
        rag_chunks: list[dict],
        learner_state: dict | None = None,
        question_count: int = 7,
        include_part_b: bool = True,
        previous_questions: list[str] | None = None,
        previous_part_b_types: list[str] | None = None,
        is_final_exam: bool = False,
    ) -> dict[str, Any]:
        max_q = 15 if is_final_exam else 10
        clamped_count = max(5, min(max_q, int(question_count or (15 if is_final_exam else 7))))
        level_key = infer_learner_level(learner_state)
        previous_questions = [str(q) for q in (previous_questions or []) if str(q).strip()]
        previous_part_b_types = [str(t).strip().lower() for t in (previous_part_b_types or []) if str(t).strip()]

        # Select Part B type strictly based on learner tier:
        # Beginner ONLY gets predict_output or fill_in_the_blanks (never coding/debugging editor).
        selected_part_b_type = None
        if include_part_b:
            last_part_b = previous_part_b_types[0] if previous_part_b_types else None
            if level_key == "beginner":
                candidate_types = [t for t in BEGINNER_PART_B_TYPES if t != last_part_b]
                selected_part_b_type = random.choice(candidate_types or BEGINNER_PART_B_TYPES)
            elif is_final_exam:
                selected_part_b_type = "scenario"
            else:
                candidate_types = [t for t in ROTATING_PART_B_TYPES if t != last_part_b]
                selected_part_b_type = random.choice(candidate_types or ROTATING_PART_B_TYPES)

        is_comprehensive = is_final_exam or not chapter_index or chapter_index not in CHAPTER_TOPIC_MAP
        if is_final_exam:
            chapter_title = "Final C++ Certification Exam (Complete Syllabus)"
            track = "Full Course Certification"
            topics_str = (
                "Variables & Data Types, Operators, Control Flow, Functions, Scope, "
                "Arrays & Strings, References & Pointers, Structs & Enums, Classes & Objects, "
                "Constructors & Destructors, Operator Overloading, Inheritance, Polymorphism & Virtual Functions"
            )
        elif is_comprehensive:
            chapter_title = "All C++ Chapters (Comprehensive Mix)"
            track = "Comprehensive"
            topics_str = "Variables, Operators, Control Flow, Functions, Arrays, Pointers, Classes, Inheritance, Polymorphism"
        else:
            meta = CHAPTER_TOPIC_MAP[chapter_index]
            chapter_title = meta["title"]
            track = meta["track"]
            topics_str = ", ".join(meta.get("topics", []))

        context_text = "\n\n".join(
            f"[{c.get('title', 'Lesson')} | topic={c.get('topic', 'unspecified')}]\n{c.get('content', '')[:900]}"
            for c in rag_chunks[:8]
        )
        active_rag_topics = sorted({
            str(c.get("topic", "")).strip()
            for c in rag_chunks
            if str(c.get("topic", "")).strip()
        })
        active_scope_text = (
            ", ".join(active_rag_topics)
            if active_rag_topics
            else topics_str
        )
        allowed_chapters_summary = _build_allowed_chapters_summary(
            None if is_comprehensive else chapter_index
        )

        tier_constraints = {
            "beginner": (
                "BEGINNER CALIBRATION (STRICT 1-STEP & CHAPTER-BOUNDARY RULE): "
                "Test ONLY concepts from the selected chapter and earlier chapters ("
                f"{allowed_chapters_summary}). "
                "NEVER include concepts from later chapters (no loops, arrays, pointers, classes, virtual, "
                "constexpr, static_cast, or undefined-behavior traps unless explicitly in the selected chapter). "
                "Use short 3-6 line code snippets and single-step foundational questions."
            ),
            "intermediate": (
                "INTERMEDIATE CALIBRATION: require 2-3 connected reasoning steps, short code tracing "
                "or practical application, strictly within the selected chapter and earlier chapters."
            ),
            "advanced": (
                "ADVANCED CALIBRATION: require deeper reasoning, careful code analysis, and relevant "
                "edge cases within the selected chapter context."
            ),
        }[level_key]

        avoid_block = ""
        if previous_questions:
            recent_qs = "\n".join(f"- {q[:260]}" for q in previous_questions[:20])
            avoid_block = (
                "\nANTI-REPEAT RULE — Avoid repeating these previously asked questions; create fresh variations:\n"
                f"{recent_qs}\n"
            )

        unique_seed = uuid.uuid4().hex[:8]
        api_key = self._get_api_key()

        if api_key and not api_key.startswith("yahan_"):
            system_prompt = (
                "You are CRAFT's Assessment Agent (The Examiner / Mastery Tracker). "
                "Generate a grounded C++20 assessment strictly calibrated to the student's tier and chapter boundary.\n"
                "Every MCQ must have 4 distinct options and a valid correct_index (0-3).\n"
                "NEVER put comments (`//` or `/* */`) in starter_code or code_snippet.\n"
                "NEVER put solution logic inside starter_code.\n"
                "Respond with ONLY valid JSON (no markdown fences outside JSON, no commentary)."
            )

            if include_part_b and selected_part_b_type:
                part_b_guidance = _build_part_b_calibration(
                    selected_part_b_type, level_key, is_final_exam=is_final_exam
                )
                part_b_schema_block = (
                    '  "part_b": {\n'
                    f'    "type": "{selected_part_b_type}",\n'
                    '    "title": "Short task title",\n'
                    '    "prompt": "Clear instructions for the student",\n'
                    '    "code_snippet": "C++ snippet without comments for predict_output or fill_in_the_blanks (empty if scenario/error_finding)",\n'
                    '    "starter_code": "Empty string for predict_output/fill_in_the_blanks; minimal skeleton ONLY for scenario; buggy code WITHOUT comments for error_finding",\n'
                    '    "reference_solution_cpp": "Complete working compilable C++20 solution for scenario or error_finding (empty for predict_output/fill_in_the_blanks)",\n'
                    '    "input_format": "Input description if scenario/error_finding",\n'
                    '    "output_format": "Output description if scenario/error_finding",\n'
                    '    "sample_stdin": "Sample input for scenario/error_finding",\n'
                    '    "expected_stdout": "Expected stdout for sample_stdin",\n'
                    '    "hidden_stdin": "Second distinct test input for scenario/error_finding",\n'
                    '    "hidden_expected_stdout": "Expected stdout for hidden_stdin",\n'
                    '    "expected_answer": "Exact expected console output for predict_output OR exact missing token for fill_in_the_blanks",\n'
                    '    "explanation": "Clear 1-2 sentence walkthrough"\n'
                    "  }\n"
                )
                task_line = (
                    f"Generate EXACTLY {clamped_count} fresh 4-option MCQs (mixing conceptual, syntax, short code-trace, and basic rules) "
                    f"AND 1 Part B task of type '{selected_part_b_type}'.\n"
                    f"{part_b_guidance}\n"
                )
            else:
                part_b_schema_block = '  "part_b": null\n'
                task_line = (
                    f"Generate EXACTLY {clamped_count} fresh 4-option MCQs (mixing conceptual definitions, syntax rules, "
                    "and short code-trace output prediction). Set \"part_b\" to null.\n"
                )

            user_prompt = (
                f"Target Scope: {chapter_title} ({track}) | Topics: {topics_str} | Seed: {unique_seed}\n"
                f"Student Adaptive Tier: {level_key.upper()}\n"
                f"Active lesson topic(s): {active_scope_text}\n"
                f"STRICT TIER & CHAPTER RULES: {tier_constraints}\n"
                f"{task_line}"
                f"{avoid_block}\n"
                "Return ONLY a JSON object with this exact schema:\n"
                "{\n"
                '  "mcqs": [\n'
                "    {\n"
                '      "question": "Clear question text",\n'
                '      "code_snippet": "Optional short C++ snippet (NO comments) or empty string",\n'
                '      "options": ["Option A", "Option B", "Option C", "Option D"],\n'
                '      "correct_index": 0,\n'
                '      "explanation": "Concise 1-2 sentence explanation of why the answer is correct"\n'
                "    }\n"
                "  ],\n"
                f"{part_b_schema_block}"
                "}\n\n"
                f"SYLLABUS CONTEXT:\n{context_text}"
            )

            models_to_try = await self._discover_available_models(api_key)
            for model_name in models_to_try:
                try:
                    async with httpx.AsyncClient(timeout=40.0) as client:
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
                                "temperature": 0.68,
                                "max_tokens": 4200 if is_final_exam else 3200,
                            },
                        )
                        if resp.status_code != 200:
                            continue

                        raw = (
                            resp.json()
                            .get("choices", [{}])[0]
                            .get("message", {})
                            .get("content", "")
                        )
                        parsed = _extract_json_object(raw)
                        raw_mcqs = parsed.get("mcqs") or []
                        raw_part_b = parsed.get("part_b")

                        if include_part_b and not (
                            isinstance(raw_part_b, dict) and raw_part_b.get("prompt")
                        ):
                            continue

                        normalized_mcqs = []
                        seen_in_batch: list[str] = []
                        for item in raw_mcqs:
                            if not isinstance(item, dict):
                                continue
                            question_text = _clean_plain_text(item.get("question", ""))
                            opts = [str(o).strip() for o in (item.get("options") or [])]
                            if (
                                not question_text
                                or len(opts) != 4
                                or any(not option for option in opts)
                                or len({_question_fingerprint(option) for option in opts}) != 4
                            ):
                                continue
                            try:
                                correct_idx = int(item["correct_index"])
                            except (KeyError, TypeError, ValueError):
                                continue
                            if correct_idx < 0 or correct_idx >= 4:
                                continue

                            comparison_text = question_text + " " + str(item.get("code_snippet") or "")
                            if _is_duplicate_question(comparison_text, seen_in_batch):
                                continue

                            indexed_opts = list(enumerate(opts))
                            random.shuffle(indexed_opts)
                            shuffled_opts = [opt for _, opt in indexed_opts]
                            new_correct_idx = next(
                                i for i, (orig_i, _) in enumerate(indexed_opts) if orig_i == correct_idx
                            )

                            normalized_mcqs.append({
                                "id": f"mcq_{len(normalized_mcqs) + 1}",
                                "question": question_text,
                                "code_snippet": _strip_cpp_comments(
                                    str(item.get("code_snippet") or "")
                                ),
                                "options": shuffled_opts,
                                "correct_index": new_correct_idx,
                                "explanation": _clean_plain_text(item.get("explanation", "")),
                            })
                            seen_in_batch.append(question_text)
                            if len(normalized_mcqs) >= clamped_count:
                                break

                        min_acceptable = min(clamped_count, 5)
                        if len(normalized_mcqs) >= min_acceptable:
                            part_b_clean = (
                                self._normalize_part_b(raw_part_b, selected_part_b_type, level_key)
                                if include_part_b and selected_part_b_type
                                else None
                            )
                            return {
                                "chapter_index": 0 if is_final_exam else (chapter_index or 0),
                                "chapter_title": chapter_title,
                                "track": track,
                                "adapted_level": level_key,
                                "mcqs": normalized_mcqs,
                                "part_b": part_b_clean,
                                "generation_source": "ai",
                                "generation_warning": None,
                            }
                except Exception:
                    continue

        return self._build_fallback_assessment(
            chapter_index=0 if is_final_exam else (chapter_index or 0),
            chapter_title=chapter_title,
            track=track,
            level_key=level_key,
            question_count=clamped_count,
            include_part_b=include_part_b,
            part_b_type=selected_part_b_type,
            previous_questions=previous_questions,
        )

    @staticmethod
    def _normalize_part_b(raw_pb: dict, expected_type: str, level_key: str) -> dict[str, Any]:
        # Enforce expected_type strictly so Beginner never receives scenario or error_finding
        pb_type = expected_type
        if level_key == "beginner" and pb_type not in BEGINNER_PART_B_TYPES:
            pb_type = random.choice(BEGINNER_PART_B_TYPES)

        ref_solution = str(raw_pb.get("reference_solution_cpp") or "").strip()

        if pb_type == "scenario":
            # Auto-sanitize starter_code so AI can NEVER leak the solution into the editor
            return {
                "type": "scenario",
                "adapted_level": level_key,
                "title": _clean_plain_text(raw_pb.get("title") or "Practical C++ Challenge"),
                "prompt": _clean_plain_text(raw_pb.get("prompt") or ""),
                "code_snippet": "",
                "starter_code": CLEAN_CPP_SKELETON,
                "reference_solution_cpp": ref_solution,
                "input_format": _clean_plain_text(raw_pb.get("input_format") or ""),
                "output_format": _clean_plain_text(raw_pb.get("output_format") or ""),
                "sample_stdin": str(raw_pb.get("sample_stdin") or "").strip(),
                "expected_stdout": str(raw_pb.get("expected_stdout") or "").strip(),
                "hidden_stdin": str(raw_pb.get("hidden_stdin") or "").strip(),
                "hidden_expected_stdout": str(raw_pb.get("hidden_expected_stdout") or "").strip(),
                "expected_answer": "",
                "explanation": _clean_plain_text(raw_pb.get("explanation") or ""),
            }

        if pb_type == "error_finding":
            cleaned_starter = _strip_cpp_comments(str(raw_pb.get("starter_code") or ""))
            if (
                not cleaned_starter
                or not ref_solution
                or _normalize_code_for_compare(cleaned_starter)
                == _normalize_code_for_compare(ref_solution)
            ):
                raise ValueError("error_finding starter_code was missing or identical to solution.")
            return {
                "type": "error_finding",
                "adapted_level": level_key,
                "title": _clean_plain_text(raw_pb.get("title") or "Debug & Fix C++20 Code"),
                "prompt": _clean_plain_text(raw_pb.get("prompt") or ""),
                "code_snippet": "",
                "starter_code": cleaned_starter,
                "reference_solution_cpp": ref_solution,
                "input_format": _clean_plain_text(raw_pb.get("input_format") or ""),
                "output_format": _clean_plain_text(raw_pb.get("output_format") or ""),
                "sample_stdin": str(raw_pb.get("sample_stdin") or "").strip(),
                "expected_stdout": str(raw_pb.get("expected_stdout") or "").strip(),
                "hidden_stdin": str(raw_pb.get("hidden_stdin") or "").strip(),
                "hidden_expected_stdout": str(raw_pb.get("hidden_expected_stdout") or "").strip(),
                "expected_answer": "",
                "explanation": _clean_plain_text(raw_pb.get("explanation") or ""),
            }

        # predict_output or fill_in_the_blanks
        cleaned_snippet = _strip_cpp_comments(
            str(raw_pb.get("code_snippet") or "")
        ) or _strip_cpp_comments(str(raw_pb.get("starter_code") or ""))
        expected_ans = str(
            raw_pb.get("expected_answer") or raw_pb.get("expected_stdout") or ""
        ).strip()

        if not cleaned_snippet or not expected_ans:
            raise ValueError(f"{pb_type} missing code_snippet or expected_answer.")
        if pb_type == "fill_in_the_blanks" and "____" not in cleaned_snippet:
            raise ValueError("fill_in_the_blanks snippet missing '____' placeholder.")

        return {
            "type": pb_type,
            "adapted_level": level_key,
            "title": _clean_plain_text(
                raw_pb.get("title")
                or (
                    "Trace & Predict Output"
                    if pb_type == "predict_output"
                    else "Fill in the Missing C++ Token"
                )
            ),
            "prompt": _clean_plain_text(raw_pb.get("prompt") or ""),
            "code_snippet": cleaned_snippet,
            "starter_code": "",
            "reference_solution_cpp": "",
            "input_format": "",
            "output_format": "",
            "sample_stdin": "",
            "expected_stdout": "",
            "hidden_stdin": "",
            "hidden_expected_stdout": "",
            "expected_answer": expected_ans,
            "explanation": _clean_plain_text(raw_pb.get("explanation") or ""),
        }

    @staticmethod
    def _build_fallback_assessment(
        chapter_index: int,
        chapter_title: str,
        track: str,
        level_key: str,
        question_count: int,
        include_part_b: bool = True,
        part_b_type: str | None = "predict_output",
        previous_questions: list[str] | None = None,
    ) -> dict[str, Any]:
        # Chapter-tagged question bank enforcing strict chapter boundaries (min_ch <= chapter_index)
        structured_bank = [
            # --- Chapter 1: Variables, Data Types & Basic I/O ---
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which function is the starting point where every standard C++ program begins execution?",
                "code_snippet": "int main() {\n    return 0;\n}",
                "options": ["main()", "start()", "init()", "program()"],
                "correct_index": 0,
                "explanation": "Execution of a standard C++ program always begins inside the main() function.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which symbol starts a single-line comment in C++?",
                "code_snippet": "",
                "options": ["//", "##", "<!--", "**"],
                "correct_index": 0,
                "explanation": "Two forward slashes (//) start a single-line comment ignored by the compiler.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which declaration creates an integer variable named age with the value 20?",
                "code_snippet": "",
                "options": ["int age = 20;", "age int = 20;", "integer age(20);", "int = age 20;"],
                "correct_index": 0,
                "explanation": "The data type (int) comes first, followed by the variable name and initial value.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which statement displays the word Hello on the console?",
                "code_snippet": "",
                "options": ['std::cout << "Hello";', 'std::cin >> "Hello";', 'print("Hello");', 'cout = "Hello";'],
                "correct_index": 0,
                "explanation": "std::cout with the insertion operator (<<) sends text to console output.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which C++ stream is used to read input typed on the keyboard?",
                "code_snippet": "",
                "options": ["std::cin", "std::cout", "std::endl", "std::cerr"],
                "correct_index": 0,
                "explanation": "std::cin with the extraction operator (>>) reads user input from the keyboard.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "What value is stored in total after this statement runs?",
                "code_snippet": "int total = 4 + 3;",
                "options": ["7", "1", "12", "43"],
                "correct_index": 0,
                "explanation": "The expression 4 + 3 evaluates to 7 and is stored in total.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which data type is best for storing a whole number such as 25?",
                "code_snippet": "",
                "options": ["int", "char", "bool", "double"],
                "correct_index": 0,
                "explanation": "int stores whole integer values without decimal points.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which data type is suitable for storing a decimal value such as 3.5?",
                "code_snippet": "",
                "options": ["double", "bool", "char", "int"],
                "correct_index": 0,
                "explanation": "double stores floating-point numbers that have fractional/decimal parts.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which header must be included to use std::cout and std::cin?",
                "code_snippet": "",
                "options": ["<iostream>", "<cmath>", "<vector>", "<string>"],
                "correct_index": 0,
                "explanation": "The <iostream> header provides standard input and output stream objects.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "Which data type stores a single character literal like 'A'?",
                "code_snippet": "",
                "options": ["char", "int", "double", "bool"],
                "correct_index": 0,
                "explanation": "char stores a single character enclosed in single quotes.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "What are the only two values a bool variable can hold in C++?",
                "code_snippet": "",
                "options": ["true and false", "0 and 2", "yes and no", "1 and -1"],
                "correct_index": 0,
                "explanation": "Boolean variables represent truth values: true or false.",
            },
            {
                "min_ch": 1,
                "beginner_ok": True,
                "question": "What does a semicolon (;) mark at the end of `int score = 90;`?",
                "code_snippet": "int score = 90;",
                "options": ["The end of the statement", "The start of a comment", "A header file", "A loop body"],
                "correct_index": 0,
                "explanation": "Every simple declaration or expression statement in C++ ends with a semicolon.",
            },
            {
                "min_ch": 1,
                "beginner_ok": False,
                "question": "Which initialization syntax prevents narrowing conversions at compile time?",
                "code_snippet": "",
                "options": [
                    "Brace initialization: int x{5};",
                    "Copy initialization: int x = 5.9;",
                    "Default initialization: int x;",
                    "C-style cast: int x = (int)5.9;",
                ],
                "correct_index": 0,
                "explanation": "Brace initialization ({}) disallows lossy narrowing conversions during compilation.",
            },
            # --- Chapter 2: Control Flow (if / else / switch) ---
            {
                "min_ch": 2,
                "beginner_ok": True,
                "question": "Which statement runs a block of code only when a condition is true?",
                "code_snippet": "",
                "options": ["if", "switch", "return", "include"],
                "correct_index": 0,
                "explanation": "An if statement executes its body only when its boolean condition evaluates to true.",
            },
            {
                "min_ch": 2,
                "beginner_ok": True,
                "question": "Which operator checks whether two integer variables a and b are equal in an if condition?",
                "code_snippet": "",
                "options": ["==", "=", "!=", "<="],
                "correct_index": 0,
                "explanation": "The double equals operator (==) compares two values for equality, whereas (=) assigns.",
            },
            {
                "min_ch": 2,
                "beginner_ok": True,
                "question": "What does this code print when x is 10?",
                "code_snippet": "int x = 10;\nif (x > 5) {\n    std::cout << \"High\";\n} else {\n    std::cout << \"Low\";\n}",
                "options": ["High", "Low", "HighLow", "Nothing"],
                "correct_index": 0,
                "explanation": "Since 10 > 5 is true, the if branch runs and prints High.",
            },
            {
                "min_ch": 2,
                "beginner_ok": True,
                "question": "Which keyword is used inside a switch statement to stop execution from falling into the next case?",
                "code_snippet": "",
                "options": ["break", "stop", "exit", "continue"],
                "correct_index": 0,
                "explanation": "The break statement exits the switch block after a matching case finishes.",
            },
            {
                "min_ch": 2,
                "beginner_ok": True,
                "question": "Which label in a switch statement runs when none of the case values match?",
                "code_snippet": "",
                "options": ["default", "else", "other", "otherwise"],
                "correct_index": 0,
                "explanation": "The default label handles any value that did not match an explicit case label.",
            },
            {
                "min_ch": 2,
                "beginner_ok": True,
                "question": "What does this code print when score is 40?",
                "code_snippet": "int score = 40;\nif (score >= 50) {\n    std::cout << \"Pass\";\n} else {\n    std::cout << \"Fail\";\n}",
                "options": ["Fail", "Pass", "50", "40"],
                "correct_index": 0,
                "explanation": "40 >= 50 is false, so the else branch runs and prints Fail.",
            },
            # --- Chapter 3: Loops (while / do-while / for) ---
            {
                "min_ch": 3,
                "beginner_ok": True,
                "question": "Which loop checks its condition at the end, guaranteeing the body runs at least once?",
                "code_snippet": "",
                "options": ["do-while loop", "while loop", "for loop", "if statement"],
                "correct_index": 0,
                "explanation": "A do-while loop runs its body first and evaluates the condition afterward.",
            },
            {
                "min_ch": 3,
                "beginner_ok": True,
                "question": "How many times does this loop print Hi?",
                "code_snippet": "for (int i = 0; i < 3; ++i) {\n    std::cout << \"Hi \";\n}",
                "options": ["3 times", "2 times", "4 times", "0 times"],
                "correct_index": 0,
                "explanation": "The loop runs for i = 0, 1, and 2, which is 3 iterations.",
            },
            # --- Chapter 4-8: Functions, Scope, Arrays, Pointers ---
            {
                "min_ch": 4,
                "beginner_ok": True,
                "question": "Which return type indicates that a C++ function does not return any value?",
                "code_snippet": "",
                "options": ["void", "int", "null", "empty"],
                "correct_index": 0,
                "explanation": "A void return type specifies that the function performs an action without returning a value.",
            },
            {
                "min_ch": 6,
                "beginner_ok": True,
                "question": "Which expression accesses the first element of an array named scores?",
                "code_snippet": "int scores[3] = {10, 20, 30};",
                "options": ["scores[0]", "scores[1]", "scores(0)", "scores.first"],
                "correct_index": 0,
                "explanation": "C++ arrays use zero-based indexing, so index 0 refers to the first element.",
            },
            {
                "min_ch": 7,
                "beginner_ok": False,
                "question": "What does passing a large std::string by `const std::string&` achieve?",
                "code_snippet": "",
                "options": [
                    "Avoids copying the string while preventing modification",
                    "Allows the function to mutate the caller's string",
                    "Moves ownership permanently into the function",
                    "Converts the string into a C-style char array",
                ],
                "correct_index": 0,
                "explanation": "Pass-by-const-reference avoids expensive copies while guaranteeing read-only safety.",
            },
            # --- Chapter 9-17: OOP (Classes, Constructors, Inheritance, Polymorphism) ---
            {
                "min_ch": 9,
                "beginner_ok": True,
                "question": "In a C++ class, what is the default access level for members declared before any access label?",
                "code_snippet": "",
                "options": ["private", "public", "protected", "global"],
                "correct_index": 0,
                "explanation": "Class members default to private unless placed under public: or protected:.",
            },
            {
                "min_ch": 10,
                "beginner_ok": True,
                "question": "Which special member function initializes an object automatically when it is created?",
                "code_snippet": "",
                "options": ["Constructor", "Destructor", "Friend function", "Namespace"],
                "correct_index": 0,
                "explanation": "A constructor has the same name as the class and initializes new objects.",
            },
            {
                "min_ch": 15,
                "beginner_ok": False,
                "question": "Which keyword enables runtime dynamic dispatch when overriding a base class member function?",
                "code_snippet": "",
                "options": ["virtual", "inline", "static", "explicit"],
                "correct_index": 0,
                "explanation": "Declaring a base member function virtual enables dynamic dispatch through base pointers or references.",
            },
        ]

        effective_ch = chapter_index if chapter_index and chapter_index >= 1 else 17
        eligible = [
            q for q in structured_bank
            if q["min_ch"] <= effective_ch
            and (level_key != "beginner" or q["beginner_ok"])
        ]
        if not eligible:
            eligible = [q for q in structured_bank if q["min_ch"] == 1 and q["beginner_ok"]]

        previous_fingerprints = {_question_fingerprint(q) for q in (previous_questions or [])}
        unseen = [q for q in eligible if _question_fingerprint(q["question"]) not in previous_fingerprints]
        seen = [q for q in eligible if _question_fingerprint(q["question"]) in previous_fingerprints]

        random.shuffle(unseen)
        random.shuffle(seen)
        target_count = max(5, min(question_count, len(eligible)))
        selected = (unseen + seen)[:target_count]

        mcqs = []
        for i, item in enumerate(selected, start=1):
            indexed_options = list(enumerate(item["options"]))
            random.shuffle(indexed_options)
            mcqs.append({
                "id": f"mcq_{i}",
                "question": item["question"],
                "code_snippet": item["code_snippet"],
                "options": [option for _, option in indexed_options],
                "correct_index": next(j for j, (old_i, _) in enumerate(indexed_options) if old_i == item["correct_index"]),
                "explanation": item["explanation"],
            })

        # Chapter-safe Part B presets
        if effective_ch == 1:
            beginner_predict = {
                "type": "predict_output",
                "adapted_level": level_key,
                "title": "Predict Variable Output",
                "prompt": "Read this short C++ code and enter the exact output printed to the console.",
                "code_snippet": "#include <iostream>\n\nint main() {\n    int a = 5;\n    int b = a + 3;\n    std::cout << b;\n    return 0;\n}",
                "starter_code": "",
                "reference_solution_cpp": "",
                "input_format": "",
                "output_format": "",
                "sample_stdin": "",
                "expected_stdout": "",
                "hidden_stdin": "",
                "hidden_expected_stdout": "",
                "expected_answer": "8",
                "explanation": "a is 5, so b becomes 5 + 3 = 8, and std::cout prints 8.",
            }
            beginner_blank = {
                "type": "fill_in_the_blanks",
                "adapted_level": level_key,
                "title": "Complete Console Output Statement",
                "prompt": "Fill in the missing C++ output stream object in the blank (____) to print the value of age.",
                "code_snippet": "#include <iostream>\n\nint main() {\n    int age = 19;\n    ____ << age;\n    return 0;\n}",
                "starter_code": "",
                "reference_solution_cpp": "",
                "input_format": "",
                "output_format": "",
                "sample_stdin": "",
                "expected_stdout": "",
                "hidden_stdin": "",
                "hidden_expected_stdout": "",
                "expected_answer": "std::cout",
                "explanation": "std::cout is the standard output stream used with << to print values.",
            }
        else:
            beginner_predict = {
                "type": "predict_output",
                "adapted_level": level_key,
                "title": "Predict Conditional Output",
                "prompt": "Read this short C++ code and enter the exact output printed to the console.",
                "code_snippet": "#include <iostream>\n\nint main() {\n    int num = 12;\n    if (num > 10) {\n        std::cout << \"Big\";\n    } else {\n        std::cout << \"Small\";\n    }\n    return 0;\n}",
                "starter_code": "",
                "reference_solution_cpp": "",
                "input_format": "",
                "output_format": "",
                "sample_stdin": "",
                "expected_stdout": "",
                "hidden_stdin": "",
                "hidden_expected_stdout": "",
                "expected_answer": "Big",
                "explanation": "Since 12 > 10 is true, the if branch executes and prints Big.",
            }
            beginner_blank = {
                "type": "fill_in_the_blanks",
                "adapted_level": level_key,
                "title": "Complete Conditional Keyword",
                "prompt": "Fill in the missing C++ keyword in the blank (____) so the fallback message prints when x is not positive.",
                "code_snippet": "#include <iostream>\n\nint main() {\n    int x = 0;\n    if (x > 0) {\n        std::cout << \"Positive\";\n    } ____ {\n        std::cout << \"Not positive\";\n    }\n    return 0;\n}",
                "starter_code": "",
                "reference_solution_cpp": "",
                "input_format": "",
                "output_format": "",
                "sample_stdin": "",
                "expected_stdout": "",
                "hidden_stdin": "",
                "hidden_expected_stdout": "",
                "expected_answer": "else",
                "explanation": "The else keyword defines the alternative branch when the if condition is false.",
            }

        part_b_presets = {
            "predict_output": beginner_predict,
            "fill_in_the_blanks": beginner_blank,
            "error_finding": {
                "type": "error_finding",
                "adapted_level": level_key,
                "title": "Fix the Uninitialized Accumulator Bug",
                "prompt": "Fix the bug in the C++20 code below so it reads N and prints the sum from 1 to N accurately.",
                "code_snippet": "",
                "starter_code": "#include <iostream>\n\nint main() {\n    int n{};\n    std::cin >> n;\n    int sum;\n    for (int i{1}; i <= n; ++i) {\n        sum += i;\n    }\n    std::cout << sum;\n    return 0;\n}",
                "reference_solution_cpp": "#include <iostream>\n\nint main() {\n    int n{};\n    std::cin >> n;\n    int sum{0};\n    for (int i{1}; i <= n; ++i) {\n        sum += i;\n    }\n    std::cout << sum;\n    return 0;\n}",
                "input_format": "A positive integer N",
                "output_format": "Sum of integers from 1 to N",
                "sample_stdin": "5",
                "expected_stdout": "15",
                "hidden_stdin": "4",
                "hidden_expected_stdout": "10",
                "expected_answer": "",
                "explanation": "Initialize `int sum{0};` before adding loop values to avoid undefined behavior.",
            },
            "scenario": {
                "type": "scenario",
                "adapted_level": level_key,
                "title": "Rectangle Perimeter & Area Calculator",
                "prompt": "Read two integers (length and width) from std::cin and print their area followed by a space and perimeter.",
                "code_snippet": "",
                "starter_code": CLEAN_CPP_SKELETON,
                "reference_solution_cpp": "#include <iostream>\n\nint main() {\n    int length{}, width{};\n    std::cin >> length >> width;\n    std::cout << (length * width) << \" \" << (2 * (length + width));\n    return 0;\n}",
                "input_format": "Two space-separated integers: length width",
                "output_format": "Two space-separated integers: area perimeter",
                "sample_stdin": "5 3",
                "expected_stdout": "15 16",
                "hidden_stdin": "10 4",
                "hidden_expected_stdout": "40 28",
                "expected_answer": "",
                "explanation": "Area is length * width and perimeter is 2 * (length + width).",
            },
        }

        resolved_pb_type = part_b_type or "predict_output"
        if level_key == "beginner" and resolved_pb_type not in BEGINNER_PART_B_TYPES:
            resolved_pb_type = random.choice(BEGINNER_PART_B_TYPES)

        chosen_part_b = (
            part_b_presets.get(resolved_pb_type, beginner_predict)
            if include_part_b
            else None
        )

        return {
            "chapter_index": chapter_index,
            "chapter_title": chapter_title,
            "track": track,
            "adapted_level": level_key,
            "mcqs": mcqs,
            "part_b": chosen_part_b,
            "generation_source": "offline_fallback",
            "generation_warning": None,
        }

    async def evaluate_final_exam_certification(
        self,
        current_user: dict,
        score_percent: float,
    ) -> dict[str, Any]:
        raw_id = current_user.get("_id")
        oid = (
            ObjectId(raw_id)
            if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
            else raw_id
        )
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        learner_state = current_user.get("learner_state", {})
        current_level = infer_learner_level(learner_state)
        certified_tier = current_level.title()

        score_percent = float(score_percent)
        if not 0.0 <= score_percent <= 100.0:
            raise ValueError("score_percent must be between 0 and 100.")
        passed = score_percent >= 80.0
        existing_cert_id = learner_state.get("certificate_id")
        certificate_id = (
            existing_cert_id
            or f"CRAFT-CPP-{now.year}-{uuid.uuid4().hex[:6].upper()}"
        )

        if not passed:
            return {
                "passed": False,
                "certificate_issued": False,
                "required_score": 80.0,
                "certified_tier": certified_tier,
            }

        cert_updates = {
            "learner_state.final_exam_passed": True,
            "learner_state.final_exam_score": round(score_percent, 1),
            "learner_state.certified_tier": certified_tier,
            "learner_state.certificate_id": certificate_id,
            "learner_state.certified_at": now_iso,
        }

        try:
            await db["users"].update_one({"_id": oid}, {"$set": cert_updates})
            await db["learning_profile"].update_one(
                {"user_id": {"$in": [oid, str(raw_id)]}},
                {
                    "$set": {
                        "final_exam_passed": True,
                        "final_exam_score": round(score_percent, 1),
                        "certified_tier": certified_tier,
                        "certificate_id": certificate_id,
                        "certified_at": now_iso,
                        "updated_at": now,
                    }
                },
            )
            await progress_collection.update_one(
                {"user_id": {"$in": [oid, str(raw_id)]}},
                {
                    "$set": {
                        "course_completed": True,
                        "final_exam_passed": True,
                        "final_exam_score": round(score_percent, 1),
                        "certified_tier": certified_tier,
                        "certificate_id": certificate_id,
                        "certified_at": now_iso,
                        "updated_at": now,
                    }
                },
            )
        except Exception as exc:
            return {
                "passed": True,
                "certificate_issued": False,
                "certificate_id": None,
                "certified_tier": certified_tier,
                "final_exam_score": round(score_percent, 1),
                "error": f"Certificate persistence failed: {type(exc).__name__}",
            }

        return {
            "passed": True,
            "certificate_issued": True,
            "certificate_id": certificate_id,
            "certified_tier": certified_tier,
            "final_exam_score": round(score_percent, 1),
            "certified_at": now_iso,
        }

    async def evaluate_guided_assessment_progression(
        self,
        current_user: dict,
        chapter_index: int,
        score_percent: float,
        attempt_number: int,
    ) -> dict[str, Any]:
        raw_id = current_user.get("_id")
        oid = (
            ObjectId(raw_id)
            if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
            else raw_id
        )
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        today_str = now.strftime("%Y-%m-%d")
        yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")

        score_percent = float(score_percent)
        if not 0.0 <= score_percent <= 100.0:
            raise ValueError("score_percent must be between 0 and 100.")
        if int(attempt_number) < 1:
            raise ValueError("attempt_number must be at least 1.")
        passed = score_percent >= 75.0
        high_grade = score_percent >= 85.0

        weight = CHAPTER_MASTERY_WEIGHTS.get(chapter_index, 0.75)
        attempt_mult = 1.0 if attempt_number <= 1 else (0.90 if attempt_number == 2 else 0.80)
        topic_mastery = round(weight * (score_percent / 100.0) * attempt_mult, 4)

        learner_state = current_user.get("learner_state", {})
        old_level = infer_learner_level(learner_state)
        old_mastery = float(learner_state.get("mastery_score", 0.20))
        good_streak = int(learner_state.get("consecutive_good_assessments", 0))
        fail_streak = int(learner_state.get("consecutive_fail_assessments", 0))
        daily_streak = int(learner_state.get("daily_streak", 0))
        last_streak_date = str(learner_state.get("last_streak_date") or "")

        if last_streak_date == today_str:
            new_daily_streak = max(1, daily_streak)
        elif last_streak_date == yesterday_str:
            new_daily_streak = daily_streak + 1
        else:
            new_daily_streak = 1

        next_chapter_unlocked = None
        all_chapters_completed = False
        passed_topic_scores: list[float] = []

        progress_doc = await progress_collection.find_one(
            {"user_id": {"$in": [oid, str(raw_id)]}}
        )
        if progress_doc:
            chapters = progress_doc.get("chapters", [])
            passed_indices: set[int] = set()
            for ch in chapters:
                c_idx = int(ch.get("chapter_index", 0))
                if c_idx == chapter_index:
                    prev_best = float(ch.get("topic_mastery_score", 0.0))
                    effective_topic_score = max(prev_best, topic_mastery) if passed else prev_best
                    update_fields: dict[str, Any] = {
                        "chapters.$.last_assessment_score": round(score_percent, 1),
                        "chapters.$.last_assessed_at": now,
                        "updated_at": now,
                    }
                    if passed:
                        update_fields["chapters.$.assessment_passed"] = True
                        update_fields["chapters.$.status"] = "completed"
                        update_fields["chapters.$.topic_mastery_score"] = effective_topic_score
                        passed_indices.add(c_idx)
                    elif ch.get("assessment_passed"):
                        passed_indices.add(c_idx)
                    await progress_collection.update_one(
                        {"_id": progress_doc["_id"], "chapters.chapter_index": chapter_index},
                        {"$set": update_fields},
                    )
                    if passed and effective_topic_score > 0:
                        passed_topic_scores.append(effective_topic_score)
                else:
                    if ch.get("assessment_passed"):
                        passed_indices.add(c_idx)
                        if float(ch.get("topic_mastery_score", 0.0)) > 0:
                            passed_topic_scores.append(float(ch.get("topic_mastery_score", 0.0)))

            all_chapters_completed = len(
                {idx for idx in passed_indices if idx in CHAPTER_TOPIC_MAP}
            ) >= len(CHAPTER_TOPIC_MAP)

            if passed and chapter_index < 17:
                next_idx = chapter_index + 1
                next_rec = next(
                    (c for c in chapters if int(c.get("chapter_index", 0)) == next_idx),
                    None,
                )
                if next_rec and next_rec.get("status") == "locked":
                    await progress_collection.update_one(
                        {"_id": progress_doc["_id"], "chapters.chapter_index": next_idx},
                        {"$set": {"chapters.$.status": "active", "updated_at": now}},
                    )
                next_chapter_unlocked = next_idx

        if passed and passed_topic_scores:
            recent_three = passed_topic_scores[-3:]
            new_mastery = round(sum(recent_three) / len(recent_three), 4)
        else:
            new_mastery = old_mastery

        tier_order = ["beginner", "intermediate", "advanced"]
        curr_tier_idx = tier_order.index(old_level)
        new_level = old_level
        adaptation_reason = None

        if passed:
            fail_streak = 0
            if high_grade:
                good_streak += 1
            else:
                good_streak = 0

            target_tier = classify_tier_from_mastery(new_mastery)
            target_idx = tier_order.index(target_tier)

            if target_idx > curr_tier_idx and good_streak >= 3:
                new_level = tier_order[curr_tier_idx + 1]
                good_streak = 0
                adaptation_reason = (
                    f"Adaptive Tier Promoted: {old_level.title()} to {new_level.title()}!"
                )
        else:
            good_streak = 0
            fail_streak += 1
            if fail_streak >= 2 and curr_tier_idx > 0:
                new_level = tier_order[curr_tier_idx - 1]
                fail_streak = 0
                adaptation_reason = (
                    f"Adaptive Tier Adjusted: Switched from {old_level.title()} to {new_level.title()} guided scaffolding."
                )

        profile_cfg = LEVEL_STATE_PROFILES[new_level]
        user_updates: dict[str, Any] = {
            "learner_state.mastery_score": new_mastery,
            "learner_state.consecutive_good_assessments": good_streak,
            "learner_state.consecutive_fail_assessments": fail_streak,
            "learner_state.daily_streak": new_daily_streak,
            "learner_state.last_streak_date": today_str,
            "learner_state.inferred_level": profile_cfg["inferred_level"],
            "learner_state.learning_pace": profile_cfg["learning_pace"],
            "learner_state.hint_scaffolding": profile_cfg["hint_scaffolding"],
            "learner_state.question_cognitive_depth": profile_cfg["question_cognitive_depth"],
            "learner_state.question_profile.dominant_depth": profile_cfg["dominant_depth"],
        }
        if adaptation_reason:
            user_updates["learner_state.last_level_adapted_at"] = now_iso
            user_updates["learner_state.last_adaptation_reason"] = adaptation_reason

        try:
            await db["users"].update_one({"_id": oid}, {"$set": user_updates})
            await db["learning_profile"].update_one(
                {"user_id": {"$in": [oid, str(raw_id)]}},
                {
                    "$set": {
                        "mastery_score": new_mastery,
                        "consecutive_good_assessments": good_streak,
                        "consecutive_fail_assessments": fail_streak,
                        "daily_streak": new_daily_streak,
                        "last_streak_date": today_str,
                        "inferred_level": profile_cfg["inferred_level"],
                        "learning_pace": profile_cfg["learning_pace"],
                        "hint_scaffolding": profile_cfg["hint_scaffolding"],
                        "question_cognitive_depth": profile_cfg["question_cognitive_depth"],
                        "question_profile.dominant_depth": profile_cfg["dominant_depth"],
                        "updated_at": now,
                    }
                },
            )
        except Exception:
            pass

        return {
            "passed": passed,
            "old_level": old_level,
            "new_level": new_level,
            "level_changed": new_level != old_level,
            "adaptation_reason": adaptation_reason,
            "daily_streak": new_daily_streak,
            "next_chapter_unlocked": next_chapter_unlocked,
            "all_chapters_completed": all_chapters_completed,
        }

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
        retrieved_topics = sorted({
            str(c.get("topic", "")).strip()
            for c in rag_chunks
            if str(c.get("topic", "")).strip()
        })
        focus_topic = random.choice(retrieved_topics or topics) if (retrieved_topics or topics) else chapter_title
        unique_seed = uuid.uuid4().hex[:8]

        context_text = "\n\n".join(
            f"[{c.get('title', 'Lesson')} | topic={c.get('topic', 'unspecified')}]\n{c.get('content', '')[:900]}"
            for c in rag_chunks[:5]
        )
        active_topics_text = ", ".join(retrieved_topics) if retrieved_topics else focus_topic
        if level_key == "beginner":
            challenge_tier_rule = (
                "BEGINNER ONLY: one learning objective, one or two simple inputs, "
                "one direct operation or very simple step, short readable code, and no tricky edge cases."
            )
        elif level_key == "intermediate":
            challenge_tier_rule = (
                "INTERMEDIATE: use 2-3 connected reasoning steps, grounded in the active RAG context."
            )
        else:
            challenge_tier_rule = (
                "ADVANCED: require deeper reasoning and relevant edge cases within the active chapter context."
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
            f"STRICT DIFFICULTY RULE: {challenge_tier_rule}\n"
            f"ONLY ALLOWED ACTIVE LESSON TOPIC(S): {active_topics_text}\n"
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
                    required_fields = (
                        "input_format", "output_format", "sample_stdin", "expected_stdout",
                        "hidden_stdin", "hidden_expected_stdout", "reference_solution_cpp",
                    )
                    missing_fields = [key for key in required_fields if not str(parsed.get(key) or "").strip()]
                    if not title or not problem_statement or missing_fields:
                        last_error = f"Incomplete JSON from {model_name}; missing: {', '.join(missing_fields)}"
                        continue

                    if _is_duplicate_question(title, exclude_titles, threshold=0.78):
                        last_error = f"Repeated challenge title from {model_name}"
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