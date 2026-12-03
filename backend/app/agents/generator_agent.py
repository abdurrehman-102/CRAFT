import json
import os
from pathlib import Path
import random
import re
import uuid
import httpx
from dotenv import load_dotenv
from app.services.rag_engine import CHAPTER_TOPIC_MAP

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"

ROMAN_URDU_MARKERS = re.compile(
    r"\b(roman|urdu|samjhao|smjaho|smjha|samjha|kya|kia|kaise|kesy|krna|karna|hai|hain|batao|btado|mazeed|mujhe|mjha|yar|is|ka|ki|ke|ko|mein|mei|aur|nahi|ni|lagay|lagega|formula|konsa|kaun)\b",
    re.IGNORECASE,
)

EXCLUDED_MODEL_KEYWORDS = (
    "whisper",
    "tts",
    "guard",
    "safeguard",
    "embed",
    "moderation",
    "vision",
)


def is_roman_urdu_text(text: str) -> bool:
    if not text:
        return False
    matches = ROMAN_URDU_MARKERS.findall(text)
    return len(matches) >= 2 or "roman" in text.lower() or "urdu" in text.lower()


def _clean_plain_text(raw: str) -> str:
    """
    Strips raw markdown symbols, LaTeX delimiters, and \\text{...} wrappers
    so text displays cleanly in plain UI containers.
    """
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


def _extract_json_object(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    match = re.search(r"\{[\s\S]*\}", cleaned)
    if not match:
        raise ValueError("Model response did not contain a valid JSON object.")

    return json.loads(match.group(0), strict=False)


class GeneratorAgent:
    """
    Generator Agent:
    - Live-generates level-appropriate C++20 coding challenges (Beginner / Intermediate / Advanced)
      matched to both the syllabus chapter and the learner's profile.
    - Provides clean, plain-text scenario clarifications in English or Roman Urdu without C++ code.
    """

    def _get_api_key(self) -> str:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        return (os.getenv("GROQ_API_KEY") or "").strip().strip('"').strip("'")

    async def _discover_available_models(self, api_key: str) -> list[str]:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        configured = (
            (os.getenv("GROQ_MODEL") or "")
            .strip()
            .strip('"')
            .strip("'")
        )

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

    @staticmethod
    def _level_guidance(chapter_index: int, learner_state: dict | None) -> tuple[str, str]:
        state = learner_state or {}
        pace = str(state.get("learning_pace", "moderate")).lower()
        depth = str(state.get("question_cognitive_depth", "applied")).lower()

        # Determine difficulty tier from chapter index + learner profile
        if chapter_index <= 3 or pace == "guided_slow" or depth == "foundational":
            tier = "Beginner"
            rule = (
                "Keep the problem SIMPLE and BEGINNER-FRIENDLY: use only 1 or 2 clear integer/number inputs, "
                "one straightforward formula or step, no unit-conversion traps or multi-step physics formulas, "
                "and a clear, easy-to-read output."
            )
        elif chapter_index <= 8 and pace != "fast" and depth != "analytical":
            tier = "Intermediate"
            rule = (
                "Design an INTERMEDIATE practical problem using 2-3 inputs, branching/loops/arrays/functions "
                "appropriate for the chapter, and clear real-world logic."
            )
        else:
            tier = "Advanced"
            rule = (
                "Design an ADVANCED analytical problem with structured logic, edge-case handling, "
                "and deeper chapter concepts while keeping instructions unambiguous."
            )

        return f"{tier} Level", rule

    async def generate_practice_task(
        self,
        chapter_index: int,
        rag_chunks: list[dict],
        learner_state: dict | None = None,
        exclude_titles: list[str] | None = None,
    ) -> dict:
        meta = CHAPTER_TOPIC_MAP.get(chapter_index, CHAPTER_TOPIC_MAP[1])
        chapter_title = meta["title"]
        track = meta["track"]
        topics = meta.get("topics", [])
        exclude_titles = exclude_titles or []

        level_label, level_rule = self._level_guidance(chapter_index, learner_state)
        api_key = self._get_api_key()

        if not api_key or api_key.startswith("yahan_"):
            raise ValueError(
                "GROQ_API_KEY is missing in backend/.env. Please add your active Groq API key and restart the backend server."
            )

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
            "You are CRAFT's Generator Agent. You live-generate clear, level-appropriate C++20 practice challenges "
            "strictly matching the target syllabus chapter and difficulty tier.\n"
            "Write all text in clean plain English (NO markdown **, NO ##, NO LaTeX \\[ \\] or \\text{}).\n"
            "Respond with ONLY a valid JSON object."
        )

        user_prompt = (
            f"Target Chapter {chapter_index}: {chapter_title} ({track})\n"
            f"Sub-Topic: {focus_topic} (Seed: {unique_seed})\n"
            f"Difficulty Tier: {level_label}\n"
            f"Level Rule: {level_rule}\n"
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
                    problem_statement = _clean_plain_text(
                        parsed.get("problem_statement") or ""
                    )
                    if not title or not problem_statement:
                        last_error = f"Incomplete JSON from {model_name}"
                        continue

                    return {
                        "chapter_index": chapter_index,
                        "chapter_title": chapter_title,
                        "track": track,
                        "adapted_pace": level_label,
                        "title": title,
                        "problem_statement": problem_statement,
                        "input_format": _clean_plain_text(
                            parsed.get("input_format") or ""
                        ),
                        "output_format": _clean_plain_text(
                            parsed.get("output_format") or ""
                        ),
                        "sample_stdin": str(parsed.get("sample_stdin") or "").strip(),
                        "expected_stdout": str(
                            parsed.get("expected_stdout") or ""
                        ).strip(),
                        "hidden_stdin": str(parsed.get("hidden_stdin") or "").strip(),
                        "hidden_expected_stdout": str(
                            parsed.get("hidden_expected_stdout") or ""
                        ).strip(),
                        "edge_case_note": _clean_plain_text(
                            parsed.get("edge_case_note") or ""
                        ),
                        "reference_solution_cpp": str(
                            parsed.get("reference_solution_cpp") or ""
                        ).strip(),
                    }
            except Exception as exc:
                last_error = f"{model_name}: {exc}"
                continue

        raise ValueError(f"Live Challenge Generation failed ({last_error}).")

    async def clarify_practice_task(
        self,
        task_context: dict,
        student_question: str,
        learner_state: dict | None = None,
    ) -> str:
        level_label, _ = self._level_guidance(
            int(task_context.get("chapter_index") or 1), learner_state
        )
        use_roman_urdu = is_roman_urdu_text(student_question)
        api_key = self._get_api_key()

        if not api_key or api_key.startswith("yahan_"):
            raise ValueError(
                "GROQ_API_KEY is missing in backend/.env. Please add your active Groq API key."
            )

        lang_rule = (
            "Write your entire reply in simple, easy Roman Urdu (Urdu written in English letters). Do NOT write in English."
            if use_roman_urdu
            else "Write your entire reply in simple, easy beginner English."
        )

        system_prompt = (
            "You are CRAFT's Generator Agent helping a student understand a C++ practice challenge.\n"
            f"Level: {level_label}.\n"
            f"{lang_rule}\n"
            "STRICT RULES:\n"
            "1. NEVER write C++ code or C++ syntax.\n"
            "2. Use ONLY clean plain text — NO asterisks (**), NO markdown headings (##), NO LaTeX (\\[ \\] or \\text{}).\n"
            "3. Keep it short, clear, and easy for a beginner to understand (show the simple math formula and example numbers)."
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
                async with httpx.AsyncClient(timeout=24.0) as client:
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