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
adaptive_lessons_collection = db["adaptive_lessons"]
study_cache_collection = db["study_lessons_cache"]
study_sessions_collection = db["study_timer_sessions"]

# In-memory cache for static seeded lessons: {(chapter_index, tier): list[dict]}
_ADAPTIVE_LESSONS_RAM_CACHE: dict[tuple[int, str], list[dict]] = {}
_INDEXES_ENSURED = False


class CompleteLessonRequest(BaseModel):
    lesson_id: str = Field(..., min_length=2, max_length=120)
    time_spent_seconds: int = Field(default=0, ge=0, le=14400)
    video_watched: bool = Field(default=False)


def _user_id_str(current_user: dict) -> str:
    return str(current_user.get("_id"))


async def _ensure_study_indexes() -> None:
    """Creates compound indexes once so MongoDB Atlas never runs collection scans."""
    global _INDEXES_ENSURED
    if _INDEXES_ENSURED:
        return
    _INDEXES_ENSURED = True
    try:
        await adaptive_lessons_collection.create_index(
            [("chapter_index", 1), ("level", 1), ("lesson_number", 1)],
            background=True,
        )
        await progress_collection.create_index([("user_id", 1)], background=True)
    except Exception:
        # Non-blocking if index already exists or permissions are restricted
        pass


def _resolve_adaptive_tier(current_user: dict, learner_state: dict) -> str:
    """Maps user profile / learner_state to one of the 3 seeded tiers: beginner, intermediate, advanced."""
    explicit_candidates = [
        current_user.get("adaptive_tier"),
        current_user.get("skill_level"),
        learner_state.get("tier"),
        learner_state.get("level"),
        learner_state.get("difficulty"),
    ]
    for candidate in explicit_candidates:
        val = str(candidate or "").strip().lower()
        if val in ("beginner", "intermediate", "advanced"):
            return val

    pace = str(learner_state.get("learning_pace", "moderate")).lower()
    depth = str(learner_state.get("question_cognitive_depth", "conceptual")).lower()
    scaffolding = str(learner_state.get("hint_scaffolding", "guided")).lower()

    if "slow" in pace or "heavy" in scaffolding or "recall" in depth or "beginner" in pace:
        return "beginner"
    if (
        "fast" in pace
        or "minimal" in scaffolding
        or "trace" in depth
        or "analysis" in depth
        or "advanced" in pace
    ):
        return "advanced"
    return "intermediate"


async def _get_progress_doc(current_user: dict) -> tuple[dict | None, dict]:
    """Fetches progress document in a single MongoDB Atlas round-trip."""
    raw_id = current_user.get("_id")
    oid = ObjectId(raw_id) if isinstance(raw_id, str) and ObjectId.is_valid(raw_id) else raw_id
    candidates = [oid, str(raw_id)] if oid != str(raw_id) else [oid]

    docs = await progress_collection.find({"user_id": {"$in": candidates}}).to_list(length=2)
    if not docs:
        return None, {"user_id": oid}

    if len(docs) == 1:
        return docs[0], {"_id": docs[0]["_id"]}

    doc_oid = next((d for d in docs if d.get("user_id") == oid), docs[0])
    doc_str = next((d for d in docs if d["_id"] != doc_oid["_id"]), None)

    if doc_str:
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


def _find_chapter_record(progress_doc: dict | None, chapter_index: int) -> dict | None:
    if not progress_doc:
        return None
    for ch in progress_doc.get("chapters", []):
        if ch.get("chapter_index") == chapter_index:
            return ch
    return None


def _compute_chapter_progress(completed_count: int, total_lessons: int, video_watched: bool) -> int:
    """Computes 0-100 progress across 1 compulsory Video Lecture + N Theory Sub-Lessons."""
    total_items = 1 + max(0, total_lessons)
    completed_items = (1 if video_watched else 0) + min(completed_count, total_lessons)
    if completed_items >= total_items:
        return 100
    return round((completed_items / total_items) * 100)


async def _get_fallback_rag_lessons(chapter_index: int, learner_state: dict) -> list[dict]:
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


async def _get_chapter_lessons(
    current_user: dict, chapter_index: int, learner_state: dict
) -> tuple[list[dict], str]:
    """Loads seeded adaptive lessons from RAM cache first, falling back to MongoDB Atlas once."""
    tier = _resolve_adaptive_tier(current_user, learner_state)
    pace = str(learner_state.get("learning_pace", "moderate")).lower()
    style = str(learner_state.get("explanation_style", "step_by_step")).lower()

    cache_key = (chapter_index, tier)
    base_lessons = _ADAPTIVE_LESSONS_RAM_CACHE.get(cache_key)

    if base_lessons is None:
        await _ensure_study_indexes()
        cursor = adaptive_lessons_collection.find(
            {"chapter_index": chapter_index, "level": tier},
            {"_id": 0},
        ).sort("lesson_number", 1)
        seeded_docs = await cursor.to_list(length=50)

        if seeded_docs:
            base_lessons = []
            for idx, doc in enumerate(seeded_docs, start=1):
                resolved_title = (
                    doc.get("title")
                    or doc.get("lesson_title")
                    or doc.get("topic")
                    or f"Sub-Lesson {idx}"
                )
                base_lessons.append(
                    {
                        **doc,
                        "title": resolved_title,
                        "lesson_number": int(doc.get("lesson_number") or idx),
                        "adaptive_tier": tier,
                        "estimated_minutes": int(doc.get("estimated_minutes") or 4),
                        "min_read_seconds": int(doc.get("min_read_seconds") or 60),
                    }
                )
            _ADAPTIVE_LESSONS_RAM_CACHE[cache_key] = base_lessons

    if base_lessons:
        formatted = [
            {
                **lesson,
                "explanation_style": style,
                "learning_pace": pace,
            }
            for lesson in base_lessons
        ]
        return formatted, tier

    fallback_lessons = await _get_fallback_rag_lessons(chapter_index, learner_state)
    return fallback_lessons, tier


async def _build_chapter_study_payload(
    current_user: dict,
    chapter_index: int,
    chapter_rec: dict,
    doc_filter: dict,
    learner_state: dict,
    unlocked_chapters: list[dict],
) -> dict:
    lessons, adaptive_tier = await _get_chapter_lessons(
        current_user, chapter_index, learner_state
    )
    video_watched = bool(chapter_rec.get("video_watched", False))

    valid_ids = {lesson["lesson_id"] for lesson in lessons}
    raw_completed = chapter_rec.get("completed_lessons", [])
    completed_ids = [lid for lid in raw_completed if lid in valid_ids]

    total_lessons = len(lessons)
    computed_progress = _compute_chapter_progress(
        len(completed_ids), total_lessons, video_watched
    )

    if computed_progress != chapter_rec.get("study_progress", 0) or len(completed_ids) != len(raw_completed):
        # Fire-and-forget DB sync so response returns immediately without waiting for write ACK
        asyncio.create_task(
            progress_collection.update_one(
                {**doc_filter, "chapters.chapter_index": chapter_index},
                {
                    "$set": {
                        "chapters.$.completed_lessons": completed_ids,
                        "chapters.$.study_progress": computed_progress,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
        )

    enriched_lessons = [
        {
            **lesson,
            "is_completed": lesson["lesson_id"] in completed_ids,
        }
        for lesson in lessons
    ]

    chapter_meta = CHAPTER_TOPIC_MAP[chapter_index]
    return {
        "has_unlocked_chapter": True,
        "unlocked_chapters": unlocked_chapters,
        "chapter_index": chapter_index,
        "chapter_title": chapter_meta["title"],
        "track": chapter_meta["track"],
        "adaptive_tier": adaptive_tier,
        "video_watched": video_watched,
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
    """Single-call endpoint returning unlocked chapters + active chapter lessons."""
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
    await study_sessions_collection.delete_many({"user_id": _user_id_str(current_user)})
    return {"status": "reset"}


@router.post("/{chapter_index}/video-watched")
async def mark_chapter_video_watched(
    chapter_index: int = Path(..., ge=1, le=17),
    current_user: dict = Depends(get_current_user),
):
    """Records 80%+ continuous watch completion for the chapter's video lecture."""
    progress_doc, doc_filter = await _get_progress_doc(current_user)
    chapter_rec = _find_chapter_record(progress_doc, chapter_index)

    if not chapter_rec or chapter_rec.get("status") == "locked":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Chapter {chapter_index} is locked.",
        )

    learner_state = current_user.get("learner_state", {})
    lessons, _ = await _get_chapter_lessons(current_user, chapter_index, learner_state)
    valid_ids = {lesson["lesson_id"] for lesson in lessons}
    existing_completed = [
        lid for lid in chapter_rec.get("completed_lessons", []) if lid in valid_ids
    ]

    new_progress = _compute_chapter_progress(
        len(existing_completed), len(lessons), video_watched=True
    )

    await progress_collection.update_one(
        {**doc_filter, "chapters.chapter_index": chapter_index},
        {
            "$set": {
                "chapters.$.video_watched": True,
                "chapters.$.video_watched_at": datetime.now(timezone.utc),
                "chapters.$.study_progress": new_progress,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )

    return {
        "chapter_index": chapter_index,
        "video_watched": True,
        "study_progress": new_progress,
        "study_gate_passed": new_progress == 100,
        "message": "Chapter video lecture completed.",
    }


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
    lessons, _ = await _get_chapter_lessons(current_user, chapter_index, learner_state)
    target_lesson = next((l for l in lessons if l["lesson_id"] == lesson_id), None)

    if not target_lesson:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lesson not found in this chapter.",
        )

    video_watched = bool(chapter_rec.get("video_watched", False)) or bool(payload.video_watched)

    valid_ids = [lesson["lesson_id"] for lesson in lessons]
    existing_completed = [
        lid for lid in chapter_rec.get("completed_lessons", []) if lid in valid_ids
    ]
    if lesson_id not in existing_completed:
        existing_completed.append(lesson_id)

    total_lessons = len(valid_ids)
    new_progress = _compute_chapter_progress(
        len(existing_completed), total_lessons, video_watched
    )

    update_fields = {
        "chapters.$.completed_lessons": existing_completed,
        "chapters.$.study_progress": new_progress,
        "updated_at": datetime.now(timezone.utc),
    }
    if video_watched:
        update_fields["chapters.$.video_watched"] = True

    await progress_collection.update_one(
        {**doc_filter, "chapters.chapter_index": chapter_index},
        {"$set": update_fields},
    )

    return {
        "message": "Lesson marked as read.",
        "chapter_index": chapter_index,
        "lesson_id": lesson_id,
        "video_watched": video_watched,
        "completed_lessons": existing_completed,
        "completed_count": len(existing_completed),
        "total_lessons": total_lessons,
        "study_progress": new_progress,
        "study_gate_passed": new_progress == 100,
    }