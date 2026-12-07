import asyncio
import os
from pathlib import Path
import re
import httpx
from dotenv import load_dotenv
from app.agents.planner_agent import infer_learner_level
from app.services.rag_engine import CHAPTER_TOPIC_MAP, rag_engine

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"

ROMAN_URDU_MARKERS = re.compile(
    r"\b(roman|urdu|samjhao|smjaho|smjha|samjha|kya|kia|kaise|kesy|krna|karna|hai|hain|batao|btado|mazeed|mujhe|mjha|yar|is|ka|ki|ke|ko|mein|mei|aur|nahi|ni|lagay|lagega|formula|konsa|kaun)\b",
    re.IGNORECASE,
)

EXCLUDED_MODEL_KEYWORDS = (
    "whisper", "tts", "guard", "safeguard", "embed", "moderation", "vision",
)


def is_roman_urdu_text(text: str) -> bool:
    if not text:
        return False
    matches = ROMAN_URDU_MARKERS.findall(text)
    return len(matches) >= 2 or "roman" in text.lower() or "urdu" in text.lower()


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


def _build_level_adaptation_directive(learner_state: dict, plan: dict) -> str:
    level = plan.get("inferred_level") or infer_learner_level(learner_state)
    explanation_style = str(
        plan.get("explanation_style")
        or learner_state.get("explanation_style", "balanced")
    ).lower()
    hint_scaffolding = str(
        plan.get("hint_scaffolding")
        or learner_state.get("hint_scaffolding", "moderate")
    ).lower()
    pace = str(learner_state.get("learning_pace", "moderate")).lower()

    directives = []

    if level == "beginner":
        directives.append(
            "USER IS A BEGINNER: Use very simple, jargon-free language. "
            "Explain every keyword and step clearly. Avoid advanced topics like pointers, templates, or STL internals."
        )
    elif level == "intermediate":
        directives.append(
            "USER IS INTERMEDIATE: Balance clarity with technical depth. "
            "Use standard C++ terminology and include practical use cases."
        )
    else:
        directives.append(
            "USER IS ADVANCED: Use technical terminology freely. "
            "Include performance considerations, internals, and edge cases. Skip basic definitions."
        )

    if "analogy" in explanation_style:
        directives.append(
            "ANALOGY REQUIRED: Before the code example, provide a clear real-world analogy that maps to the C++ concept."
        )
    if "dry_run" in explanation_style:
        directives.append(
            "DRY RUN REQUIRED: Include a step-by-step variable trace Markdown table showing values at each line of execution."
        )
    if "visual" in explanation_style:
        directives.append(
            "VISUAL MODE: Use structured Markdown tables and step-by-step trace blocks to illustrate memory or execution flow."
        )

    if hint_scaffolding == "high" or pace == "guided_slow":
        directives.append(
            "HIGH SCAFFOLDING: Be extra patient. Break every step into clear sub-steps."
        )
    elif hint_scaffolding == "low" and level == "advanced":
        directives.append(
            "LOW SCAFFOLDING: Keep the explanation concise, technical, and dense."
        )

    return " ".join(directives)


class GeneratorAgent:
    """
    Generator Agent (The Lecturer / Theory Provider):
    - Retrieves verified C++ curriculum content from ChromaDB.
    - Generates level-adaptive explanations ('beginner', 'intermediate', 'advanced')
      calibrated to the student's learning style and scaffolding preferences.
    """

    def _get_api_key(self) -> str:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        return (os.getenv("GROQ_API_KEY") or "").strip().strip('"').strip("'")

    async def _discover_available_models(self, api_key: str) -> list[str]:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        configured = (os.getenv("GROQ_MODEL") or "").strip().strip('"').strip("'")

        discovered: list[str] = []
        try:
            async with httpx.AsyncClient(timeout=12.0, trust_env=False) as client:
                resp = await client.get(
                    GROQ_MODELS_URL.strip(),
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

    def build_ask_lecture_messages(
        self,
        original_query: str,
        plan: dict,
        chunks: list[dict],
        chat_history: list[dict],
        session_language: str,
        learner_state: dict | None = None,
    ) -> list[dict[str, str]]:
        learner_state = learner_state or {}
        context_blocks = []
        for i, ch in enumerate(chunks[:5], start=1):
            context_blocks.append(
                f"[Syllabus Reference {i}: {ch.get('title', 'Curriculum')}]\n"
                f"{ch.get('content', '')}"
            )
        grounded_context = "\n\n---\n\n".join(context_blocks)

        level = plan.get("inferred_level") or infer_learner_level(learner_state)
        intent = plan.get("intent", "comprehensive_lecture")

        extra_edge_rule = ""
        if intent != "beginner_supportive_explanation" and level != "beginner":
            extra_edge_rule = (
                "3. **Include Edge Cases:** Include a clean Markdown **Edge Cases** table testing 2-3 boundary "
                "or tricky inputs (e.g., exact threshold values, zero, negative numbers) and their expected results.\n"
            )

        level_directive = _build_level_adaptation_directive(learner_state, plan)

        system_prompt = (
            "You are CRAFT's Generator Agent (The Lecturer / Theory Provider), grounded in the verified curriculum rules below.\n\n"
            "STRICT OUTPUT & FORMATTING RULES:\n"
            "1. **No Meta-Announcements:** NEVER mention internal formatting instructions. Jump directly into the teaching content.\n"
            "2. **Single Output Per Program:** For each C++ program (fenced with ```cpp), provide ONLY ONE "
            "sample console output (fenced with ```output). NEVER duplicate or repeat the same output block twice.\n"
            f"{extra_edge_rule}"
            "4. **Clean Markdown Tables Only:** Use standard pipe syntax. NEVER use raw HTML tags like `<br>` or `<b>`.\n"
            "5. Never fabricate external URLs.\n"
            f"6. **Structure:** {plan['structure_hint']}\n"
            f"7. **Language:** {plan['adaptation_directive']}\n"
            f"8. **Level & Style Adaptation:** {level_directive}\n\n"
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

    async def generate_grounded_explanation(
        self,
        concept_query: str,
        chapter_index: int | None = None,
        learner_state: dict | None = None,
    ) -> dict:
        rag_res = await asyncio.to_thread(
            rag_engine.retrieve,
            query=concept_query,
            chapter_index=chapter_index,
            top_k=4,
            allowed_chapter_indices=None,
        )
        chunks = rag_res.get("chunks", [])
        citations = rag_res.get("citations", [])

        api_key = self._get_api_key()
        if not api_key or api_key.startswith("yahan_"):
            fallback_text = "\n\n".join(
                c.get("content", "").strip() for c in chunks[:2] if c.get("content")
            )
            return {
                "agent": "Generator Agent",
                "explanation": fallback_text or "No grounded syllabus content found.",
                "citations": citations,
            }

        learner_state = learner_state or {}
        use_roman_urdu = is_roman_urdu_text(concept_query)
        explanation_style = str(learner_state.get("explanation_style", "balanced")).lower()
        hint_scaffolding = str(learner_state.get("hint_scaffolding", "moderate")).lower()
        level = infer_learner_level(learner_state)

        context_text = "\n\n".join(
            f"[{c.get('title', 'Syllabus')}]\n{c.get('content', '')[:600]}"
            for c in chunks[:3]
        )

        lang_rule = (
            "Write the explanation in natural Roman Urdu (keep C++ syntax in English)."
            if use_roman_urdu
            else "Write the explanation in clear English."
        )

        if level == "beginner":
            level_rule = (
                "Explain each keyword and line slowly for a beginner. "
                "Use very simple language and avoid jargon."
            )
        elif level == "intermediate":
            level_rule = "Keep the explanation structured, clear, and practical."
        else:
            level_rule = (
                "Be technical and concise. Include internals and performance notes. "
                "Skip basic definitions."
            )

        style_rules = []
        if "analogy" in explanation_style:
            style_rules.append("Include a real-world analogy before the code example.")
        if "dry_run" in explanation_style:
            style_rules.append("Include a step-by-step variable trace Markdown table.")
        if hint_scaffolding == "high":
            style_rules.append("Break every step into sub-steps. Be extra patient.")

        style_directive = " ".join(style_rules)

        system_prompt = (
            "You are CRAFT's Generator Agent (The Lecturer / Theory Provider).\n"
            "Generate a clear C++ explanation grounded STRICTLY in the retrieved ChromaDB syllabus context.\n"
            f"{lang_rule} {level_rule} {style_directive}"
        )
        user_prompt = f"Student Concept Query: {concept_query}\n\nRETRIEVED SYLLABUS CONTEXT:\n{context_text}"

        models_to_try = await self._discover_available_models(api_key)
        for model_name in models_to_try:
            try:
                async with httpx.AsyncClient(timeout=24.0, trust_env=False) as client:
                    resp = await client.post(
                        GROQ_CHAT_URL.strip(),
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
                            "temperature": 0.25,
                            "max_tokens": 900,
                        },
                    )
                    if resp.status_code == 200:
                        reply = (
                            resp.json()
                            .get("choices", [{}])[0]
                            .get("message", {})
                            .get("content", "")
                            .strip()
                        )
                        if reply:
                            return {
                                "agent": "Generator Agent",
                                "explanation": reply,
                                "citations": citations,
                            }
            except Exception:
                continue

        fallback_text = "\n\n".join(
            c.get("content", "").strip() for c in chunks[:2] if c.get("content")
        )
        return {
            "agent": "Generator Agent",
            "explanation": fallback_text,
            "citations": citations,
        }

    async def clarify_practice_task(
        self,
        task_context: dict,
        student_question: str,
        learner_state: dict | None = None,
    ) -> str:
        chapter_idx = int(task_context.get("chapter_index") or 1)
        chapter_title = CHAPTER_TOPIC_MAP.get(chapter_idx, CHAPTER_TOPIC_MAP[1])["title"]
        use_roman_urdu = is_roman_urdu_text(student_question)
        api_key = self._get_api_key()

        if not api_key or api_key.startswith("yahan_"):
            raise ValueError(
                "GROQ_API_KEY is missing in backend/.env. Please add your active Groq API key."
            )

        level = infer_learner_level(learner_state)

        lang_rule = (
            "Write your entire reply in simple, easy Roman Urdu (Urdu written in English letters). Do NOT write in English."
            if use_roman_urdu
            else "Write your entire reply in simple, easy English."
        )

        if level == "beginner":
            level_rule = "Use very simple language. Walk through the logic with the sample numbers step by step."
        elif level == "intermediate":
            level_rule = "Be clear and practical. Explain the rule and how the sample input produces the output."
        else:
            level_rule = "Be concise. Focus on the logical requirements and boundary constraints."

        system_prompt = (
            "You are CRAFT's Generator Agent (The Lecturer / Theory Provider) helping a student understand a C++ practice challenge.\n"
            f"Chapter {chapter_idx}: {chapter_title}.\n"
            f"{lang_rule}\n"
            f"{level_rule}\n"
            "STRICT RULES:\n"
            "1. NEVER write C++ code or C++ syntax.\n"
            "2. Use ONLY clean plain text — NO asterisks (**), NO markdown headings (##), NO LaTeX.\n"
            "3. Keep it short, clear, and easy to understand."
        )

        user_prompt = (
            f"Challenge Title: {task_context.get('title', '')}\n"
            f"Problem Statement: {task_context.get('problem_statement', '')}\n"
            f"Input Format: {task_context.get('input_format', '')}\n"
            f"Output Format: {task_context.get('output_format', '')}\n"
            f"Sample Input: {task_context.get('sample_stdin', '')}\n"
            f"Expected Output: {task_context.get('expected_stdout', '')}\n\n"
            f"Student Question: {student_question[:600]}"
        )

        models_to_try = await self._discover_available_models(api_key)
        last_error = "Unable to reach Groq API"

        for model_name in models_to_try:
            try:
                async with httpx.AsyncClient(timeout=24.0, trust_env=False) as client:
                    resp = await client.post(
                        GROQ_CHAT_URL.strip(),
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
                            "temperature": 0.25,
                            "max_tokens": 400,
                        },
                    )
                    if resp.status_code == 200:
                        raw_reply = (
                            resp.json()
                            .get("choices", [{}])[0]
                            .get("message", {})
                            .get("content", "")
                        )
                        cleaned = _clean_plain_text(raw_reply)
                        if cleaned:
                            return cleaned
                    else:
                        last_error = f"HTTP {resp.status_code} on {model_name}: {resp.text[:180]}"
            except Exception as exc:
                last_error = f"{model_name}: {exc}"
                continue

        raise ValueError(f"Scenario clarification failed ({last_error}).")


generator_agent = GeneratorAgent()