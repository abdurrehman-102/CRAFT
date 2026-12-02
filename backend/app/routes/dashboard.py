from datetime import datetime, timezone
from bson import ObjectId
from fastapi import APIRouter, Depends
from app.database import progress_collection
from app.services.rag_engine import CHAPTER_GUIDED_LESSONS, CHAPTER_TOPIC_MAP
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Student Dashboard"])

PACE_LABELS = {
    "slow": "Guided Slow",
    "guided_slow": "Guided Slow",
    "moderate": "Moderate",
    "fast": "Accelerated",
    "accelerated": "Accelerated",
}

STYLE_LABELS = {
    "analogy": "Analogy and Dry-Run",
    "analogy_and_dry_run": "Analogy and Dry-Run",
    "code_first": "Code-First",
    "step_by_step": "Step-by-Step",
}

HINT_LABELS = {
    "high": "High Scaffolding",
    "high_scaffolding": "High Scaffolding",
    "guided": "Guided",
    "minimal": "Minimal Hints",
    "low": "Minimal Hints",
}

DEPTH_LABELS = {
    "foundational": "Level 1 - Foundational",
    "level_1": "Level 1 - Foundational",
    "conceptual": "Conceptual",
    "applied": "Level 2 - Applied",
    "level_2": "Level 2 - Applied",
    "analytical": "Level 3 - Analytical",
    "level_3": "Level 3 - Analytical",
}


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


def _build_focus_recommendation(
    chapter_index: int,
    chapter_title: str,
    study_gate_passed: bool,
    learner_state: dict,
) -> str:
    if study_gate_passed:
        if chapter_index < 17:
            return (
                f"You have completed 100% of guided lessons for {chapter_title}. "
                f"Take the Chapter {chapter_index} Assessment to verify mastery and unlock Chapter {chapter_index + 1}."
            )
        return (
            f"You have completed 100% of guided lessons for {chapter_title}. "
            "Take the final Chapter 17 Assessment to complete the entire C++ curriculum."
        )

    style = str(learner_state.get("explanation_style", "step_by_step")).lower()
    if "analogy" in style:
        return (
            f"Break {chapter_title} into small step-by-step code examples "
            "and trace variables line by line."
        )
    if "code" in style:
        return (
            f"Run the C++ examples for {chapter_title} in the Workspace first, "
            "modify inputs, and review the core rules."
        )
    return (
        f"Read {chapter_title} sequentially, test each concept in the C++ Workspace, "
        "and reach 100% study completion to unlock the assessment."
    )


def _format_learner_state(raw_state: dict | None) -> dict:
    state = raw_state or {}
    pace_raw = str(state.get("learning_pace", "moderate")).lower()
    style_raw = str(state.get("explanation_style", "step_by_step")).lower()
    hint_raw = str(state.get("hint_scaffolding", "guided")).lower()
    depth_raw = str(state.get("question_cognitive_depth", "conceptual")).lower()

    return {
        "learning_pace": PACE_LABELS.get(pace_raw, pace_raw.replace("_", " ").title()),
        "explanation_style": STYLE_LABELS.get(
            style_raw, style_raw.replace("_", " ").title()
        ),
        "hint_scaffolding": HINT_LABELS.get(hint_raw, hint_raw.replace("_", " ").title()),
        "question_cognitive_depth": DEPTH_LABELS.get(
            depth_raw, depth_raw.replace("_", " ").title()
        ),
    }


def _build_dashboard_payload(current_user: dict, progress_doc: dict | None) -> dict:
    stored_map: dict[int, dict] = {}
    if progress_doc:
        for ch in progress_doc.get("chapters", []):
            idx = ch.get("chapter_index")
            if isinstance(idx, int):
                stored_map[idx] = ch

    learner_state = current_user.get("learner_state", {})
    chapters_list: list[dict] = []
    completed_chapters: list[dict] = []
    pf_completed = 0
    oop_completed = 0

    for idx in range(1, 18):
        meta = CHAPTER_TOPIC_MAP[idx]
        track = meta["track"]
        title = meta["title"]
        rec = stored_map.get(idx)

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

            best_score = rec.get("best_score")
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
        active_chapter["focus_recommendation"] = _build_focus_recommendation(
            active_chapter["chapter_index"],
            active_chapter["title"],
            active_chapter["study_gate_passed"],
            learner_state,
        )

    completed_count = pf_completed + oop_completed
    completion_percentage = round((completed_count / 17) * 100)

    return {
        "has_unlocked_any": has_unlocked_any,
        "active_chapter": active_chapter,
        "completed_chapters": completed_chapters,
        "completed_count": completed_count,
        "total_chapters": 17,
        "completion_percentage": completion_percentage,
        "pf_completed": pf_completed,
        "pf_total": 9,
        "oop_completed": oop_completed,
        "oop_total": 8,
        "learner_state": _format_learner_state(learner_state),
    }


@router.get("/overview")
async def get_dashboard_overview(current_user: dict = Depends(get_current_user)):
    progress_doc = await _get_and_sync_progress_doc(current_user)
    return _build_dashboard_payload(current_user, progress_doc)


@router.get("/summary")
async def get_dashboard_summary(current_user: dict = Depends(get_current_user)):
    progress_doc = await _get_and_sync_progress_doc(current_user)
    return _build_dashboard_payload(current_user, progress_doc)


@router.get("")
async def get_dashboard_root(current_user: dict = Depends(get_current_user)):
    progress_doc = await _get_and_sync_progress_doc(current_user)
    return _build_dashboard_payload(current_user, progress_doc)