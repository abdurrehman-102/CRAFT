import asyncio
from datetime import datetime, timezone
import hashlib
import re
from typing import Any
import uuid
from bson import ObjectId
from app.agents.assessment_agent import assessment_agent
from app.agents.critic_agent import critic_agent
from app.agents.generator_agent import generator_agent
from app.agents.planner_agent import infer_learner_level, planner_agent
from app.database import progress_collection
from app.services.code_sandbox_service import code_sandbox_service
from app.services.rag_engine import CHAPTER_TOPIC_MAP, rag_engine

users_collection = progress_collection.database["users"]
workspace_submissions_collection = progress_collection.database["workspace_submissions"]
assessment_sessions_collection = progress_collection.database["assessment_sessions"]
assessment_attempts_collection = progress_collection.database["assessment_attempts"]


def _translate_single_cpp_error(raw_msg: str, code_line: str = "") -> str:
    """
    Translates raw g++ compiler diagnostic messages into clear, student-friendly
    explanations in <1ms without calling an LLM.
    """
    msg = raw_msg.strip()
    low = msg.lower()

    if "expected ';'" in low:
        return "Missing semicolon (;) at the end of this statement."
    if "expected ')'" in low:
        return "Missing closing parenthesis ')' — check your function call or condition brackets."
    if "expected '}'" in low:
        return "Missing closing curly brace '}' — ensure every '{' has a matching '}'."
    if "expected primary-expression" in low:
        return "Incomplete or invalid expression — check for a stray operator or missing value."

    undeclared = re.search(r"'([^']+)' was not declared in this scope", msg)
    if undeclared:
        ident = undeclared.group(1)
        if ident in ("reutrn", "retrun", "retunr"):
            return f"Typo in keyword '{ident}' — did you mean 'return'?"
        if ident in ("cout", "cin", "endl", "string", "vector"):
            return f"'{ident}' requires the 'std::' prefix (e.g., std::{ident}) or the matching header."
        return f"'{ident}' is not declared before use — check spelling or declare its type first."

    if "not a member of 'std'" in low:
        return "This identifier was not found in 'std' — verify spelling or include the required header (such as <iostream> or <string>)."

    if "no match for 'operator<<'" in low or "no match for 'operator>>'" in low:
        return "Invalid stream operator usage — check that you are using '<<' with std::cout and '>>' with std::cin."

    if "cannot convert" in low or "invalid conversion" in low:
        return "Data type mismatch — the value's type does not match the variable or parameter type."

    if "too few arguments" in low:
        return "Too few arguments passed to this function — check the required parameters."
    if "too many arguments" in low:
        return "Too many arguments passed to this function — remove extra arguments."

    if "redeclaration of" in low or "redefinition of" in low:
        return "Duplicate declaration — this variable or function name is already defined in the same scope."

    if "no return statement in function returning non-void" in low:
        return "This function must return a value on every execution path — add a 'return' statement."

    cleaned = re.sub(r"\s*\[-[^\]]+\]\s*$", "", msg)
    return cleaned[0].upper() + cleaned[1:] if cleaned else "Syntax or type error on this line."


def parse_cpp_compiler_errors(stderr_text: str) -> list[dict[str, Any]]:
    """
    Parses g++ stderr output into structured, student-friendly line-by-line cards,
    filtering out internal file names (prog.cc) and non-blocking compiler warnings.
    """
    if not (stderr_text or "").strip():
        return []

    lines = stderr_text.splitlines()
    parsed_errors: list[dict[str, Any]] = []
    seen_keys: set[tuple[int | None, str]] = set()

    err_header_re = re.compile(
        r"^(?:prog\.cc|main\.cpp|<stdin>):(\d+):(?:\d+:)?\s*(?:fatal\s+)?error:\s*(.+)$",
        re.IGNORECASE,
    )
    source_line_re = re.compile(r"^\s*(\d+)\s*\|\s*(.*)$")

    for idx, line in enumerate(lines):
        m = err_header_re.match(line.strip())
        if not m:
            continue

        line_num = int(m.group(1))
        raw_msg = m.group(2).strip()
        code_snippet = ""

        for lookahead in range(idx + 1, min(idx + 4, len(lines))):
            sm = source_line_re.match(lines[lookahead])
            if sm and int(sm.group(1)) == line_num:
                code_snippet = sm.group(2).rstrip()
                break

        friendly = _translate_single_cpp_error(raw_msg, code_snippet)
        dedup_key = (line_num, friendly)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        parsed_errors.append({
            "line": line_num,
            "code_line": code_snippet,
            "friendly_message": friendly,
            "raw_message": re.sub(r"\s*\[-[^\]]+\]\s*$", "", raw_msg),
        })

    if not parsed_errors:
        fallback_line = next(
            (
                ln.strip()
                for ln in lines
                if "error:" in ln.lower() or "undefined reference" in ln.lower()
            ),
            lines[0].strip(),
        )
        fallback_line = re.sub(r"^(?:prog\.cc|main\.cpp):\d+:\d+:\s*", "", fallback_line)
        parsed_errors.append({
            "line": None,
            "code_line": "",
            "friendly_message": _translate_single_cpp_error(fallback_line),
            "raw_message": fallback_line,
        })

    return parsed_errors[:6]


class CentralMultiAgentOrchestrator:
    """
    Central Multi-Agent Orchestrator:
    Coordinates Planner Agent, Generator Agent, Critic Agent, Assessment Agent,
    ChromaDB RAG, MongoDB Learner Model, and Execution Sandbox.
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
    def _compute_problem_fingerprint(
        task_context: dict | None,
        code: str,
        sandbox_session_id: str | None = None,
        sandbox_goal: str = "",
    ) -> str:
        if task_context and task_context.get("title"):
            raw = f"task::{task_context.get('chapter_index', 0)}::{task_context['title']}"
        elif sandbox_session_id and sandbox_session_id.strip():
            goal_sig = (sandbox_goal or "").strip().lower()
            raw = f"sandbox_session::{sandbox_session_id.strip()}::{goal_sig}"
        else:
            lines = [ln.strip() for ln in (code or "").splitlines() if ln.strip()]
            head_sig = "|".join(lines[:4]) if lines else "empty"
            goal_sig = (sandbox_goal or "").strip().lower()
            raw = f"sandbox::{head_sig}::{goal_sig}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    async def _resolve_attempt_number(
        self,
        user_id_str: str,
        fingerprint: str,
        is_challenge_run: bool,
    ) -> int:
        query_filter: dict[str, Any] = {
            "user_id": user_id_str,
            "fingerprint": fingerprint,
            "mode": "challenge" if is_challenge_run else "sandbox",
        }

        recent_cursor = (
            workspace_submissions_collection.find(query_filter)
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

    async def _evaluate_open_assessment_level(
        self,
        current_user: dict,
        chapter_index: int,
        chapter_title: str,
        score_percent: float,
    ) -> dict[str, Any]:
        """
        AssessmentAgent-governed tier adaptation for Open Assessments:
        Allows students (including those who haven't unlocked the Guided Course yet)
        to upgrade or recalibrate their tier (Beginner <-> Intermediate <-> Advanced)
        based strictly on Open Assessment performance.
        """
        if hasattr(assessment_agent, "evaluate_open_assessment_progression"):
            return await assessment_agent.evaluate_open_assessment_progression(
                current_user=current_user,
                chapter_index=chapter_index,
                score_percent=score_percent,
            )

        raw_id = current_user.get("_id")
        user_id_str = str(raw_id or "")
        id_candidates: list[Any] = [user_id_str]
        if isinstance(raw_id, str) and ObjectId.is_valid(raw_id):
            id_candidates.append(ObjectId(raw_id))
        elif isinstance(raw_id, ObjectId):
            id_candidates.append(raw_id)

        raw_state = current_user.get("learner_state")
        learner_state = dict(raw_state) if isinstance(raw_state, dict) else {}
        current_level = infer_learner_level(learner_state)
        topic_label = chapter_title or (
            CHAPTER_TOPIC_MAP[chapter_index]["title"]
            if chapter_index in CHAPTER_TOPIC_MAP
            else "C++ Open Practice"
        )

        new_level = current_level
        reason = ""

        if current_level == "beginner" and score_percent >= 80.0:
            new_level = "intermediate"
            reason = (
                f"Promoted from Beginner to Intermediate after scoring "
                f"{score_percent:.0f}% on Open Assessment ({topic_label})."
            )
        elif current_level == "intermediate" and score_percent >= 85.0:
            new_level = "advanced"
            reason = (
                f"Promoted from Intermediate to Advanced after scoring "
                f"{score_percent:.0f}% on Open Assessment ({topic_label})."
            )
        elif score_percent < 45.0 and current_level in ("advanced", "intermediate"):
            recent_open_cursor = (
                assessment_attempts_collection.find(
                    {"user_id": user_id_str, "mode": "open"}
                )
                .sort("created_at", -1)
                .limit(2)
            )
            recent_open = await recent_open_cursor.to_list(length=2)
            if len(recent_open) >= 2 and all(
                float(doc.get("score_percent", 100.0)) < 45.0 for doc in recent_open
            ):
                new_level = (
                    "intermediate" if current_level == "advanced" else "beginner"
                )
                reason = (
                    f"Recalibrated from {current_level.title()} to {new_level.title()} "
                    f"after two consecutive Open Assessment scores below 45%."
                )

        if new_level == current_level:
            return {
                "level_updated": False,
                "previous_level": current_level,
                "new_level": current_level,
            }

        now_iso = datetime.now(timezone.utc).isoformat()
        if not isinstance(raw_state, dict):
            learner_state["inferred_level"] = new_level
            learner_state["last_adaptation_reason"] = reason
            learner_state["last_level_adapted_at"] = now_iso
            await users_collection.update_one(
                {"_id": {"$in": id_candidates}},
                {"$set": {"learner_state": learner_state}},
            )
        else:
            await users_collection.update_one(
                {"_id": {"$in": id_candidates}},
                {
                    "$set": {
                        "learner_state.inferred_level": new_level,
                        "learner_state.last_adaptation_reason": reason,
                        "learner_state.last_level_adapted_at": now_iso,
                    }
                },
            )

        return {
            "level_updated": True,
            "previous_level": current_level,
            "new_level": new_level,
            "reason": reason,
            "adapted_at": now_iso,
        }

    async def dispatch_assessment_generation(
        self,
        current_user: dict,
        mode: str,
        chapter_index: int | None,
        question_count: int = 7,
        include_part_b: bool = True,
    ) -> dict[str, Any]:
        """
        Planner -> Learner Model -> RAG -> Assessment Agent -> Planner return.
        Supports 'guided', 'open', and 'final_exam' (15 comprehensive MCQs + 1 coding scenario).
        """
        user_id_str = str(current_user.get("_id", ""))
        learner_state = current_user.get("learner_state", {})
        is_final_exam = mode == "final_exam"
        target_ch = (
            None
            if is_final_exam
            else (chapter_index if chapter_index and chapter_index in CHAPTER_TOPIC_MAP else None)
        )

        plan = planner_agent.plan_orchestration(
            action="generate_assessment",
            chapter_index=target_ch,
            learner_state=learner_state,
        )

        rag_res = await asyncio.to_thread(
            rag_engine.retrieve,
            query=plan["rag_search_query"],
            chapter_index=target_ch,
            top_k=6 if is_final_exam else 5,
            allowed_chapter_indices=None,
        )
        rag_chunks = rag_res.get("chunks", [])

        prev_cursor = (
            assessment_attempts_collection.find(
                {"user_id": user_id_str, "chapter_index": target_ch or 0}
            )
            .sort("created_at", -1)
            .limit(5)
        )
        prev_docs = await prev_cursor.to_list(length=5)
        previous_questions: list[str] = []
        previous_part_b_types: list[str] = []
        for doc in prev_docs:
            previous_questions.extend(doc.get("asked_questions", []))
            if doc.get("part_b_type"):
                previous_part_b_types.append(doc["part_b_type"])

        raw_assessment = await assessment_agent.generate_structured_assessment(
            chapter_index=target_ch,
            rag_chunks=rag_chunks,
            learner_state=learner_state,
            question_count=15 if is_final_exam else question_count,
            include_part_b=True if is_final_exam else include_part_b,
            previous_questions=previous_questions,
            previous_part_b_types=previous_part_b_types,
            is_final_exam=is_final_exam,
        )

        session_id = f"asmt_{uuid.uuid4().hex[:16]}"
        now_iso = datetime.now(timezone.utc).isoformat()

        await assessment_sessions_collection.insert_one({
            "session_id": session_id,
            "user_id": user_id_str,
            "mode": mode,
            "chapter_index": raw_assessment["chapter_index"],
            "chapter_title": raw_assessment["chapter_title"],
            "track": raw_assessment["track"],
            "adapted_level": raw_assessment["adapted_level"],
            "mcqs": raw_assessment["mcqs"],
            "part_b": raw_assessment["part_b"],
            "submitted": False,
            "created_at": now_iso,
        })

        public_mcqs = [
            {
                "id": m["id"],
                "question": m["question"],
                "code_snippet": m.get("code_snippet", ""),
                "options": m["options"],
            }
            for m in raw_assessment["mcqs"]
        ]

        pb = raw_assessment.get("part_b")
        public_part_b = None
        if pb:
            public_part_b = {
                "type": pb["type"],
                "adapted_level": pb["adapted_level"],
                "title": pb["title"],
                "prompt": pb["prompt"],
                "code_snippet": pb.get("code_snippet", ""),
                "starter_code": pb.get("starter_code", ""),
                "input_format": pb.get("input_format", ""),
                "output_format": pb.get("output_format", ""),
                "sample_stdin": pb.get("sample_stdin", ""),
                "expected_stdout": pb.get("expected_stdout", ""),
            }

        return {
            "session_id": session_id,
            "mode": mode,
            "chapter_index": raw_assessment["chapter_index"],
            "chapter_title": raw_assessment["chapter_title"],
            "track": raw_assessment["track"],
            "adapted_level": raw_assessment["adapted_level"],
            "pipeline_steps": plan["pipeline_steps"],
            "mcqs": public_mcqs,
            "part_b": public_part_b,
        }

    async def dispatch_assessment_grading(
        self,
        current_user: dict,
        session_id: str,
        mcq_answers: dict[str, int],
        part_b_response: str,
    ) -> dict[str, Any]:
        """
        Zero-Latency Deterministic Assessment Grading:
          - Grades Part A MCQs directly against stored answer key.
          - Runs Part B C++20 code in Execution Sandbox (sample + hidden test cases)
            and translates any compiler error via fast Python parser (<1ms, no LLM delay).
          - Updates Guided Course progression, Open Assessment tier adaptation,
            or Final Certification status.
        """
        user_id_str = str(current_user.get("_id", ""))

        session_doc = await assessment_sessions_collection.find_one(
            {"session_id": session_id, "user_id": user_id_str}
        )
        if not session_doc:
            raise ValueError("Assessment session not found or expired.")

        chapter_index = int(session_doc.get("chapter_index", 0))
        chapter_title = session_doc.get("chapter_title", "")
        mode = session_doc.get("mode", "open")
        mcqs = session_doc.get("mcqs", [])
        part_b = session_doc.get("part_b")
        has_part_b = bool(part_b)
        pb_type = part_b.get("type", "scenario") if part_b else ""

        correct_mcq_count = 0
        mcq_results = []
        for m in mcqs:
            qid = m["id"]
            selected_idx = mcq_answers.get(qid, -1)
            correct_idx = int(m.get("correct_index", 0))
            is_correct = selected_idx == correct_idx
            if is_correct:
                correct_mcq_count += 1
            mcq_results.append({
                "id": qid,
                "question": m["question"],
                "code_snippet": m.get("code_snippet", ""),
                "options": m["options"],
                "selected_index": selected_idx,
                "correct_index": correct_idx,
                "is_correct": is_correct,
                "explanation": m.get("explanation", ""),
            })

        mcq_ratio = (correct_mcq_count / len(mcqs)) if mcqs else 0.0

        part_b_passed = False
        part_b_result_payload = None

        if has_part_b and part_b:
            part_b_feedback = part_b.get("explanation", "")
            execution_summary = None

            if pb_type in ("scenario", "error_finding"):
                sample_in = (part_b.get("sample_stdin") or "").strip()
                hidden_in = (part_b.get("hidden_stdin") or "").strip()
                expected_sample_out = (part_b.get("expected_stdout") or "").strip()
                expected_hidden_out = (part_b.get("hidden_expected_stdout") or "").strip()

                if hidden_in:
                    sample_run, hidden_run = await asyncio.gather(
                        code_sandbox_service.execute_cpp20(
                            code=part_b_response,
                            stdin_data=f"{sample_in}\n" if sample_in else "",
                            user_key=user_id_str,
                        ),
                        code_sandbox_service.execute_cpp20(
                            code=part_b_response,
                            stdin_data=f"{hidden_in}\n",
                            user_key=user_id_str,
                        ),
                    )
                else:
                    sample_run = await code_sandbox_service.execute_cpp20(
                        code=part_b_response,
                        stdin_data=f"{sample_in}\n" if sample_in else "",
                        user_key=user_id_str,
                    )
                    hidden_run = None

                compiled = bool(sample_run.get("compiled", False))
                sample_stdout = (sample_run.get("stdout") or "").strip()
                raw_stderr = (sample_run.get("stderr") or "").strip()

                sample_passed = compiled and (sample_stdout == expected_sample_out)
                hidden_passed = True
                if hidden_run is not None:
                    hidden_out = (hidden_run.get("stdout") or "").strip()
                    hidden_passed = bool(hidden_run.get("compiled")) and (
                        hidden_out == expected_hidden_out
                    )

                part_b_passed = sample_passed and hidden_passed
                diagnostic_errors = (
                    parse_cpp_compiler_errors(raw_stderr) if not compiled else []
                )

                if not compiled:
                    part_b_feedback = (
                        "Your code had C++20 compilation errors (detailed line-by-line above). "
                        + (part_b.get("explanation") or "")
                    )
                elif not sample_passed:
                    part_b_feedback = (
                        f"Your program compiled, but printed '{sample_stdout or '(nothing)'}' instead of '{expected_sample_out}'. "
                        + (part_b.get("explanation") or "")
                    )
                elif not hidden_passed:
                    part_b_feedback = (
                        "Your program passed the sample input, but failed a hidden edge-case input. "
                        + (part_b.get("explanation") or "")
                    )

                execution_summary = {
                    "compiled": compiled,
                    "exit_code": sample_run.get("exit_code", -1),
                    "stdout": sample_stdout,
                    "stderr": raw_stderr,
                    "diagnostic_errors": diagnostic_errors,
                    "expected_stdout": expected_sample_out,
                    "hidden_tested": hidden_run is not None,
                    "hidden_passed": hidden_passed,
                    "verdict": "passed" if part_b_passed else "failed",
                }
            else:
                norm_user = re.sub(r"\s+", " ", (part_b_response or "").strip()).lower()
                norm_expected = re.sub(
                    r"\s+", " ", (part_b.get("expected_answer") or "").strip()
                ).lower()
                part_b_passed = bool(norm_user) and norm_user == norm_expected

            part_b_result_payload = {
                "type": pb_type,
                "title": part_b.get("title", ""),
                "prompt": part_b.get("prompt", ""),
                "code_snippet": part_b.get("code_snippet", ""),
                "passed": part_b_passed,
                "user_response": part_b_response,
                "expected_answer": (
                    part_b.get("expected_stdout")
                    if pb_type in ("scenario", "error_finding")
                    else part_b.get("expected_answer")
                ),
                "reference_solution_cpp": part_b.get("reference_solution_cpp", ""),
                "feedback": part_b_feedback,
                "explanation": part_b.get("explanation", ""),
                "execution": execution_summary,
            }

            total_score_percent = round(
                (mcq_ratio * 70.0) + (30.0 if part_b_passed else 0.0), 1
            )
        else:
            total_score_percent = round(mcq_ratio * 100.0, 1)

        pass_cutoff = 80.0 if mode == "final_exam" else 75.0
        passed = total_score_percent >= pass_cutoff

        prior_attempts_count = await assessment_attempts_collection.count_documents({
            "user_id": user_id_str,
            "mode": mode,
            "chapter_index": chapter_index,
        })
        attempt_number = prior_attempts_count + 1

        now_iso = datetime.now(timezone.utc).isoformat()
        await assessment_attempts_collection.insert_one({
            "user_id": user_id_str,
            "session_id": session_id,
            "mode": mode,
            "chapter_index": chapter_index,
            "attempt_number": attempt_number,
            "score_percent": total_score_percent,
            "mcq_correct": correct_mcq_count,
            "mcq_total": len(mcqs),
            "part_b_type": pb_type,
            "part_b_passed": part_b_passed if has_part_b else None,
            "passed": passed,
            "asked_questions": [m["question"] for m in mcqs],
            "created_at": now_iso,
        })

        await assessment_sessions_collection.update_one(
            {"session_id": session_id},
            {"$set": {"submitted": True, "score_percent": total_score_percent}},
        )

        progression_result = None
        certification_result = None
        open_level_update = None

        if mode == "final_exam":
            certification_result = (
                await assessment_agent.evaluate_final_exam_certification(
                    current_user=current_user,
                    score_percent=total_score_percent,
                )
            )
        elif mode == "guided" and chapter_index in CHAPTER_TOPIC_MAP:
            progression_result = (
                await assessment_agent.evaluate_guided_assessment_progression(
                    current_user=current_user,
                    chapter_index=chapter_index,
                    score_percent=total_score_percent,
                    attempt_number=attempt_number,
                )
            )
        elif mode == "open":
            open_level_update = await self._evaluate_open_assessment_level(
                current_user=current_user,
                chapter_index=chapter_index,
                chapter_title=chapter_title,
                score_percent=total_score_percent,
            )
            if open_level_update.get("level_updated"):
                progression_result = open_level_update

        return {
            "session_id": session_id,
            "mode": mode,
            "chapter_index": chapter_index,
            "chapter_title": chapter_title,
            "attempt_number": attempt_number,
            "score_percent": total_score_percent,
            "pass_cutoff": pass_cutoff,
            "passed": passed,
            "mcq_correct": correct_mcq_count,
            "mcq_total": len(mcqs),
            "mcq_results": mcq_results,
            "part_b_result": part_b_result_payload,
            "progression": progression_result,
            "level_update": open_level_update,
            "certification": certification_result,
        }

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
        workspace_mode: str = "sandbox",
        sandbox_session_id: str | None = None,
        sandbox_goal: str = "",
    ) -> dict[str, Any]:
        user_id_str = str(current_user.get("_id", ""))
        learner_state = current_user.get("learner_state", {})
        unlocked_chapters = await self.get_unlocked_chapters(current_user)

        normalized_mode = (workspace_mode or "sandbox").strip().lower()
        is_challenge_run = normalized_mode == "challenge" or bool(task_context)
        normalized_sandbox_goal = (
            "" if is_challenge_run else (sandbox_goal or "").strip()
        )

        # Free Sandbox runs must NEVER attach to any chapter
        effective_chapter_index = (
            chapter_index
            if is_challenge_run and chapter_index and chapter_index in CHAPTER_TOPIC_MAP
            else None
        )

        fingerprint = self._compute_problem_fingerprint(
            task_context if is_challenge_run else None,
            code,
            sandbox_session_id=None if is_challenge_run else sandbox_session_id,
            sandbox_goal=normalized_sandbox_goal,
        )
        has_code_payload = (
            action in ("run_and_analyze", "critique_code") or bool((code or "").strip())
        )
        attempt_number = (
            await self._resolve_attempt_number(
                user_id_str,
                fingerprint,
                is_challenge_run=is_challenge_run,
            )
            if has_code_payload
            else 1
        )

        plan_task_prompt = (
            (task_context or {}).get("problem_statement", "")
            if is_challenge_run
            else normalized_sandbox_goal
        )

        plan = planner_agent.plan_orchestration(
            action=action,
            code=code,
            query=query,
            task_prompt=plan_task_prompt,
            chapter_index=effective_chapter_index,
            attempt_number=attempt_number,
            learner_state=learner_state,
        )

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

        rag_res = await asyncio.to_thread(
            rag_engine.retrieve,
            query=plan["rag_search_query"],
            chapter_index=None,
            top_k=4,
            allowed_chapter_indices=None,
        )
        rag_chunks = rag_res.get("chunks", [])

        if plan["route"] in ("assessment_practice_task", "generator_practice_task"):
            if not unlocked_chapters:
                raise ValueError(
                    "No chapters unlocked yet. Unlock a chapter from Curriculum or Study first."
                )
            target_ch = (
                chapter_index
                if chapter_index and chapter_index in unlocked_chapters
                else unlocked_chapters[-1]
            )
            recent_cursor = (
                workspace_submissions_collection.find(
                    {
                        "user_id": user_id_str,
                        "mode": "challenge",
                        "chapter_index": target_ch,
                    }
                )
                .sort("created_at", -1)
                .limit(20)
            )
            recent_subs = await recent_cursor.to_list(length=20)
            diagnostic_profile = assessment_agent.summarize_diagnostic_profile(recent_subs)

            practice_task = await assessment_agent.generate_personalized_challenge(
                chapter_index=target_ch,
                rag_chunks=rag_chunks,
                learner_state=learner_state,
                diagnostic_profile=diagnostic_profile,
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

        active_task_ctx = task_context if is_challenge_run else None
        used_custom_stdin = False
        effective_stdin = stdin_data
        if active_task_ctx and not (stdin_data or "").strip():
            sample_in = (active_task_ctx.get("sample_stdin") or "").strip()
            effective_stdin = f"{sample_in}\n" if sample_in else ""
        elif active_task_ctx and (stdin_data or "").strip():
            sample_in = (active_task_ctx.get("sample_stdin") or "").strip()
            used_custom_stdin = (stdin_data or "").strip() != sample_in

        hidden_in = (active_task_ctx or {}).get("hidden_stdin", "").strip()
        should_run_hidden = bool(
            active_task_ctx and not used_custom_stdin and hidden_in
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

        sandbox_goal_ctx = (
            {
                "title": "Free Sandbox Custom Goal",
                "problem_statement": normalized_sandbox_goal,
                "input_format": "Free sandbox runtime input",
                "output_format": f"Must satisfy student's stated goal: {normalized_sandbox_goal}",
                "sample_stdin": (effective_stdin or "").strip(),
                "expected_stdout": "",
                "edge_case_note": (
                    "Free Sandbox mode: verify whether the student's code and runtime output "
                    "logically satisfy their stated goal above. Do not enforce a rigid string "
                    "format unless specified in the goal; give progressive hints on Attempts 1-2 "
                    "and provide a complete working C++20 reference solution on Attempt 3."
                ),
            }
            if (not is_challenge_run and normalized_sandbox_goal)
            else None
        )

        critique = await critic_agent.evaluate_execution(
            student_code=code,
            stdin_data=effective_stdin,
            sandbox_result=sandbox_result,
            planner_plan=plan,
            rag_chunks=rag_chunks,
            task_context=active_task_ctx or sandbox_goal_ctx,
            used_custom_stdin=True if sandbox_goal_ctx else used_custom_stdin,
            hidden_sandbox_result=hidden_sandbox_result,
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        mastery_update = None

        if is_challenge_run and effective_chapter_index is not None:
            submission_doc = {
                "user_id": user_id_str,
                "mode": "challenge",
                "fingerprint": fingerprint,
                "chapter_index": effective_chapter_index,
                "attempt_number": attempt_number,
                "compiled": sandbox_result["compiled"],
                "exit_code": sandbox_result["exit_code"],
                "status_verdict": critique["status_verdict"],
                "error_tags": critique["error_tags"],
                "provider": sandbox_result["provider"],
                "created_at": now_iso,
            }
            await workspace_submissions_collection.insert_one(submission_doc)

            mastery_update = await assessment_agent.update_mastery_from_execution(
                current_user=current_user,
                chapter_index=effective_chapter_index,
                status_verdict=critique["status_verdict"],
                error_tags=critique["error_tags"],
            )
        else:
            # Track Free Sandbox attempts strictly for the 1->2->3 hint & reference solution
            # counter with chapter_index=None so Dashboard never displays sandbox errors.
            sandbox_doc = {
                "user_id": user_id_str,
                "mode": "sandbox",
                "is_sandbox": True,
                "fingerprint": fingerprint,
                "chapter_index": None,
                "attempt_number": attempt_number,
                "compiled": sandbox_result["compiled"],
                "exit_code": sandbox_result["exit_code"],
                "status_verdict": critique["status_verdict"],
                "error_tags": [],
                "provider": sandbox_result["provider"],
                "created_at": now_iso,
            }
            await workspace_submissions_collection.insert_one(sandbox_doc)

        return {
            "route": plan["route"],
            "pipeline_steps": plan["pipeline_steps"],
            "planner_plan": plan,
            "execution": sandbox_result,
            "critique": critique,
            "mastery_update": mastery_update,
        }

    async def get_user_workspace_summary(self, current_user: dict) -> dict[str, Any]:
        user_id_str = str(current_user.get("_id", ""))
        learner_state = current_user.get("learner_state", {})
        current_level = infer_learner_level(learner_state)
        unlocked_chapters = await self.get_unlocked_chapters(current_user)

        cursor = (
            workspace_submissions_collection.find(
                {"user_id": user_id_str, "mode": "challenge"}
            )
            .sort("created_at", -1)
            .limit(20)
        )
        submissions = await cursor.to_list(length=20)
        diagnostic_profile = assessment_agent.summarize_diagnostic_profile(submissions)

        return {
            "current_level": current_level,
            "last_adaptation_reason": learner_state.get("last_adaptation_reason"),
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