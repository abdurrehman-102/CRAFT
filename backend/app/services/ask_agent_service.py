import asyncio
import json
import os
from pathlib import Path
import re
from typing import Any, AsyncGenerator
from bson import ObjectId
from dotenv import load_dotenv
import httpx
from app.database import progress_collection
from app.services.rag_engine import CHAPTER_TOPIC_MAP, rag_engine

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

GROQ_API_BASE = "https://api.groq.com/openai/v1"
GROQ_CHAT_URL = f"{GROQ_API_BASE}/chat/completions"
GROQ_MODELS_URL = f"{GROQ_API_BASE}/models"

PREFERRED_GROQ_MODELS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-70b-versatile",
    "openai/gpt-oss-120b",
    "llama-3.1-8b-instant",
    "openai/gpt-oss-20b",
    "qwen/qwen3-32b",
    "gemma2-9b-it",
]

CHAPTER_STARTER_QUESTIONS: dict[int, list[str]] = {
    1: [
        "What is C++ and how does a basic C++ program work?",
        "What is the difference between variable initialization and assignment in C++?",
        "How do std::cout and std::cin work for input and output?",
    ],
    2: [
        "How do functions, parameters, and return values work in C++?",
        "What is the difference between local scope and global scope in C++?",
    ],
    3: [
        "How do if-else statements and switch statements work in C++?",
        "What is the difference between while, do-while, and for loops?",
    ],
    4: [
        "What is the difference between signed and unsigned integers in C++?",
        "When should I use constexpr instead of const in C++?",
    ],
    5: [
        "How do arithmetic, relational, and logical operators work in C++?",
    ],
    6: [
        "What is implicit type conversion vs explicit static_cast in C++?",
    ],
    7: [
        "Explain pass-by-value vs pass-by-lvalue-reference with an example.",
        "How do pointers and memory addresses work in C++?",
    ],
    8: [
        "How do std::array and std::vector work in C++?",
    ],
    9: [
        "What are structs and enums in C++ and when should I use them?",
    ],
    10: [
        "What are classes, objects, and access specifiers in C++ OOP?",
    ],
    11: [
        "How do constructors and destructors work in C++ classes?",
    ],
    12: [
        "How does operator overloading work in C++?",
    ],
    13: [
        "What is composition vs aggregation between C++ classes?",
    ],
    14: [
        "How does inheritance work in C++ OOP?",
    ],
    15: [
        "What are virtual functions and runtime polymorphism in C++?",
    ],
    16: [
        "How do function templates and class templates work in C++?",
    ],
    17: [
        "How does exception handling with try, throw, and catch work in C++?",
    ],
}

ROMAN_URDU_MARKERS = re.compile(
    r"\b(kia|kya|hota|hoty|hotay|hai|hain|hy|hn|kyu|kyun|kaise|kesay|kaisy|aur|mein|mei|me|ka|ki|ke|ko|"
    r"samjhao|samjha|smjhao|smjha|smjh|samajh|batao|btao|btain|tafseel|misal|misalein|farq|likho|"
    r"kro|karo|krdo|kardo|krna|karna|acha|theek|thik|nahi|ni|mujhe|mjhe|mujha|mjha|iska|uska|isay|usay|trf|taraf|"
    r"sawal|jwab|jawab|daita|deta|deti|pooch|poocho|pucho|konsa|kaunsa|wala|wali|abhi|mazeed|hoga|hogi|aayega|"
    r"seekhni|seekhna|seekhne|seekhny|sikhni|sikhna|sikhne|chahiya|chahiye|kidhr|kahan|shuru|phoch|poch)\b",
    re.IGNORECASE,
)

CASUAL_GREETING_REGEX = re.compile(
    r"^(hi|hello|hey|salam|assalam|aoa|kaise ho|kaise hu|kesy ho|kaisy ho|kya hal|kya haal|theek ho|thik ho|thek ho|mei thek|main theek|shukriya|thanks|ok|okay|bye|good morning|good evening|good night|tutor sab)\b",
    re.IGNORECASE,
)

DONT_KNOW_LEARNING_REGEX = re.compile(
    r"\b(mujhe\s*(nahi|ni)\s*(aata|ata|pata)|mjhe\s*(nahi|ni)\s*(aata|ata|pata)|"
    r"mujha\s*(ata|aata)\s*(h|hai|hy)?\s*(nahi|ni)|"
    r"(seekhne|seekhny|sikhne|sikhny|seekhni|seekhna|sikhni|sikhna)\s*(aaya|aya|hy|hai|hain|hn)|"
    r"(cpp|c\+\+|programming)\s*(seekhni|seekhna|sikhni|sikhna|shuru|start)|"
    r"(kidhr|kahan)\s*(sy|se)\s*(start|shuru)|"
    r"i\s*don'?t\s*know|not\s*sure\s*yet|just\s*learning|here\s*to\s*learn|want\s*to\s*learn)\b",
    re.IGNORECASE,
)


def _strip_br_tags(text: str) -> str:
    return re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)


class AskCraftMultiAgentService:
    def __init__(self) -> None:
        self._resolved_model: str | None = None

    def _get_api_key(self) -> str:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        return (os.getenv("GROQ_API_KEY") or "").strip()

    async def _resolve_active_groq_model(
        self, api_key: str, force_refresh: bool = False
    ) -> str:
        if self._resolved_model and not force_refresh:
            return self._resolved_model

        configured = (os.getenv("GROQ_MODEL") or "").strip()
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    GROQ_MODELS_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code == 200:
                    models_data = resp.json().get("data", [])
                    available_ids = [
                        m.get("id", "")
                        for m in models_data
                        if m.get("id")
                        and not any(
                            blocked in m.get("id", "").lower()
                            for blocked in ("whisper", "guard", "tts", "playai", "embed")
                        )
                    ]
                    if configured and configured in available_ids:
                        self._resolved_model = configured
                        return self._resolved_model

                    for candidate in PREFERRED_GROQ_MODELS:
                        if candidate in available_ids:
                            self._resolved_model = candidate
                            return self._resolved_model

                    if available_ids:
                        self._resolved_model = available_ids[0]
                        return self._resolved_model
        except Exception:
            pass

        self._resolved_model = configured or "llama-3.1-8b-instant"
        return self._resolved_model

    @staticmethod
    def resolve_session_language(
        query: str, current_session_lang: str | None
    ) -> str:
        cleaned = (query or "").strip()
        lowered = cleaned.lower()

        if re.search(
            r"\b(roman\s*urdu|urdu\s*(mein|mei|me|main)|hindi\s*(mein|mei|me))\b",
            lowered,
        ):
            return "Roman Urdu"

        if re.search(
            r"\b(in\s*english|english\s*(mein|mei|me|main)|switch\s*to\s*english)\b",
            lowered,
        ):
            return "English"

        if ROMAN_URDU_MARKERS.search(lowered):
            return "Roman Urdu"

        alpha_words = re.findall(r"[a-zA-Z]{2,}", cleaned)
        if len(alpha_words) >= 3:
            return "English"

        return current_session_lang or "English"

    @staticmethod
    def _is_casual_greeting(query: str) -> bool:
        clean = " ".join((query or "").strip().lower().split())
        if not clean:
            return False
        words = clean.split()
        return len(words) <= 6 and bool(CASUAL_GREETING_REGEX.search(clean))

    @staticmethod
    def _is_salam_greeting(query: str) -> bool:
        return bool(re.search(r"\b(salam|assalam|aoa)\b", (query or "").lower()))

    @staticmethod
    def _is_learning_help_request(query: str) -> bool:
        return bool(DONT_KNOW_LEARNING_REGEX.search((query or "").strip()))

    @staticmethod
    def _is_quiz_request(query: str) -> bool:
        lowered = (query or "").strip().lower()
        quiz_patterns = [
            r"\b(quiz|mcq|mcqs|test\s*me|ask\s*me\s*(a\s*)?question|question\s*kro|sawal\s*kro|sawal\s*poocho|sawal\s*pucho|practice\s*question)\b",
            r"\b(mei\s*jwab|main\s*jawab|main\s*jwab|i\s*will\s*answer|aur\s*sawal|next\s*question|agla\s*sawal)\b",
        ]
        return any(re.search(p, lowered) for p in quiz_patterns)

    @staticmethod
    def _is_more_examples_request(query: str) -> bool:
        lowered = (query or "").strip().lower()
        return bool(
            re.search(
                r"\b(mazeed\s*example|more\s*example|aur\s*example|another\s*example|additional\s*example|mazeed\s*misal|aur\s*misal)\b",
                lowered,
            )
        )

    @staticmethod
    def _is_new_topic_question(query: str) -> bool:
        lowered = (query or "").strip().lower()
        if "?" in lowered:
            return True
        new_topic_triggers = [
            r"^(what|how|why|when|where|explain|define|compare|difference|write|show)\b",
            r"\b(kya\s*hota|kia\s*hota|kya\s*hai|kia\s*hai|samjhao|smjhao|farq|explain\s+me)\b",
        ]
        return any(re.search(p, lowered) for p in new_topic_triggers)

    @staticmethod
    def _is_answering_prior_quiz(
        query: str, chat_history: list[dict[str, Any]]
    ) -> bool:
        if not chat_history:
            return False
        last_assistant = next(
            (
                m
                for m in reversed(chat_history)
                if m.get("role") == "assistant" and m.get("content")
            ),
            None,
        )
        if not last_assistant or not last_assistant.get("is_quiz_turn"):
            return False

        cleaned = (query or "").strip()
        if not cleaned:
            return False

        if AskCraftMultiAgentService._is_learning_help_request(cleaned):
            return False

        if AskCraftMultiAgentService._is_new_topic_question(cleaned):
            return False

        if AskCraftMultiAgentService._is_quiz_request(
            cleaned
        ) or AskCraftMultiAgentService._is_more_examples_request(cleaned):
            return False

        return len(cleaned.split()) <= 20

    @staticmethod
    def _is_conversational_followup(query: str) -> bool:
        cleaned = (query or "").strip().lower()
        words = cleaned.split()

        if AskCraftMultiAgentService._is_learning_help_request(cleaned):
            return True

        if AskCraftMultiAgentService._is_quiz_request(cleaned):
            return True

        if AskCraftMultiAgentService._is_more_examples_request(cleaned):
            return True

        followup_patterns = [
            r"\b(detail|details|tafseel|elaborate|expand|deep|depth|defination|definition|basic|step\s*by\s*step)\b",
            r"\b(roman\s*urdu|urdu|english)\b",
            r"\b(example|examples|misal|misalein)\b",
            r"\b(kyu|kyun|why|how|kaise|kesay|explain|samjhao|smjhao|samjha|smjha|batao|btao|again|dobara)\b",
            r"\b(more|aur|mazeed|next|agay|aage|continue|samajh\s*nahi|smjh\s*nahi)\b",
        ]

        if len(words) <= 10 and any(re.search(p, cleaned) for p in followup_patterns):
            has_specific_topic = bool(
                re.search(
                    r"\b(variable|variables|loop|loops|array|vector|pointer|pointers|class|classes|"
                    r"object|function|functions|struct|enum|inheritance|polymorphism|template|"
                    r"exception|operator|const|constexpr|cout|cin|switch|if|else|int|float|double|string|cpp|c\+\+)\b",
                    cleaned,
                )
            )
            if not has_specific_topic:
                return True

        return False

    @staticmethod
    def _extract_previous_topic_context(chat_history: list[dict[str, Any]]) -> str:
        if not chat_history:
            return ""

        substantive_users: list[str] = []
        for msg in reversed(chat_history):
            if msg.get("role") == "user":
                txt = (msg.get("content") or "").strip()
                if (
                    txt
                    and not AskCraftMultiAgentService._is_casual_greeting(txt)
                    and not AskCraftMultiAgentService._is_conversational_followup(txt)
                    and len(txt.split()) >= 2
                ):
                    substantive_users.append(txt)
                    if len(substantive_users) >= 2:
                        break

        last_assistant_tail = next(
            (
                (m.get("content") or "").strip()[-400:]
                for m in reversed(chat_history)
                if m.get("role") == "assistant"
                and m.get("in_scope", True)
                and m.get("intent") != "greeting"
                and m.get("content")
            ),
            "",
        )

        parts = []
        if substantive_users:
            parts.append(" / ".join(reversed(substantive_users)))
        if last_assistant_tail:
            parts.append(last_assistant_tail)
        return " | ".join(parts)

    async def get_user_unlocked_chapters(self, current_user: dict) -> list[int]:
        raw_id = current_user.get("_id")
        oid = (
            ObjectId(raw_id)
            if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
            else raw_id
        )
        progress_doc = await progress_collection.find_one(
            {"user_id": {"$in": [oid, str(raw_id)]}}
        )

        unlocked_indices: list[int] = []
        if progress_doc:
            for ch in progress_doc.get("chapters", []):
                if ch.get("status") in ("active", "completed"):
                    idx = int(ch.get("chapter_index", 0))
                    if idx in CHAPTER_TOPIC_MAP:
                        unlocked_indices.append(idx)

        return sorted(set(unlocked_indices))

    async def get_chapters_scope_metadata(self, current_user: dict) -> dict[str, Any]:
        unlocked_indices = await self.get_user_unlocked_chapters(current_user)
        unlocked_set = set(unlocked_indices)

        chapters_list = []
        for idx in sorted(CHAPTER_TOPIC_MAP.keys()):
            meta = CHAPTER_TOPIC_MAP[idx]
            chapters_list.append(
                {
                    "chapter_index": idx,
                    "title": meta["title"],
                    "track": meta["track"],
                    "language": meta.get("language", "C++"),
                    "unlocked": idx in unlocked_set,
                    "suggested_questions": CHAPTER_STARTER_QUESTIONS.get(idx, []),
                }
            )

        total_count = len(chapters_list)
        unlocked_count = len(unlocked_indices)
        all_unlocked = total_count > 0 and unlocked_count == total_count

        open_questions: list[str] = []
        if unlocked_indices:
            for ch_idx in reversed(unlocked_indices):
                for q in CHAPTER_STARTER_QUESTIONS.get(ch_idx, []):
                    if q not in open_questions:
                        open_questions.append(q)
                    if len(open_questions) >= 5:
                        break
                if len(open_questions) >= 5:
                    break
        else:
            for ch_idx in sorted(CHAPTER_TOPIC_MAP.keys())[:3]:
                for q in CHAPTER_STARTER_QUESTIONS.get(ch_idx, [])[:2]:
                    if q not in open_questions:
                        open_questions.append(q)

        return {
            "all_unlocked": all_unlocked,
            "unlocked_count": unlocked_count,
            "total_count": total_count,
            "unlocked_indices": unlocked_indices,
            "open_suggested_questions": open_questions[:5],
            "chapters": chapters_list,
        }

    def _heuristic_normalize_to_english(
        self,
        query: str,
        chat_history: list[dict[str, Any]],
        fallback_chapter_idx: int | None = None,
    ) -> str:
        cleaned = (query or "").strip()

        if self._is_learning_help_request(cleaned):
            prev_topic = self._extract_previous_topic_context(chat_history)
            if prev_topic:
                return f"Beginner friendly explanation with simple example for: {prev_topic}"
            return "Introduction to C++ programming structure main function cout variables beginner roadmap"

        if self._is_conversational_followup(cleaned) or self._is_answering_prior_quiz(
            cleaned, chat_history
        ):
            prev_topic = self._extract_previous_topic_context(chat_history)
            if prev_topic:
                return f"{prev_topic} — {cleaned}"
            if fallback_chapter_idx and fallback_chapter_idx in CHAPTER_TOPIC_MAP:
                ch_meta = CHAPTER_TOPIC_MAP[fallback_chapter_idx]
                return f"C++ {ch_meta['title']} ({', '.join(ch_meta.get('topics', [])[:4])})"
            return "C++ programming fundamentals basic structure variables and concepts"

        replacements = [
            (r"\bcpp\b", "C++"),
            (r"\bc\+\+\b", "C++"),
            (r"\bkia hota hai\b|\bkya hota hai\b|\bkia hota\b|\bkya hai\b|\bkia hai\b", "what is"),
            (r"\bkia hoty hain\b|\bkia hoty\b|\bkya hotay hain\b", "what are"),
            (r"\bkaise kaam karta\b|\bkesay kaam\b|\bkaise use\b", "how does it work in C++"),
            (r"\bfarq\b", "difference between"),
            (r"\bmisal\b|\bexample do\b", "with C++ example"),
        ]
        normalized = cleaned
        for pattern, repl in replacements:
            normalized = re.sub(pattern, repl, normalized, flags=re.IGNORECASE)

        if len(cleaned.split()) <= 3 and chat_history:
            prev_topic = self._extract_previous_topic_context(chat_history)
            if prev_topic:
                normalized = f"{prev_topic} — {normalized}"

        return normalized

    async def normalize_query_for_rag(
        self,
        query: str,
        chat_history: list[dict[str, Any]],
        api_key: str,
        fallback_chapter_idx: int | None = None,
    ) -> str:
        heuristic_english = self._heuristic_normalize_to_english(
            query, chat_history, fallback_chapter_idx
        )

        if (
            self._is_learning_help_request(query)
            or self._is_conversational_followup(query)
            or self._is_answering_prior_quiz(query, chat_history)
        ):
            return heuristic_english

        if not api_key or api_key.startswith("yahan_"):
            return heuristic_english

        model_name = await self._resolve_active_groq_model(api_key)
        prev_context = self._extract_previous_topic_context(chat_history)
        context_block = f"Previous conversation topic: {prev_context}\n" if prev_context else ""

        planner_prompt = (
            "You are a query normalizer for a C++ programming tutoring RAG system. "
            "Given the student's message, return STRICT JSON with key "
            '"english_search_query":\n'
            "- Translate and expand the programming question into clear English for vector search.\n"
            "- If it refers to the Previous conversation topic, combine them.\n"
            "- Only if it is genuinely unrelated to programming (e.g., cooking, sports, movies), translate "
            "it faithfully without adding programming words.\n\n"
            f"{context_block}"
            f"Student message: {query.strip()}"
        )

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    GROQ_CHAT_URL,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": planner_prompt}],
                        "temperature": 0.0,
                        "max_tokens": 150,
                        "response_format": {"type": "json_object"},
                    },
                )
                if resp.status_code == 200:
                    raw_content = (
                        resp.json()
                        .get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", "{}")
                    )
                    parsed = json.loads(raw_content)
                    eng_q = (parsed.get("english_search_query") or "").strip()
                    if eng_q:
                        return eng_q
        except Exception:
            pass

        return heuristic_english

    def plan_query(
        self,
        original_query: str,
        normalized_english_query: str,
        session_language: str,
        learner_state: dict[str, Any],
        chat_history: list[dict[str, Any]],
    ) -> dict[str, Any]:
        lowered_orig = (original_query or "").lower()
        lowered_norm = (normalized_english_query or "").lower()

        is_quiz_req = self._is_quiz_request(original_query)
        is_learning_help = self._is_learning_help_request(original_query)
        is_quiz_ans = (
            False
            if is_learning_help
            else self._is_answering_prior_quiz(original_query, chat_history)
        )
        is_more_examples = self._is_more_examples_request(original_query)

        from_definition_to_detail = bool(
            is_learning_help
            or re.search(
                r"\b(defination|definition|basic|zero|shuru|step\s*by\s*step|detail|details|tafseel|smjh\s*nahi|samajh\s*nahi)\b",
                lowered_orig,
            )
        )

        if is_quiz_ans:
            intent = "quiz_evaluation"
            structure_hint = (
                "IMPORTANT: The student is replying with their answer to the exact question you asked in your "
                "immediately preceding message. Do NOT start a new unrelated lecture.\n"
                "1. **Direct Answer Check:** Look at the exact question you asked in your last message, check the "
                "student's answer, and state clearly whether their answer is **Correct**, **Partially Correct**, or **Incorrect**, "
                "explaining the exact reason in 2-3 clear sentences.\n"
                "2. **Quick Clarification (if needed):** If they missed something, show the exact trace or output.\n"
                "3. **Next Practice Question:** Ask ONE new follow-up practice question on the same topic "
                "(alternate between a 4-option MCQ and a short conceptual/code-output question) and wait for their reply."
            )
        elif is_quiz_req:
            intent = "interactive_quiz"
            structure_hint = (
                "Ask the student ONE clear, engaging practice question on the current topic so they can test their understanding. "
                "You can ask either a 4-option MCQ (A, B, C, D) OR a short conceptual / code-output question. "
                "Do NOT reveal the answer yet — invite the student to reply with their answer."
            )
        elif is_learning_help:
            intent = "beginner_supportive_explanation"
            structure_hint = (
                "IMPORTANT: The student is saying they want to learn C++/programming from the beginning or do not know it yet. "
                "Do NOT pick a random narrow example like 'multiplying a number by 2', do NOT mark anything as 'Incorrect', "
                "and do NOT ask an unsolicited quiz or MCQ.\n"
                "1. **Warm Welcome & Clear Roadmap:** Briefly outline the beginner learning sequence (1. Basic Program Structure & `std::cout`, 2. Variables & Data Types, 3. Input with `std::cin`, 4. Conditions & Loops, 5. Functions).\n"
                "2. **Step 1 — Your First C++ Program:** Show a clean, classic 'Hello, World!' C++17 program (`#include <iostream>`, `int main()`, `std::cout`) with its console output.\n"
                "3. **Line-by-Line Beginner Breakdown:** Explain each of the 4-5 lines in simple, jargon-free language.\n"
                "4. **Friendly Next Step:** Ask which step they want to explore next (e.g., Variables or Input/Output)."
            )
        elif is_more_examples:
            intent = "additional_examples"
            structure_hint = (
                "Start directly with Example 1 (do NOT write an introductory list describing your formatting).\n"
                "Provide **2 completely fresh, practical C++17 examples** on the current topic with two different real-world scenarios.\n"
                "For EACH of the 2 examples, include:\n"
                "- **Real-World Scenario & Goal** (2-3 crisp sentences)\n"
                "- **Compilable C++17 Code**\n"
                "- **Sample Run Output** (ONLY ONE output block for one normal input — never repeat the same output block twice)\n"
                "- **Edge Cases Table** (a Markdown table with 2-3 borderline/edge inputs, expected output, and why it behaves that way)\n"
                "- **Line-by-Line Dry-Run Table** (clean Markdown table tracing execution)"
            )
        elif any(w in lowered_norm for w in ["difference", "compare", "vs", "versus"]):
            intent = "concept_comparison"
            structure_hint = (
                "1. Start with a crystal-clear basic definition of both concepts.\n"
                "2. Provide a clean Markdown comparison table.\n"
                "3. Write a fresh, original compilable C++17 example showing both in action, followed by ONE Sample Run Output.\n"
                "4. Include an **Edge Cases Table** showing borderline inputs and expected behavior.\n"
                "5. Highlight key rules and common beginner mistakes."
            )
        else:
            intent = "comprehensive_lecture"
            structure_hint = (
                "Build the explanation progressively from basic definition to full practical depth:\n"
                "1. **Basic Definition & Real-World Analogy:** Start with a crystal-clear, easy-to-grasp definition and everyday analogy.\n"
                "2. **Step-by-Step Mechanics:** Explain how it works internally in C++.\n"
                "3. **Fresh Original C++17 Example:** Write a NEW, practical, compilable C++17 program, followed by ONE Sample Run Output.\n"
                "4. **Edge Cases Table:** Provide a Markdown table testing 2-3 borderline/edge inputs (such as boundary values, zero, or negative inputs) and their expected outputs.\n"
                "5. **Line-by-Line Dry-Run Table:** Trace every line of your code in a clean Markdown table.\n"
                "6. **Common Mistakes & Key Rules:** List 2-3 practical pitfalls to avoid."
            )

        if session_language == "Roman Urdu":
            lang_directive = (
                "CRITICAL LANGUAGE REQUIREMENT: Even if earlier turns in chat history were in English, "
                "you MUST write this ENTIRE response (headings, explanations, analogies, table descriptions, "
                "and edge-case remarks) in natural, fluent **Roman Urdu** (Urdu written in English letters). "
                "Keep only C++ code and syntax in English."
            )
        else:
            lang_directive = (
                "CRITICAL LANGUAGE REQUIREMENT: Write the entire explanation in clear, well-structured **English**."
            )

        adaptation_notes = [lang_directive]
        if not (is_quiz_req or is_quiz_ans):
            adaptation_notes.append(
                "Do NOT include an unsolicited quiz, MCQ, or practice question at the end of this response."
            )
        if from_definition_to_detail:
            adaptation_notes.append(
                "PROGRESSIVE DETAIL MODE: Start with an unmistakably clear textbook-grade definition first, "
                "and then unpack every detail step by step."
            )
        elif str(learner_state.get("learning_pace", "moderate")).lower() == "guided_slow":
            adaptation_notes.append(
                "Explain every C++ keyword, operator, and step patiently for a beginner."
            )

        return {
            "intent": intent,
            "is_quiz_turn": is_quiz_req or is_quiz_ans,
            "structure_hint": structure_hint,
            "adaptation_directive": " ".join(adaptation_notes),
        }

    @staticmethod
    def _map_topics_to_chapters(topic_slugs: list[str]) -> list[int]:
        matched_chapters: list[int] = []
        for idx, meta in CHAPTER_TOPIC_MAP.items():
            chapter_topics = set(meta.get("topics", []))
            if any(slug in chapter_topics for slug in topic_slugs):
                matched_chapters.append(idx)
        return sorted(matched_chapters)

    async def check_locked_chapter_notice(
        self, current_user: dict, retrieved_chunks: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        topic_slugs = [c.get("topic", "") for c in retrieved_chunks if c.get("topic")]
        matched_chapters = self._map_topics_to_chapters(topic_slugs)
        if not matched_chapters:
            return None

        unlocked_set = set(await self.get_user_unlocked_chapters(current_user))
        if any(ch_idx in unlocked_set for ch_idx in matched_chapters):
            return None

        target_idx = matched_chapters[0]
        target_meta = CHAPTER_TOPIC_MAP[target_idx]
        return {
            "chapter_index": target_idx,
            "chapter_title": target_meta["title"],
            "track": target_meta["track"],
            "message": (
                f"Syllabus Note: This topic is covered in Chapter {target_idx} "
                f"({target_meta['title']}), which is currently locked in your roadmap."
            ),
        }

    def _build_generator_prompts(
        self,
        original_query: str,
        plan: dict[str, Any],
        chunks: list[dict[str, Any]],
        chat_history: list[dict[str, Any]],
        session_language: str,
    ) -> list[dict[str, str]]:
        context_blocks = []
        for i, ch in enumerate(chunks[:5], start=1):
            context_blocks.append(
                f"[Syllabus Reference {i}: {ch.get('title', 'Curriculum')}]\n"
                f"{ch.get('content', '')}"
            )
        grounded_context = "\n\n---\n\n".join(context_blocks)

        extra_quiz_rule = ""
        if plan.get("intent") not in ("quiz_evaluation", "beginner_supportive_explanation"):
            extra_quiz_rule = (
                "3. **Include Edge Cases:** Include a clean Markdown **Edge Cases** table testing 2-3 boundary "
                "or tricky inputs (e.g., exact threshold values, zero, negative numbers) and their expected results.\n"
            )

        system_prompt = (
            "You are CRAFT's AI programming tutor, grounded in the verified curriculum rules below.\n\n"
            "STRICT OUTPUT & FORMATTING RULES:\n"
            "1. **No Meta-Announcements:** NEVER mention internal formatting instructions such as 'cpp block', "
            "'output block', 'Markdown table', or 'pedagogical layout' in your reply, and NEVER begin with a "
            "checklist describing how your answer is structured. Jump directly into the teaching content.\n"
            "2. **Single Output Per Program:** For each C++ program (fenced with ```cpp), provide ONLY ONE "
            "sample console output (fenced with ```output). NEVER duplicate or repeat the same output block twice.\n"
            f"{extra_quiz_rule}"
            "4. **Clean Markdown Tables Only:** Use standard pipe syntax (`| Col 1 | Col 2 |` and `| --- | --- |`). "
            "NEVER use raw HTML tags like `<br>` or `<b>`.\n"
            "5. Never fabricate external URLs.\n"
            f"6. **Structure:** {plan['structure_hint']}\n"
            f"7. **Language & Depth:** {plan['adaptation_directive']}\n\n"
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
    def _build_offline_grounded_fallback(
        chunks: list[dict[str, Any]], note: str | None = None
    ) -> str:
        lead_chunk = chunks[0]
        body_parts = []
        if note:
            body_parts.append(f"> {note}\n")
        body_parts.append(f"### {lead_chunk.get('title', 'Curriculum Concept')}\n")
        for ch in chunks[:3]:
            body_parts.append(_strip_br_tags(ch.get("content", "").strip()))
        return "\n\n".join(body_parts)

    async def stream_ask_response(
        self,
        query: str,
        current_user: dict[str, Any],
        chat_history: list[dict[str, Any]],
        session_language: str = "English",
        scope_mode: str = "open",
        selected_chapter: int | None = None,
    ) -> AsyncGenerator[tuple[str, dict[str, Any]], None]:
        # Handle casual greetings cleanly without chapter lock notices or syllabus citations
        if self._is_casual_greeting(query):
            is_salam = self._is_salam_greeting(query)
            if session_language == "Roman Urdu":
                prefix = "Wa Alaikum Assalam! " if is_salam else ""
                greeting_reply = (
                    f"{prefix}Main bilkul theek hoon, shukriya! Aap kaise hain?\n\n"
                    "Jab aap tayar hon, to koi bhi C++ ya programming concept pooch sakte hain ya `quiz me` likh kar practice shuru kar sakte hain."
                )
            else:
                prefix = "Wa Alaikum Assalam! " if is_salam else "Hello! "
                greeting_reply = (
                    f"{prefix}I'm doing well, thank you! How are you doing?\n\n"
                    "Whenever you're ready, feel free to ask any C++ or programming question or type `quiz me` to practice."
                )

            yield (
                "metadata",
                {
                    "in_scope": True,
                    "guardrail_triggered": None,
                    "intent": "greeting",
                    "is_quiz_turn": False,
                    "citations": [],
                    "locked_chapter_notice": None,
                    "chapter_scope_mismatch": None,
                },
            )
            for word in re.findall(r"\S+\s*", greeting_reply):
                yield ("token", {"text": word})
                await asyncio.sleep(0.01)

            yield (
                "done",
                {
                    "full_text": greeting_reply,
                    "in_scope": True,
                    "is_quiz_turn": False,
                    "citations": [],
                    "locked_chapter_notice": None,
                    "chapter_scope_mismatch": None,
                },
            )
            return

        learner_state = current_user.get("learner_state", {})
        api_key = self._get_api_key()
        unlocked_chapters = await self.get_user_unlocked_chapters(current_user)

        allowed_chapters: list[int] | None = None
        fallback_chapter_idx: int | None = None
        if scope_mode == "chapters":
            if selected_chapter and selected_chapter in unlocked_chapters:
                allowed_chapters = [selected_chapter]
                fallback_chapter_idx = selected_chapter
            else:
                allowed_chapters = unlocked_chapters
                fallback_chapter_idx = unlocked_chapters[-1] if unlocked_chapters else 1
        else:
            fallback_chapter_idx = unlocked_chapters[-1] if unlocked_chapters else 1

        yield (
            "status",
            {
                "stage": "planner",
                "message": "Understanding your question...",
            },
        )
        normalized_english_query = await self.normalize_query_for_rag(
            query, chat_history, api_key, fallback_chapter_idx=fallback_chapter_idx
        )
        plan = self.plan_query(
            query,
            normalized_english_query,
            session_language,
            learner_state,
            chat_history,
        )

        yield (
            "status",
            {
                "stage": "retrieval",
                "message": "Searching syllabus knowledge base...",
            },
        )
        rag_result = await asyncio.to_thread(
            rag_engine.retrieve,
            query=normalized_english_query,
            chapter_index=None,
            top_k=6,
            allowed_chapter_indices=None,
        )

        is_interactive_or_followup = bool(
            self._is_learning_help_request(query)
            or self._is_conversational_followup(query)
            or self._is_answering_prior_quiz(query, chat_history)
        )

        if not rag_result.get("in_scope") and not is_interactive_or_followup:
            if session_language == "Roman Urdu":
                guardrail_msg = (
                    "Yeh sawal abhi ke programming syllabus scope se bahar lag raha hai. "
                    "Barae meharbani apne curriculum ke programming concepts se mutaliq sawal poochein."
                )
            else:
                guardrail_msg = (
                    "This question appears to be outside the current programming syllabus scope. "
                    "Please ask a question related to the programming concepts in your curriculum."
                )

            yield (
                "metadata",
                {
                    "in_scope": False,
                    "guardrail_triggered": rag_result.get("guardrail_triggered"),
                    "intent": plan["intent"],
                    "citations": [],
                    "locked_chapter_notice": None,
                    "chapter_scope_mismatch": None,
                },
            )
            for word in re.findall(r"\S+\s*", guardrail_msg):
                yield ("token", {"text": word})
                await asyncio.sleep(0.012)

            yield (
                "done",
                {
                    "full_text": guardrail_msg,
                    "in_scope": False,
                    "citations": [],
                    "locked_chapter_notice": None,
                    "chapter_scope_mismatch": None,
                },
            )
            return

        chunks = rag_result.get("chunks", [])
        citations = rag_result.get("citations", [])

        if scope_mode == "chapters" and chunks and not is_interactive_or_followup:
            topic_slugs = [c.get("topic", "") for c in chunks if c.get("topic")]
            matched_chapters = self._map_topics_to_chapters(topic_slugs)
            if matched_chapters and allowed_chapters is not None:
                if not any(ch_idx in allowed_chapters for ch_idx in matched_chapters):
                    target_idx = matched_chapters[0]
                    target_meta = CHAPTER_TOPIC_MAP[target_idx]
                    if session_language == "Roman Urdu":
                        mismatch_msg = (
                            f"Yeh concept **Chapter {target_idx} ({target_meta['title']})** mein aata hai, "
                            "jo abhi aap ke selected chapter scope mein shamil nahi hai. "
                            "Agar aap is topic ko abhi samajhna chahte hain to neeche **Open Curriculum** mode par "
                            "switch karke pooch sakte hain."
                        )
                    else:
                        mismatch_msg = (
                            f"This concept is covered in **Chapter {target_idx} ({target_meta['title']})**, "
                            "which is outside your currently selected chapter scope. "
                            "Switch to **Open Curriculum** mode below if you would like to explore it right away."
                        )

                    mismatch_payload = {
                        "chapter_index": target_idx,
                        "chapter_title": target_meta["title"],
                        "original_query": query.strip(),
                    }
                    yield (
                        "metadata",
                        {
                            "in_scope": True,
                            "guardrail_triggered": None,
                            "intent": "chapter_scope_mismatch",
                            "citations": [],
                            "locked_chapter_notice": None,
                            "chapter_scope_mismatch": mismatch_payload,
                        },
                    )
                    for word in re.findall(r"\S+\s*", mismatch_msg):
                        yield ("token", {"text": word})
                        await asyncio.sleep(0.012)

                    yield (
                        "done",
                        {
                            "full_text": mismatch_msg,
                            "in_scope": True,
                            "citations": [],
                            "locked_chapter_notice": None,
                            "chapter_scope_mismatch": mismatch_payload,
                        },
                    )
                    return

                allowed_topics: set[str] = set()
                for a_idx in allowed_chapters:
                    allowed_topics.update(CHAPTER_TOPIC_MAP.get(a_idx, {}).get("topics", []))
                scoped_chunks = [c for c in chunks if c.get("topic") in allowed_topics]
                if scoped_chunks:
                    chunks = scoped_chunks
                    allowed_urls = {c.get("source_url") for c in scoped_chunks if c.get("source_url")}
                    scoped_citations = [cit for cit in citations if cit.get("source_url") in allowed_urls]
                    if scoped_citations:
                        citations = scoped_citations

        locked_notice = (
            await self.check_locked_chapter_notice(current_user, chunks)
            if scope_mode == "open" and chunks and not self._is_learning_help_request(query)
            else None
        )

        yield (
            "metadata",
            {
                "in_scope": True,
                "guardrail_triggered": None,
                "intent": plan["intent"],
                "is_quiz_turn": plan["is_quiz_turn"],
                "citations": citations,
                "locked_chapter_notice": locked_notice,
                "chapter_scope_mismatch": None,
            },
        )

        yield (
            "status",
            {
                "stage": "generator",
                "message": "Writing response...",
            },
        )

        if not api_key or api_key.startswith("yahan_"):
            fallback_text = self._build_offline_grounded_fallback(
                chunks,
                note="API key is not configured yet. Showing grounded excerpts from your syllabus knowledge base.",
            )
            for token in re.findall(r"\S+\s*", fallback_text):
                yield ("token", {"text": token})
                await asyncio.sleep(0.01)
            yield (
                "done",
                {
                    "full_text": fallback_text,
                    "in_scope": True,
                    "is_quiz_turn": plan["is_quiz_turn"],
                    "citations": citations,
                    "locked_chapter_notice": locked_notice,
                    "chapter_scope_mismatch": None,
                },
            )
            return

        messages = self._build_generator_prompts(
            query, plan, chunks, chat_history, session_language
        )
        accumulated_tokens: list[str] = []

        try:
            model_name = await self._resolve_active_groq_model(api_key)

            async with httpx.AsyncClient(timeout=60.0) as client:
                for attempt in range(2):
                    accumulated_tokens.clear()
                    async with client.stream(
                        "POST",
                        GROQ_CHAT_URL,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model_name,
                            "messages": messages,
                            "temperature": 0.35,
                            "max_tokens": 2400,
                            "stream": True,
                        },
                    ) as response:
                        if response.status_code != 200:
                            err_raw = (await response.aread()).decode("utf-8", errors="ignore")
                            if (
                                attempt == 0
                                and response.status_code in (400, 404)
                                and ("model" in err_raw.lower())
                            ):
                                model_name = await self._resolve_active_groq_model(
                                    api_key, force_refresh=True
                                )
                                continue

                            if response.status_code == 401:
                                raise RuntimeError(
                                    "Invalid API key configured in backend/.env. Please verify your GROQ_API_KEY."
                                )
                            if response.status_code == 429:
                                raise RuntimeError(
                                    "Rate limit reached on the AI service. Please wait a few seconds and try again."
                                )
                            raise RuntimeError(
                                "Unable to generate a response right now. Please check your API key or try again."
                            )

                        async for raw_line in response.aiter_lines():
                            line = raw_line.strip()
                            if not line or not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                chunk_json = json.loads(data_str)
                                delta = (
                                    chunk_json.get("choices", [{}])[0]
                                    .get("delta", {})
                                    .get("content")
                                )
                                if delta:
                                    cleaned_delta = _strip_br_tags(delta)
                                    accumulated_tokens.append(cleaned_delta)
                                    yield ("token", {"text": cleaned_delta})
                            except json.JSONDecodeError:
                                continue
                        break

            final_text = _strip_br_tags("".join(accumulated_tokens)).strip()
            if not final_text:
                final_text = self._build_offline_grounded_fallback(chunks)
                yield ("token", {"text": final_text})

            yield (
                "done",
                {
                    "full_text": final_text,
                    "in_scope": True,
                    "is_quiz_turn": plan["is_quiz_turn"],
                    "citations": citations,
                    "locked_chapter_notice": locked_notice,
                    "chapter_scope_mismatch": None,
                },
            )
        except Exception as exc:
            yield ("error", {"message": str(exc)})


ask_agent_service = AskCraftMultiAgentService()