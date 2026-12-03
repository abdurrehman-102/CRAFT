import re
from typing import Any
from app.services.rag_engine import CHAPTER_TOPIC_MAP


class PlannerAgent:
    """
    Central Planner Agent:
    Analyzes user intent, payload type (code execution vs. practice task vs. scenario clarification),
    learner_state adaptation parameters, and extracts C++ concepts for RAG retrieval.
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

        cleaned_action = (action or "").strip().lower()
        has_code = bool((code or "").strip())

        if cleaned_action == "clarify_task":
            route = "generator_clarify_task"
            pipeline_steps = [
                "Planner Agent",
                "Generator Agent",
            ]
        elif cleaned_action == "practice_task" or (
            not has_code and "practice" in (query or "").lower()
        ):
            route = "generator_practice_task"
            pipeline_steps = [
                "Planner Agent",
                "RAG Syllabus Retriever",
                "Generator Agent",
            ]
        elif cleaned_action in ("run_and_analyze", "critique_code") or has_code:
            route = "sandbox_and_critic"
            pipeline_steps = [
                "Planner Agent",
                "C++20 Cloud Sandbox",
                "Critic Agent",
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

        # Unlock full reference solution only on Attempt 3 or higher
        unlock_full_solution = attempt_number >= 3

        if pace == "guided_slow" or scaffolding == "high":
            hint_granularity = "detailed_step_by_step"
        elif pace == "fast" and scaffolding == "low":
            hint_granularity = "concise_analytical"
        else:
            hint_granularity = "balanced_pedagogical"

        return {
            "agent": "Planner Agent",
            "route": route,
            "pipeline_steps": pipeline_steps,
            "rag_search_query": rag_search_query,
            "attempt_number": attempt_number,
            "unlock_full_solution": unlock_full_solution,
            "hint_granularity": hint_granularity,
            "target_chapter_index": chapter_index,
            "learner_state": {
                "learning_pace": pace,
                "hint_scaffolding": scaffolding,
                "explanation_style": explanation_style,
                "question_cognitive_depth": cognitive_depth,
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