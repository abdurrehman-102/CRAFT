import asyncio
from datetime import datetime, timezone
import hashlib
from typing import Any
from bson import ObjectId
from app.agents.planner_agent import planner_agent
from app.agents.generator_agent import generator_agent
from app.agents.critic_agent import critic_agent
from app.agents.assessment_agent import assessment_agent
from app.database import progress_collection
from app.services.code_sandbox_service import code_sandbox_service
from app.services.rag_engine import CHAPTER_TOPIC_MAP, rag_engine

workspace_submissions_collection = progress_collection.database["workspace_submissions"]


class CentralMultiAgentOrchestrator:
    """
    Central Multi-Agent Orchestrator:
    Routes incoming requests through the Planner Agent first, then invokes
    RAG, Cloud Sandbox (Sample + Hidden Edge-Case tests), Generator Agent,
    Critic Agent, or Assessment Agent diagnostics.
    """

    async def get_unlocked_chapters(self, current_user: dict) -> list[int]:
        raw_id = current_user.get("_id")
        oid = (
            ObjectId(raw_id)
            if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
            else raw_id
        )
        progress_doc = await progress_collection.find_one(
            {"user_id": {"$in": [oid, str(raw_id)]}}
        )
        unlocked: list[int] = []
        if progress_doc:
            for ch in progress_doc.get("chapters", []):
                if ch.get("status") in ("active", "completed"):
                    idx = int(ch.get("chapter_index", 0))
                    if idx in CHAPTER_TOPIC_MAP:
                        unlocked.append(idx)
        return sorted(set(unlocked))

    @staticmethod
    def _compute_problem_fingerprint(task_context: dict | None, code: str) -> str:
        if task_context and task_context.get("title"):
            raw = f"task::{task_context.get('chapter_index', 0)}::{task_context['title']}"
        else:
            lines = [ln.strip() for ln in (code or "").splitlines() if ln.strip()]
            head_sig = "|".join(lines[:4]) if lines else "empty"
            raw = f"sandbox::{head_sig}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    async def _resolve_attempt_number(
        self, user_id_str: str, fingerprint: str
    ) -> int:
        recent_cursor = (
            workspace_submissions_collection.find(
                {"user_id": user_id_str, "fingerprint": fingerprint}
            )
            .sort("created_at", -1)
            .limit(10)
        )
        recent_docs = await recent_cursor.to_list(length=10)
        consecutive_failures = 0
        for doc in recent_docs:
            if doc.get("status_verdict") == "passed":
                break
            consecutive_failures += 1
        return consecutive_failures + 1

    async def dispatch(
        self,
        current_user: dict,
        action: str,
        code: str = "",
        stdin_data: str = "",
        query: str = "",
        chapter_index: int | None = None,
        task_context: dict | None = None,
        exclude_titles: list[str] | None = None,
    ) -> dict[str, Any]:
        user_id_str = str(current_user.get("_id", ""))
        learner_state = current_user.get("learner_state", {})
        unlocked_chapters = await self.get_unlocked_chapters(current_user)

        fingerprint = self._compute_problem_fingerprint(task_context, code)
        attempt_number = (
            await self._resolve_attempt_number(user_id_str, fingerprint)
            if action in ("run_and_analyze", "critique_code") or (code or "").strip()
            else 1
        )

        # Step 1: Planner Agent classifies intent and adapts scaffolding to learner_state
        plan = planner_agent.plan_orchestration(
            action=action,
            code=code,
            query=query,
            task_prompt=(task_context or {}).get("problem_statement", ""),
            chapter_index=chapter_index,
            attempt_number=attempt_number,
            learner_state=learner_state,
        )

        # Route A1: Clarify an active Practice Challenge scenario without giving away code
        if plan["route"] == "generator_clarify_task":
            if not task_context:
                raise ValueError("No active practice challenge to clarify.")
            if not query or not query.strip():
                raise ValueError("Please enter your question about the scenario.")
            clarification_text = await generator_agent.clarify_practice_task(
                task_context=task_context,
                student_question=query.strip(),
                learner_state=learner_state,
            )
            return {
                "route": plan["route"],
                "pipeline_steps": plan["pipeline_steps"],
                "clarification": clarification_text,
            }

        # Step 2: Retrieve syllabus grounding chunks via ChromaDB RAG
        rag_res = await asyncio.to_thread(
            rag_engine.retrieve,
            query=plan["rag_search_query"],
            chapter_index=None,
            top_k=4,
            allowed_chapter_indices=None,
        )
        rag_chunks = rag_res.get("chunks", [])

        # Route A2: Generator Agent creates a unique, learner-pace-adapted Practice Challenge
        if plan["route"] == "generator_practice_task":
            if not unlocked_chapters:
                raise ValueError(
                    "No chapters unlocked yet. Unlock a chapter from Curriculum or Study first."
                )
            target_ch = (
                chapter_index
                if chapter_index and chapter_index in unlocked_chapters
                else unlocked_chapters[-1]
            )
            practice_task = await generator_agent.generate_practice_task(
                chapter_index=target_ch,
                rag_chunks=rag_chunks,
                learner_state=learner_state,
                exclude_titles=exclude_titles or [],
            )
            return {
                "route": plan["route"],
                "pipeline_steps": plan["pipeline_steps"],
                "planner_plan": plan,
                "practice_task": practice_task,
                "unlocked_chapters": [
                    {
                        "chapter_index": idx,
                        "title": CHAPTER_TOPIC_MAP[idx]["title"],
                    }
                    for idx in unlocked_chapters
                ],
            }

        # Route B: Secure Cloud Sandbox Execution (Sample + Hidden Edge Case) + Critic Agent Review
        used_custom_stdin = False
        effective_stdin = stdin_data
        if task_context and not (stdin_data or "").strip():
            sample_in = (task_context.get("sample_stdin") or "").strip()
            effective_stdin = f"{sample_in}\n" if sample_in else ""
        elif task_context and (stdin_data or "").strip():
            sample_in = (task_context.get("sample_stdin") or "").strip()
            used_custom_stdin = (stdin_data or "").strip() != sample_in

        hidden_in = (task_context or {}).get("hidden_stdin", "").strip()
        should_run_hidden = bool(
            task_context and not used_custom_stdin and hidden_in
        )

        if should_run_hidden:
            sandbox_result, hidden_sandbox_result = await asyncio.gather(
                code_sandbox_service.execute_cpp20(
                    code=code,
                    stdin_data=effective_stdin,
                    user_key=user_id_str,
                ),
                code_sandbox_service.execute_cpp20(
                    code=code,
                    stdin_data=f"{hidden_in}\n",
                    user_key=user_id_str,
                ),
            )
        else:
            sandbox_result = await code_sandbox_service.execute_cpp20(
                code=code,
                stdin_data=effective_stdin,
                user_key=user_id_str,
            )
            hidden_sandbox_result = None

        critique = await critic_agent.evaluate_execution(
            student_code=code,
            stdin_data=effective_stdin,
            sandbox_result=sandbox_result,
            planner_plan=plan,
            rag_chunks=rag_chunks,
            task_context=task_context,
            used_custom_stdin=used_custom_stdin,
            hidden_sandbox_result=hidden_sandbox_result,
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        fallback_chapter = unlocked_chapters[-1] if unlocked_chapters else 0
        submission_doc = {
            "user_id": user_id_str,
            "fingerprint": fingerprint,
            "chapter_index": chapter_index or fallback_chapter,
            "attempt_number": attempt_number,
            "compiled": sandbox_result["compiled"],
            "exit_code": sandbox_result["exit_code"],
            "status_verdict": critique["status_verdict"],
            "error_tags": critique["error_tags"],
            "provider": sandbox_result["provider"],
            "created_at": now_iso,
        }
        await workspace_submissions_collection.insert_one(submission_doc)

        return {
            "route": plan["route"],
            "pipeline_steps": plan["pipeline_steps"],
            "planner_plan": plan,
            "execution": sandbox_result,
            "critique": critique,
        }

    async def get_user_workspace_summary(self, current_user: dict) -> dict[str, Any]:
        user_id_str = str(current_user.get("_id", ""))
        unlocked_chapters = await self.get_unlocked_chapters(current_user)

        cursor = (
            workspace_submissions_collection.find({"user_id": user_id_str})
            .sort("created_at", -1)
            .limit(20)
        )
        submissions = await cursor.to_list(length=20)
        diagnostic_profile = assessment_agent.summarize_diagnostic_profile(submissions)

        return {
            "unlocked_chapters": [
                {
                    "chapter_index": idx,
                    "title": CHAPTER_TOPIC_MAP[idx]["title"],
                    "track": CHAPTER_TOPIC_MAP[idx]["track"],
                }
                for idx in unlocked_chapters
            ],
            "diagnostic_profile": diagnostic_profile,
        }


orchestrator_service = CentralMultiAgentOrchestrator()
