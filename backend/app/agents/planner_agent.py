import re
from typing import Any
from app.services.rag_engine import CHAPTER_TOPIC_MAP


def infer_learner_level(learner_state: dict | None) -> str:
    """
    Single source of truth for inferring student tier ('beginner', 'intermediate', 'advanced')
    from MongoDB learner_state.
    """
    state = learner_state or {}
    explicit = str(state.get("inferred_level", "")).strip().lower()
    depth = str(state.get("question_profile", {}).get("dominant_depth", "")).strip().lower()
    pace = str(state.get("learning_pace", "moderate")).strip().lower()
    cognitive = str(state.get("question_cognitive_depth", "applied")).strip().lower()

    if depth == "level_3" or explicit == "advanced" or (pace == "fast" and cognitive == "analytical"):
        return "advanced"
    if depth == "level_2" or explicit == "intermediate" or (
        pace == "moderate" and cognitive in ("applied", "analytical")
    ):
        return "intermediate"
    return "beginner"


def _build_structure_hint_by_level(level: str, intent: str, explanation_style: str) -> str:
    use_analogy = "analogy" in explanation_style
    use_dry_run = "dry_run" in explanation_style

    if intent == "beginner_supportive_explanation":
        return (
            "IMPORTANT: The student wants to learn C++/programming from the beginning. "
            "Do NOT pick a random narrow example. Do NOT ask an unsolicited quiz or MCQ.\n"
            "1. **Warm Welcome & Clear Roadmap:** Briefly outline the beginner learning sequence.\n"
            "2. **Step 1 — Your First C++ Program:** Show a clean, classic 'Hello, World!' C++17 program with its console output.\n"
            "3. **Line-by-Line Beginner Breakdown:** Explain each line in simple, jargon-free language.\n"
            "4. **Friendly Next Step:** Ask which step they want to explore next."
        )

    if intent == "interactive_quiz":
        return (
            "Ask the student ONE clear, engaging practice question on the current topic so they can test their understanding. "
            "Follow the level-calibrated question format strictly. "
            "Do NOT reveal the answer yet — invite the student to reply with their answer."
        )

    if intent == "quiz_evaluation":
        return (
            "IMPORTANT: The student is replying with their answer to the exact question asked in the "
            "immediately preceding message. Do NOT start a new unrelated lecture.\n"
            "1. **Direct Answer Check:** State clearly whether Correct, Partially Correct, or Incorrect, explaining why.\n"
            "2. **Quick Clarification (if needed):** Show the exact trace or output if they missed something.\n"
            "3. **Next Practice Question:** Ask ONE new follow-up practice question and wait for their reply."
        )

    if intent == "concept_comparison":
        return (
            "1. Start with a crystal-clear basic definition of both concepts.\n"
            "2. Provide a clean Markdown comparison table.\n"
            "3. Write a fresh, original compilable C++17 example showing both in action, followed by ONE Sample Run Output.\n"
            "4. Include an **Edge Cases Table** showing borderline inputs and expected behavior.\n"
            "5. Highlight key rules and common beginner mistakes."
        )

    if intent == "additional_examples":
        return (
            "Start directly with Example 1.\n"
            "Provide **2 completely fresh, practical C++17 examples** on the current topic.\n"
            "For EACH example include: Real-World Scenario, Compilable Code, Sample Run Output, and Line-by-Line Dry-Run Table."
        )

    if level == "beginner":
        analogy_line = (
            "1. **Basic Definition & Real-World Analogy:** Start with a crystal-clear, easy-to-grasp definition and everyday analogy.\n"
            if use_analogy
            else "1. **Basic Definition:** Start with a crystal-clear, simple definition.\n"
        )
        dry_run_line = (
            "5. **Line-by-Line Dry-Run Table:** Trace every line of your code in a clean Markdown table.\n"
            if use_dry_run
            else ""
        )
        return (
            f"{analogy_line}"
            "2. **Step-by-Step Mechanics:** Explain how it works in C++ in simple terms, avoiding jargon.\n"
            "3. **Fresh Simple C++17 Example:** One short, practical, compilable program with ONE Sample Run Output.\n"
            "4. **Common Beginner Mistakes:** List 2 simple pitfalls to avoid.\n"
            f"{dry_run_line}"
            "Note: Do NOT include complex edge cases yet — keep it simple and approachable for a beginner."
        )

    if level == "intermediate":
        dry_run_line = (
            "5. **Line-by-Line Dry-Run Table:** Trace your code in a clean Markdown table.\n"
            if use_dry_run
            else ""
        )
        return (
            "1. **Definition & Mechanics:** Clear definition and how it works in C++.\n"
            "2. **Practical C++17 Example:** A fresh, compilable program with ONE Sample Run Output.\n"
            "3. **Edge Cases Table:** A Markdown table with 2-3 borderline inputs and expected outputs.\n"
            "4. **Common Mistakes & Key Rules:** 2-3 practical pitfalls to avoid.\n"
            f"{dry_run_line}"
        )

    return (
        "1. **Deep Mechanics & Internals:** Explain how it works internally in C++ at a technical level.\n"
        "2. **Complex C++17 Example:** A fresh, compilable program demonstrating advanced usage, with ONE Sample Run Output.\n"
        "3. **Edge Cases Table:** A Markdown table covering boundary values, undefined behavior, and tricky inputs.\n"
        "4. **Performance & Best Practices:** Note complexity, memory considerations, and when to use/avoid this feature.\n"
        "5. **Common Pitfalls:** 2-3 technical mistakes advanced developers make."
    )


class PlannerAgent:
    """
    Central Planner Agent:
    Infers the student's 3-tier level ('beginner', 'intermediate', 'advanced'),
    decides intent, adapts scaffolding, and routes requests across Practice Workspace,
    Assessments, and Ask CRAFT to Generator Agent, Assessment Agent, or Critic Agent.
    """

    def plan_orchestration(
        self,
        action: str,
        code: str = "",
        query: str = "",
        task_prompt: str = "",
        chapter_index: int | None = None,
        attempt_number: int = 1,
        learner_state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        learner_state = learner_state or {}
        pace = str(learner_state.get("learning_pace", "moderate")).lower()
        scaffolding = str(learner_state.get("hint_scaffolding", "moderate")).lower()
        explanation_style = str(learner_state.get("explanation_style", "balanced")).lower()
        cognitive_depth = str(learner_state.get("question_cognitive_depth", "applied")).lower()
        level = infer_learner_level(learner_state)

        cleaned_action = (action or "").strip().lower()
        has_code = bool((code or "").strip())

        if cleaned_action == "generate_assessment":
            route = "assessment_generate"
            pipeline_steps = [
                "Planner Agent",
                "Learner Model (MongoDB)",
                "RAG Syllabus Retriever",
                "Assessment Agent",
            ]
        elif cleaned_action == "grade_assessment":
            route = "assessment_grade"
            pipeline_steps = [
                "Planner Agent",
                "Execution Sandbox",
                "Critic Agent",
                "Assessment Agent",
                "Learner Model (MongoDB)",
            ]
        elif cleaned_action == "clarify_task":
            route = "generator_clarify_task"
            pipeline_steps = ["Planner Agent", "Generator Agent"]
        elif cleaned_action == "practice_task" or (
            not has_code and "practice" in (query or "").lower()
        ):
            route = "assessment_practice_task"
            pipeline_steps = [
                "Planner Agent",
                "Learner Model (MongoDB)",
                "RAG Syllabus Retriever",
                "Assessment Agent",
            ]
        elif cleaned_action in ("run_and_analyze", "critique_code") or has_code:
            route = "sandbox_and_critic"
            pipeline_steps = [
                "Planner Agent",
                "Execution Sandbox",
                "Critic Agent",
                "Assessment Agent",
            ]
        else:
            route = "generator_concept"
            pipeline_steps = [
                "Planner Agent",
                "RAG Syllabus Retriever",
                "Generator Agent",
            ]

        rag_search_query = self._build_rag_search_query(
            code=code,
            query=query,
            task_prompt=task_prompt,
            chapter_index=chapter_index,
        )

        unlock_full_solution = attempt_number >= 2 if level == "advanced" else attempt_number >= 3

        if level == "beginner" or pace == "guided_slow" or scaffolding == "high":
            hint_granularity = "detailed_step_by_step"
        elif level == "advanced" or (pace == "fast" and scaffolding == "low"):
            hint_granularity = "concise_analytical"
        else:
            hint_granularity = "balanced_pedagogical"

        assessment_config = {
            "level": level,
            "question_types": self._get_question_types_for_level(level),
            "rotating_part_b_types": [
                "scenario",
                "predict_output",
                "error_finding",
                "fill_in_the_blanks",
            ],
            "difficulty": self._get_difficulty_for_level(level),
        }

        return {
            "agent": "Planner Agent",
            "route": route,
            "pipeline_steps": pipeline_steps,
            "rag_search_query": rag_search_query,
            "attempt_number": attempt_number,
            "unlock_full_solution": unlock_full_solution,
            "hint_granularity": hint_granularity,
            "target_chapter_index": chapter_index,
            "inferred_level": level,
            "assessment_config": assessment_config,
            "learner_state": {
                "learning_pace": pace,
                "hint_scaffolding": scaffolding,
                "explanation_style": explanation_style,
                "question_cognitive_depth": cognitive_depth,
                "inferred_level": level,
            },
        }

    @staticmethod
    def _get_question_types_for_level(level: str) -> list[str]:
        if level == "beginner":
            return ["mcq_syntax", "output_predict_simple", "fill_blank"]
        if level == "intermediate":
            return ["mcq_concept", "output_predict", "scenario_based", "debug_code"]
        return ["scenario_based", "debug_code", "optimize_code", "write_function"]

    @staticmethod
    def _get_difficulty_for_level(level: str) -> str:
        mapping = {
            "beginner": "low_to_medium",
            "intermediate": "medium",
            "advanced": "medium_to_high",
        }
        return mapping.get(level, "medium")

    @staticmethod
    def _contains_cpp_debug_snippet(query: str) -> bool:
        q = query or ""
        has_code_tokens = bool(
            re.search(
                r"(#include\s*<|int\s+main\s*\(|std::cout|std::cin|\bcout\s*<<|\bcin\s*>>|;\s*$)",
                q,
                re.MULTILINE,
            )
        )
        asks_debug = bool(
            re.search(
                r"\b(error|bug|fix|wrong|not\s*working|masla|ghalti|debug|issue|compile|output\s*ni|output\s*nahi)\b",
                q,
                re.IGNORECASE,
            )
        )
        return has_code_tokens and (asks_debug or len(q.splitlines()) >= 3)

    def plan_ask_turn(
        self,
        original_query: str,
        normalized_english_query: str,
        session_language: str,
        learner_state: dict[str, Any] | None,
        is_quiz_req: bool,
        is_quiz_ans: bool,
        is_learning_help: bool,
        is_more_examples: bool,
    ) -> dict[str, Any]:
        learner_state = learner_state or {}
        lowered_orig = (original_query or "").lower()
        lowered_norm = (normalized_english_query or "").lower()

        level = infer_learner_level(learner_state)
        pace = str(learner_state.get("learning_pace", "moderate")).lower()
        explanation_style = str(learner_state.get("explanation_style", "balanced")).lower()
        hint_scaffolding = str(learner_state.get("hint_scaffolding", "moderate")).lower()

        from_definition_to_detail = bool(
            is_learning_help
            or re.search(
                r"\b(defination|definition|basic|zero|shuru|step\s*by\s*step|detail|details|tafseel|smjh\s*nahi|samajh\s*nahi)\b",
                lowered_orig,
            )
        )

        if is_quiz_ans:
            intent = "quiz_evaluation"
            routed_agent = "Assessment Agent"
            routed_agent_key = "assessment"
            pipeline_steps = ["Planner Agent", "Assessment Agent"]
            structure_hint = _build_structure_hint_by_level(level, intent, explanation_style)

        elif is_quiz_req:
            intent = "interactive_quiz"
            routed_agent = "Assessment Agent"
            routed_agent_key = "assessment"
            pipeline_steps = ["Planner Agent", "RAG Syllabus Retriever", "Assessment Agent"]
            structure_hint = _build_structure_hint_by_level(level, intent, explanation_style)

        elif self._contains_cpp_debug_snippet(original_query):
            intent = "socratic_code_debug"
            routed_agent = "Critic Agent"
            routed_agent_key = "critic"
            pipeline_steps = ["Planner Agent", "RAG Syllabus Retriever", "Critic Agent"]
            if level == "beginner":
                socratic_detail = (
                    "Give 2-3 very clear, direct Socratic hints pointing to the exact line/operator. "
                    "Name the line number and what to look for in simple language."
                )
            elif level == "intermediate":
                socratic_detail = (
                    "Give 2 Socratic hints pointing to the line/operator and concept category without giving the fix."
                )
            else:
                socratic_detail = (
                    "Give 1 concise high-level Socratic hint identifying the error category so the student resolves it independently."
                )
            structure_hint = (
                "SOCRATIC DEBUGGING MODE (NO SPOON-FEEDING):\n"
                "1. Identify the exact syntax or logic issue in the student's C++ snippet.\n"
                f"2. {socratic_detail}\n"
                "3. Ask a guiding question so the student fixes the line themselves."
            )

        elif is_learning_help:
            intent = "beginner_supportive_explanation"
            routed_agent = "Generator Agent"
            routed_agent_key = "generator"
            pipeline_steps = ["Planner Agent", "RAG Syllabus Retriever", "Generator Agent"]
            structure_hint = _build_structure_hint_by_level(level, intent, explanation_style)

        elif is_more_examples:
            intent = "additional_examples"
            routed_agent = "Generator Agent"
            routed_agent_key = "generator"
            pipeline_steps = ["Planner Agent", "RAG Syllabus Retriever", "Generator Agent"]
            structure_hint = _build_structure_hint_by_level(level, intent, explanation_style)

        elif any(w in lowered_norm for w in ["difference", "compare", "vs", "versus"]):
            intent = "concept_comparison"
            routed_agent = "Generator Agent"
            routed_agent_key = "generator"
            pipeline_steps = ["Planner Agent", "RAG Syllabus Retriever", "Generator Agent"]
            structure_hint = _build_structure_hint_by_level(level, intent, explanation_style)

        else:
            intent = "comprehensive_lecture"
            routed_agent = "Generator Agent"
            routed_agent_key = "generator"
            pipeline_steps = ["Planner Agent", "RAG Syllabus Retriever", "Generator Agent"]
            structure_hint = _build_structure_hint_by_level(level, intent, explanation_style)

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
        elif level == "beginner" or pace == "guided_slow" or hint_scaffolding == "high":
            adaptation_notes.append(
                "Explain every C++ keyword, operator, and step patiently for a beginner using simple everyday language."
            )

        if "analogy" in explanation_style and intent == "comprehensive_lecture":
            adaptation_notes.append(
                "ANALOGY MODE: Include a clear real-world analogy to explain the concept before the code example."
            )

        if "dry_run" in explanation_style and intent in ("comprehensive_lecture", "additional_examples"):
            adaptation_notes.append(
                "DRY RUN MODE: Include a step-by-step line-by-line trace table showing variable values at each step."
            )

        if level == "beginner":
            adaptation_notes.append(
                "USER LEVEL: Beginner — keep explanations simple, avoid advanced jargon, and use small clear examples."
            )
        elif level == "advanced":
            adaptation_notes.append(
                "USER LEVEL: Advanced — use technical terminology, include performance/memory notes and edge cases, and skip basic definitions."
            )
        else:
            adaptation_notes.append(
                "USER LEVEL: Intermediate — balance conceptual clarity with practical C++ depth."
            )

        return {
            "agent": "Planner Agent",
            "routed_agent": routed_agent,
            "routed_agent_key": routed_agent_key,
            "pipeline_steps": pipeline_steps,
            "intent": intent,
            "is_quiz_turn": is_quiz_req or is_quiz_ans,
            "structure_hint": structure_hint,
            "adaptation_directive": " ".join(adaptation_notes),
            "inferred_level": level,
            "explanation_style": explanation_style,
            "hint_scaffolding": hint_scaffolding,
            "assessment_config": {
                "level": level,
                "question_types": self._get_question_types_for_level(level),
                "difficulty": self._get_difficulty_for_level(level),
            },
        }

    @staticmethod
    def _build_rag_search_query(
        code: str,
        query: str,
        task_prompt: str,
        chapter_index: int | None,
    ) -> str:
        if chapter_index and chapter_index in CHAPTER_TOPIC_MAP:
            meta = CHAPTER_TOPIC_MAP[chapter_index]
            topics_str = ", ".join(meta.get("topics", [])[:4])
            base = f"C++ {meta['title']} ({topics_str})"
            if task_prompt:
                return f"{base} — {task_prompt[:180]}"
            return base

        if query and query.strip():
            return f"C++ programming {query.strip()[:220]}"

        detected_features: list[str] = []
        src = code or ""
        feature_checks = [
            (r"\b(for|while|do)\b", "loops iteration"),
            (r"\b(if|else|switch)\b", "conditional statements control flow"),
            (r"\b(vector|array)\b", "std::vector std::array containers"),
            (r"\b(class|struct|public:|private:)\b", "classes structs OOP encapsulation"),
            (r"\b(virtual|override)\b", "inheritance virtual functions polymorphism"),
            (r"\btemplate\s*<", "templates generic programming"),
            (r"\b(try|catch|throw)\b", "exception handling"),
            (r"\b(int|double|float|char|bool|std::string)\b", "variables data types initialization"),
            (r"\b(std::cout|std::cin|cout|cin)\b", "input output streams"),
        ]
        for pattern, label in feature_checks:
            if re.search(pattern, src):
                detected_features.append(label)

        if detected_features:
            return "C++ " + " ".join(detected_features[:4])
        return "C++ basic program structure variables input output"


planner_agent = PlannerAgent()