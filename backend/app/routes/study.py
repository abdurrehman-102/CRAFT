import asyncio
from datetime import datetime, timezone
import re
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field
from app.database import db, progress_collection
from app.services.rag_engine import CHAPTER_TOPIC_MAP, rag_engine
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/study", tags=["Guided Study"])
study_cache_collection = db["study_lessons_cache"]
study_sessions_collection = db["study_timer_sessions"]


class CompleteLessonRequest(BaseModel):
    lesson_id: str = Field(..., min_length=2, max_length=120)
    time_spent_seconds: int = Field(default=0, ge=0, le=14400)


def _user_id_str(current_user: dict) -> str:
    return str(current_user.get("_id"))


async def _get_or_start_lesson_timer(
    user_id_str: str, chapter_index: int, lesson_id: str
) -> int:
    """Starts or reads a live backend study timer session so time continues on Ask CRAFT."""
    now = datetime.now(timezone.utc)
    existing = await study_sessions_collection.find_one(
        {
            "user_id": user_id_str,
            "chapter_index": chapter_index,
            "lesson_id": lesson_id,
        }
    )
    if existing and existing.get("started_at"):
        started_at = existing["started_at"]
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        return max(0, int((now - started_at).total_seconds()))

    await study_sessions_collection.update_one(
        {"user_id": user_id_str},
        {
            "$set": {
                "user_id": user_id_str,
                "chapter_index": chapter_index,
                "lesson_id": lesson_id,
                "started_at": now,
            }
        },
        upsert=True,
    )
    return 0


async def _get_progress_doc(current_user: dict) -> tuple[dict | None, dict]:
    """Resolves and deduplicates the student's progress document across ObjectId and str user_id."""
    raw_id = current_user.get("_id")
    oid = ObjectId(raw_id) if isinstance(raw_id, str) and ObjectId.is_valid(raw_id) else raw_id

    doc_oid = await progress_collection.find_one({"user_id": oid})
    doc_str = await progress_collection.find_one({"user_id": str(raw_id)}) if oid != str(raw_id) else None

    if doc_oid and doc_str and doc_oid["_id"] != doc_str["_id"]:
        oid_sum = sum(c.get("study_progress", 0) for c in doc_oid.get("chapters", []))
        str_sum = sum(c.get("study_progress", 0) for c in doc_str.get("chapters", []))
        if str_sum > oid_sum:
            await progress_collection.update_one(
                {"_id": doc_oid["_id"]},
                {"$set": {"chapters": doc_str["chapters"], "updated_at": datetime.now(timezone.utc)}},
            )
            doc_oid["chapters"] = doc_str["chapters"]
        await progress_collection.delete_one({"_id": doc_str["_id"]})
        return doc_oid, {"_id": doc_oid["_id"]}

    if doc_oid:
        return doc_oid, {"_id": doc_oid["_id"]}
    if doc_str:
        return doc_str, {"_id": doc_str["_id"]}
    return None, {"user_id": oid}


def _find_chapter_record(progress_doc: dict | None, chapter_index: int) -> dict | None:
    if not progress_doc:
        return None
    for ch in progress_doc.get("chapters", []):
        if ch.get("chapter_index") == chapter_index:
            return ch
    return None


async def _get_cached_or_build_lessons(chapter_index: int, learner_state: dict) -> list[dict]:
    pace = str(learner_state.get("learning_pace", "moderate")).lower()
    style = str(learner_state.get("explanation_style", "step_by_step")).lower()
    cache_key = f"v5_ch_{chapter_index}_{style}_{pace}"

    cached = await study_cache_collection.find_one({"cache_key": cache_key})
    if cached and cached.get("lessons"):
        return cached["lessons"]

    lessons = await asyncio.to_thread(
        rag_engine.get_chapter_study_lessons, chapter_index, learner_state
    )
    await study_cache_collection.update_one(
        {"cache_key": cache_key},
        {
            "$set": {
                "cache_key": cache_key,
                "chapter_index": chapter_index,
                "explanation_style": style,
                "learning_pace": pace,
                "lessons": lessons,
                "updated_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
    return lessons


async def _build_chapter_study_payload(
    current_user: dict,
    chapter_index: int,
    chapter_rec: dict,
    doc_filter: dict,
    learner_state: dict,
    unlocked_chapters: list[dict],
) -> dict:
    lessons = await _get_cached_or_build_lessons(chapter_index, learner_state)
    valid_ids = {lesson["lesson_id"] for lesson in lessons}
    raw_completed = chapter_rec.get("completed_lessons", [])
    completed_ids = [lid for lid in raw_completed if lid in valid_ids]

    total_lessons = len(lessons)
    if total_lessons > 0:
        computed_progress = (
            100
            if len(completed_ids) >= total_lessons
            else round((len(completed_ids) / total_lessons) * 100)
        )
    else:
        computed_progress = chapter_rec.get("study_progress", 0)

    if computed_progress != chapter_rec.get("study_progress", 0) or len(completed_ids) != len(raw_completed):
        await progress_collection.update_one(
            {**doc_filter, "chapters.chapter_index": chapter_index},
            {
                "$set": {
                    "chapters.$.completed_lessons": completed_ids,
                    "chapters.$.study_progress": computed_progress,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

    # Active incomplete lesson gets live backend timer elapsed seconds
    first_incomplete = next(
        (l for l in lessons if l["lesson_id"] not in completed_ids), None
    )
    active_elapsed = 0
    if first_incomplete:
        active_elapsed = await _get_or_start_lesson_timer(
            _user_id_str(current_user), chapter_index, first_incomplete["lesson_id"]
        )

    enriched_lessons = []
    for lesson in lessons:
        is_done = lesson["lesson_id"] in completed_ids
        is_current_target = (
            first_incomplete is not None
            and lesson["lesson_id"] == first_incomplete["lesson_id"]
        )
        enriched_lessons.append(
            {
                **lesson,
                "is_completed": is_done,
                "server_elapsed_seconds": active_elapsed if is_current_target else 0,
            }
        )

    chapter_meta = CHAPTER_TOPIC_MAP[chapter_index]
    return {
        "has_unlocked_chapter": True,
        "unlocked_chapters": unlocked_chapters,
        "chapter_index": chapter_index,
        "chapter_title": chapter_meta["title"],
        "track": chapter_meta["track"],
        "status": chapter_rec.get("status", "active"),
        "study_progress": computed_progress,
        "study_gate_passed": computed_progress == 100,
        "assessment_passed": bool(chapter_rec.get("assessment_passed", False)),
        "total_lessons": total_lessons,
        "completed_count": len(completed_ids),
        "completed_lessons": completed_ids,
        "learner_state": learner_state,
        "lessons": enriched_lessons,
    }


@router.get("/overview")
async def get_study_overview(
    chapter_index: int | None = Query(default=None, ge=1, le=17),
    current_user: dict = Depends(get_current_user),
):
    """Single-call endpoint returning unlocked chapters + active chapter lessons + live timer state."""
    progress_doc, doc_filter = await _get_progress_doc(current_user)
    chapters = progress_doc.get("chapters", []) if progress_doc else []

    unlocked = [
        {
            "chapter_index": c["chapter_index"],
            "chapter_key": c.get("chapter_key", CHAPTER_TOPIC_MAP[c["chapter_index"]]["title"]),
            "status": c.get("status", "active"),
            "study_progress": c.get("study_progress", 0),
        }
        for c in chapters
        if c.get("status") in ("active", "completed")
    ]

    if not unlocked:
        return {
            "has_unlocked_chapter": False,
            "unlocked_chapters": [],
            "message": "No chapters unlocked yet. Unlock Chapter 1 from the Curriculum Roadmap to begin.",
        }

    target_idx = chapter_index
    if target_idx is None:
        active_ch = next((c for c in unlocked if c["status"] == "active"), None)
        target_idx = active_ch["chapter_index"] if active_ch else unlocked[-1]["chapter_index"]

    chapter_rec = _find_chapter_record(progress_doc, target_idx)
    if not chapter_rec or chapter_rec.get("status") == "locked":
        chapter_title = CHAPTER_TOPIC_MAP[target_idx]["title"]
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Chapter {target_idx} ({chapter_title}) is locked.",
        )

    learner_state = current_user.get(
        "learner_state",
        {
            "learning_pace": "moderate",
            "explanation_style": "step_by_step",
            "hint_scaffolding": "guided",
            "question_cognitive_depth": "conceptual",
        },
    )

    return await _build_chapter_study_payload(
        current_user, target_idx, chapter_rec, doc_filter, learner_state, unlocked
    )


@router.post("/cancel-session")
async def cancel_active_study_session(
    current_user: dict = Depends(get_current_user),
):
    """Resets active backend study timer when student navigates away to unrelated pages."""
    await study_sessions_collection.delete_many({"user_id": _user_id_str(current_user)})
    return {"status": "reset"}


@router.get("/{chapter_index}")
async def get_guided_study_chapter(
    chapter_index: int = Path(..., ge=1, le=17),
    current_user: dict = Depends(get_current_user),
):
    progress_doc, doc_filter = await _get_progress_doc(current_user)
    chapters = progress_doc.get("chapters", []) if progress_doc else []
    unlocked = [
        {
            "chapter_index": c["chapter_index"],
            "chapter_key": c.get("chapter_key", CHAPTER_TOPIC_MAP[c["chapter_index"]]["title"]),
            "status": c.get("status", "active"),
            "study_progress": c.get("study_progress", 0),
        }
        for c in chapters
        if c.get("status") in ("active", "completed")
    ]

    chapter_rec = _find_chapter_record(progress_doc, chapter_index)
    if not chapter_rec or chapter_rec.get("status") == "locked":
        chapter_title = CHAPTER_TOPIC_MAP[chapter_index]["title"]
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Chapter {chapter_index} ({chapter_title}) is locked. "
                "Complete the preceding chapter and pass its assessment first."
            ),
        )

    learner_state = current_user.get(
        "learner_state",
        {
            "learning_pace": "moderate",
            "explanation_style": "step_by_step",
            "hint_scaffolding": "guided",
            "question_cognitive_depth": "conceptual",
        },
    )

    return await _build_chapter_study_payload(
        current_user, chapter_index, chapter_rec, doc_filter, learner_state, unlocked
    )


@router.post("/{chapter_index}/complete-lesson")
async def mark_lesson_completed(
    payload: CompleteLessonRequest,
    chapter_index: int = Path(..., ge=1, le=17),
    current_user: dict = Depends(get_current_user),
):
    lesson_id = payload.lesson_id.strip()
    if not re.match(r"^[a-z0-9_]+$", lesson_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid lesson identifier format.",
        )

    progress_doc, doc_filter = await _get_progress_doc(current_user)
    chapter_rec = _find_chapter_record(progress_doc, chapter_index)

    if not chapter_rec or chapter_rec.get("status") == "locked":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Chapter {chapter_index} is locked.",
        )

    learner_state = current_user.get("learner_state", {})
    lessons = await _get_cached_or_build_lessons(chapter_index, learner_state)
    target_lesson = next((l for l in lessons if l["lesson_id"] == lesson_id), None)

    if not target_lesson:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lesson not found in this chapter.",
        )

    uid_str = _user_id_str(current_user)
    server_elapsed = await _get_or_start_lesson_timer(uid_str, chapter_index, lesson_id)
    effective_elapsed = max(payload.time_spent_seconds, server_elapsed)

    min_required = int(target_lesson.get("min_read_seconds", 60))
    if effective_elapsed + 3 < min_required:
        mins = min_required // 60
        secs = min_required % 60
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Please spend at least {mins}m {secs:02d}s studying this lesson before marking as read.",
        )

    valid_ids = [lesson["lesson_id"] for lesson in lessons]
    existing_completed = [
        lid for lid in chapter_rec.get("completed_lessons", []) if lid in valid_ids
    ]
    if lesson_id not in existing_completed:
        existing_completed.append(lesson_id)

    total_lessons = len(valid_ids)
    new_progress = (
        100
        if len(existing_completed) >= total_lessons
        else round((len(existing_completed) / total_lessons) * 100)
    )

    await progress_collection.update_one(
        {**doc_filter, "chapters.chapter_index": chapter_index},
        {
            "$set": {
                "chapters.$.completed_lessons": existing_completed,
                "chapters.$.study_progress": new_progress,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )

    # Clear completed lesson's timer session and immediately start timer for next incomplete lesson
    await study_sessions_collection.delete_many({"user_id": uid_str})
    next_lesson = next(
        (l for l in lessons if l["lesson_id"] not in existing_completed), None
    )
    if next_lesson:
        await _get_or_start_lesson_timer(uid_str, chapter_index, next_lesson["lesson_id"])

    return {
        "message": "Lesson marked as read.",
        "chapter_index": chapter_index,
        "lesson_id": lesson_id,
        "completed_lessons": existing_completed,
        "completed_count": len(existing_completed),
        "total_lessons": total_lessons,
        "study_progress": new_progress,
        "study_gate_passed": new_progress == 100,
    }