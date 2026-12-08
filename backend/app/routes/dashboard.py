from datetime import datetime, timezone
from bson import ObjectId
from fastapi import APIRouter, Depends
from app.agents.assessment_agent import assessment_agent
from app.agents.planner_agent import infer_learner_level
from app.database import progress_collection
from app.services.rag_engine import CHAPTER_GUIDED_LESSONS, CHAPTER_TOPIC_MAP
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Student Dashboard"])

workspace_submissions_collection = progress_collection.database["workspace_submissions"]

LEVEL_METADATA = {
    "beginner": {
        "level_label": "Beginner",
        "tier_summary": "Guided step-by-step lessons, everyday analogies, line-by-line dry runs, and direct Socratic hints.",
        "learning_pace": "Guided Step-by-Step",
        "hint_scaffolding": "High (Line-Level Hints)",
        "question_cognitive_depth": "Tier 1 — Foundational",
    },
    "intermediate": {
        "level_label": "Intermediate",
        "tier_summary": "Balanced C++ mechanics, practical multi-step examples, edge-case tables, and conceptual debugging hints.",
        "learning_pace": "Balanced Applied",
        "hint_scaffolding": "Moderate (Concept Hints)",
        "question_cognitive_depth": "Tier 2 — Applied",
    },
    "advanced": {
        "level_label": "Advanced",
        "tier_summary": "Concise C++ internals, boundary & performance edge cases, analytical challenges, and minimal nudges.",
        "learning_pace": "Accelerated Analytical",
        "hint_scaffolding": "Minimal (High-Level Nudge)",
        "question_cognitive_depth": "Tier 3 — Analytical",
    },
}

STYLE_LABELS = {
    "analogy": "Analogy and Dry-Run",
    "analogy_and_dry_run": "Analogy and Dry-Run",
    "code_first": "Code-First",
    "step_by_step": "Step-by-Step",
    "balanced": "Balanced Concept + Code",
}

CHALLENGE_MODES = {
    "challenge",
    "practice_challenge",
    "practice_challenges",
    "challenges",
    "drill",
    "remedial",
    "guided_challenge",
}


def _empty_diagnostic_bucket() -> dict:
    return {
        "total_workspace_runs": 0,
        "passed_runs": 0,
        "accuracy_percentage": None,
        "recurring_error_tags": [],
    }


def _summarize_diagnostic_bucket(submissions: list[dict]) -> dict:
    if not submissions:
        return _empty_diagnostic_bucket()
    summary = assessment_agent.summarize_diagnostic_profile(submissions)
    total_runs = summary.get("total_workspace_runs", 0)
    passed_runs = summary.get("passed_runs", 0)
    accuracy = round((passed_runs / total_runs) * 100) if total_runs > 0 else None
    return {
        "total_workspace_runs": total_runs,
        "passed_runs": passed_runs,
        "accuracy_percentage": accuracy,
        "recurring_error_tags": summary.get("recurring_error_tags", []),
    }


def _is_practice_challenge_submission(sub: dict) -> bool:
    """
    Strictly accepts ONLY explicit Practice Challenges submissions.
    Free Sandbox runs (and untagged legacy sandbox runs) are ignored completely.
    """
    if sub.get("is_sandbox") is True or sub.get("is_free_practice") is True:
        return False

    raw_mode = str(
        sub.get("mode")
        or sub.get("practice_mode")
        or sub.get("workspace_mode")
        or ""
    ).strip().lower()

    if raw_mode in CHALLENGE_MODES:
        return True

    return bool(
        sub.get("is_challenge") is True
        or sub.get("from_challenge") is True
        or sub.get("challenge_id")
        or sub.get("challenge_title")
    )


async def _get_and_sync_progress_doc(current_user: dict) -> dict | None:
    """Finds and deduplicates the student's progress document across ObjectId and str user_id."""
    raw_id = current_user.get("_id")
    oid = ObjectId(raw_id) if isinstance(raw_id, str) and ObjectId.is_valid(raw_id) else raw_id

    doc_oid = await progress_collection.find_one({"user_id": oid})
    doc_str = (
        await progress_collection.find_one({"user_id": str(raw_id)})
        if oid != str(raw_id)
        else None
    )

    if doc_oid and doc_str and doc_oid["_id"] != doc_str["_id"]:
        oid_score = sum(
            c.get("study_progress", 0) + (100 if c.get("assessment_passed") else 0)
            for c in doc_oid.get("chapters", [])
        )
        str_score = sum(
            c.get("study_progress", 0) + (100 if c.get("assessment_passed") else 0)
            for c in doc_str.get("chapters", [])
        )
        if str_score > oid_score:
            await progress_collection.update_one(
                {"_id": doc_oid["_id"]},
                {
                    "$set": {
                        "chapters": doc_str["chapters"],
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
            doc_oid["chapters"] = doc_str["chapters"]
        await progress_collection.delete_one({"_id": doc_str["_id"]})
        return doc_oid

    if doc_oid:
        return doc_oid

    if doc_str:
        await progress_collection.update_one(
            {"_id": doc_str["_id"]},
            {"$set": {"user_id": oid, "updated_at": datetime.now(timezone.utc)}},
        )
        doc_str["user_id"] = oid
        return doc_str

    return None


async def _get_chapter_challenge_diagnostics(current_user: dict) -> dict[int, dict]:
    """
    Aggregates workspace execution accuracy & recurring errors per chapter (1..17)
    strictly from Practice Challenges submissions. Free Sandbox runs are ignored.
    """
    raw_id = current_user.get("_id")
    user_id_str = str(raw_id or "")
    oid = ObjectId(raw_id) if isinstance(raw_id, str) and ObjectId.is_valid(raw_id) else raw_id

    empty_map = {idx: _empty_diagnostic_bucket() for idx in range(1, 18)}
    try:
        cursor = (
            workspace_submissions_collection.find(
                {"user_id": {"$in": [user_id_str, oid]}}
            )
            .sort("created_at", -1)
            .limit(300)
        )
        submissions = await cursor.to_list(length=300)

        chapter_subs: dict[int, list[dict]] = {idx: [] for idx in range(1, 18)}
        for sub in submissions:
            if not _is_practice_challenge_submission(sub):
                continue

            raw_ch = sub.get("chapter_index")
            try:
                ch_idx = int(raw_ch) if raw_ch is not None else 0
            except (TypeError, ValueError):
                ch_idx = 0

            if ch_idx in chapter_subs:
                chapter_subs[ch_idx].append(sub)

        return {
            idx: _summarize_diagnostic_bucket(subs)
            for idx, subs in chapter_subs.items()
        }
    except Exception:
        return empty_map


def _build_focus_recommendation(
    chapter_index: int,
    chapter_title: str,
    study_gate_passed: bool,
    inferred_level: str,
    chapter_weak_tags: list[str],
) -> str:
    weak_note = ""
    if chapter_weak_tags:
        formatted_tags = ", ".join(tag.replace("_", " ") for tag in chapter_weak_tags[:2])
        weak_note = (
            f" Pay special attention to recent Chapter {chapter_index} "
            f"practice challenge error patterns ({formatted_tags})."
        )

    if study_gate_passed:
        if chapter_index < 17:
            return (
                f"You have completed 100% of guided lessons for {chapter_title}. "
                f"Take the Chapter {chapter_index} Assessment ({inferred_level.title()} tier) "
                f"to verify mastery and unlock Chapter {chapter_index + 1}.{weak_note}"
            )
        return (
            f"You have completed 100% of guided lessons for {chapter_title}. "
            f"Take the final Chapter 17 Assessment to complete the entire C++ curriculum.{weak_note}"
        )

    if inferred_level == "beginner":
        return (
            f"Beginner Path: Watch the Chapter {chapter_index} video overview first, "
            f"follow the step-by-step analogies for {chapter_title}, and test one small program at a time in the Workspace.{weak_note}"
        )
    if inferred_level == "advanced":
        return (
            f"Advanced Path: Review the core rules and boundary edge cases for {chapter_title}, "
            f"then solve an analytical challenge in the C++ Workspace to fast-track to the assessment.{weak_note}"
        )
    return (
        f"Intermediate Path: Study {chapter_title} with practical C++ examples, "
        f"verify multi-input logic in the Workspace, and reach 100% study completion to unlock the assessment.{weak_note}"
    )


def _format_learner_state(raw_state: dict | None) -> dict:
    state = raw_state or {}
    inferred_level = infer_learner_level(state)
    tier_cfg = LEVEL_METADATA[inferred_level]
    style_raw = str(state.get("explanation_style", "step_by_step")).lower()

    adaptation_reason = state.get("last_adaptation_reason") or (
        f"Calibrated to {tier_cfg['level_label']} tier from your profile — "
        "automatically adapts based on your Assessment performance."
    )

    return {
        "inferred_level": inferred_level,
        "level_label": tier_cfg["level_label"],
        "tier_summary": tier_cfg["tier_summary"],
        "learning_pace": tier_cfg["learning_pace"],
        "explanation_style": STYLE_LABELS.get(
            style_raw, style_raw.replace("_", " ").title()
        ),
        "hint_scaffolding": tier_cfg["hint_scaffolding"],
        "question_cognitive_depth": tier_cfg["question_cognitive_depth"],
        "adaptation_reason": adaptation_reason,
        "last_adapted_at": state.get("last_level_adapted_at"),
    }


def _build_dashboard_payload(
    current_user: dict,
    progress_doc: dict | None,
    by_chapter_diag: dict[int, dict],
) -> dict:
    stored_map: dict[int, dict] = {}
    if progress_doc:
        for ch in progress_doc.get("chapters", []):
            idx = ch.get("chapter_index")
            if isinstance(idx, int):
                stored_map[idx] = ch

    learner_state = current_user.get("learner_state", {})
    formatted_state = _format_learner_state(learner_state)
    inferred_level = formatted_state["inferred_level"]

    chapters_list: list[dict] = []
    completed_chapters: list[dict] = []
    pf_completed = 0
    oop_completed = 0

    for idx in range(1, 18):
        meta = CHAPTER_TOPIC_MAP[idx]
        track = meta["track"]
        title = meta["title"]
        rec = stored_map.get(idx)

        ch_diag = dict(by_chapter_diag.get(idx) or _empty_diagnostic_bucket())

        if rec:
            raw_status = rec.get("status", "locked")
            assessment_passed = bool(rec.get("assessment_passed", False))
            completed_lessons = rec.get("completed_lessons") or []
            study_progress = int(rec.get("study_progress", 0))

            if idx in CHAPTER_GUIDED_LESSONS and len(CHAPTER_GUIDED_LESSONS[idx]) > 0:
                valid_ids = {l["lesson_id"] for l in CHAPTER_GUIDED_LESSONS[idx]}
                matched_count = len([lid for lid in completed_lessons if lid in valid_ids])
                total_guided = len(valid_ids)
                if matched_count > 0:
                    recomputed = (
                        100
                        if matched_count >= total_guided
                        else round((matched_count / total_guided) * 100)
                    )
                    study_progress = max(study_progress, recomputed)

            if assessment_passed or raw_status == "completed":
                status_val = "completed"
                study_progress = 100
            elif raw_status == "active":
                status_val = "active"
            else:
                status_val = "locked"

            best_score = rec.get("best_score") or rec.get("last_assessment_score")
        else:
            status_val = "locked"
            study_progress = 0
            assessment_passed = False
            best_score = None

        item = {
            "chapter_index": idx,
            "chapter_key": title,
            "title": title,
            "track": track,
            "track_label": (
                "Object-Oriented Programming"
                if track == "OOP"
                else "Programming Fundamentals"
            ),
            "status": status_val,
            "study_progress": study_progress,
            "study_gate_passed": study_progress >= 100,
            "assessment_passed": assessment_passed,
            "best_score": best_score,
            "diagnostic_insights": ch_diag,
        }
        chapters_list.append(item)

        if status_val == "completed":
            completed_chapters.append(item)
            if track == "PF":
                pf_completed += 1
            else:
                oop_completed += 1

    has_unlocked_any = any(
        c["status"] in ("active", "completed") for c in chapters_list
    )
    active_chapter = next(
        (c for c in chapters_list if c["status"] == "active"), None
    )

    if active_chapter:
        active_weak_tags = [
            t.get("tag", "")
            for t in (active_chapter.get("diagnostic_insights") or {}).get("recurring_error_tags", [])
            if t.get("tag")
        ]
        active_chapter["focus_recommendation"] = _build_focus_recommendation(
            active_chapter["chapter_index"],
            active_chapter["title"],
            active_chapter["study_gate_passed"],
            inferred_level,
            active_weak_tags,
        )

    pre_unlock_practice = (
        [
            c
            for c in chapters_list
            if (c.get("diagnostic_insights") or {}).get("total_workspace_runs", 0) > 0
        ]
        if not has_unlocked_any
        else []
    )

    completed_count = pf_completed + oop_completed
    completion_percentage = round((completed_count / 17) * 100)

    return {
        "has_unlocked_any": has_unlocked_any,
        "active_chapter": active_chapter,
        "completed_chapters": completed_chapters,
        "pre_unlock_practice": pre_unlock_practice,
        "completed_count": completed_count,
        "total_chapters": 17,
        "completion_percentage": completion_percentage,
        "pf_completed": pf_completed,
        "pf_total": 9,
        "oop_completed": oop_completed,
        "oop_total": 8,
        "learner_state": formatted_state,
    }


@router.get("/overview")
async def get_dashboard_overview(current_user: dict = Depends(get_current_user)):
    progress_doc = await _get_and_sync_progress_doc(current_user)
    by_chapter_diag = await _get_chapter_challenge_diagnostics(current_user)
    return _build_dashboard_payload(current_user, progress_doc, by_chapter_diag)


@router.get("/summary")
async def get_dashboard_summary(current_user: dict = Depends(get_current_user)):
    progress_doc = await _get_and_sync_progress_doc(current_user)
    by_chapter_diag = await _get_chapter_challenge_diagnostics(current_user)
    return _build_dashboard_payload(current_user, progress_doc, by_chapter_diag)


@router.get("")
async def get_dashboard_root(current_user: dict = Depends(get_current_user)):
    progress_doc = await _get_and_sync_progress_doc(current_user)
    by_chapter_diag = await _get_chapter_challenge_diagnostics(current_user)
    return _build_dashboard_payload(current_user, progress_doc, by_chapter_diag)