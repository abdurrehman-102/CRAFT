from datetime import datetime, timezone
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from app.database import progress_collection
from app.services.rag_engine import CHAPTER_GUIDED_LESSONS, CHAPTER_TOPIC_MAP
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/curriculum", tags=["Curriculum Roadmap"])


async def _get_and_sync_progress_doc(current_user: dict) -> tuple[dict | None, ObjectId]:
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
        return doc_oid, oid

    if doc_oid:
        return doc_oid, oid

    if doc_str:
        await progress_collection.update_one(
            {"_id": doc_str["_id"]},
            {"$set": {"user_id": oid, "updated_at": datetime.now(timezone.utc)}},
        )
        doc_str["user_id"] = oid
        return doc_str, oid

    return None, oid


def _build_roadmap_response(progress_doc: dict | None) -> dict:
    stored_map: dict[int, dict] = {}
    if progress_doc:
        for ch in progress_doc.get("chapters", []):
            idx = ch.get("chapter_index")
            if isinstance(idx, int):
                stored_map[idx] = ch

    chapters_payload: list[dict] = []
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

            # Reconcile study_progress if completed_lessons array is present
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

        if status_val == "completed":
            if track == "PF":
                pf_completed += 1
            else:
                oop_completed += 1

        chapters_payload.append(
            {
                "chapter_index": idx,
                "chapter_key": title,
                "title": title,
                "track": track,
                "status": status_val,
                "study_progress": study_progress,
                "study_gate_passed": study_progress >= 100,
                "assessment_passed": assessment_passed,
                "best_score": best_score,
            }
        )

    completed_count = pf_completed + oop_completed
    completion_percentage = round((completed_count / 17) * 100)
    has_unlocked_any = any(c["status"] in ("active", "completed") for c in chapters_payload)
    active_chapter = next((c for c in chapters_payload if c["status"] == "active"), None)

    return {
        "total_chapters": 17,
        "pf_total": 9,
        "pf_completed": pf_completed,
        "oop_total": 8,
        "oop_completed": oop_completed,
        "completed_count": completed_count,
        "completion_percentage": completion_percentage,
        "has_unlocked_any": has_unlocked_any,
        "active_chapter": active_chapter,
        "chapters": chapters_payload,
    }


@router.get("/roadmap")
async def get_curriculum_roadmap(current_user: dict = Depends(get_current_user)):
    progress_doc, _ = await _get_and_sync_progress_doc(current_user)
    return _build_roadmap_response(progress_doc)


@router.get("")
async def get_curriculum_root(current_user: dict = Depends(get_current_user)):
    progress_doc, _ = await _get_and_sync_progress_doc(current_user)
    return _build_roadmap_response(progress_doc)


@router.post("/unlock-chapter-1")
async def unlock_chapter_one(current_user: dict = Depends(get_current_user)):
    progress_doc, oid = await _get_and_sync_progress_doc(current_user)
    now = datetime.now(timezone.utc)

    if progress_doc and progress_doc.get("chapters"):
        chapters = progress_doc["chapters"]
        ch1 = next((c for c in chapters if c.get("chapter_index") == 1), None)
        if ch1 and ch1.get("status") in ("active", "completed"):
            return _build_roadmap_response(progress_doc)

        if ch1:
            ch1["status"] = "active"
        else:
            chapters.insert(
                0,
                {
                    "chapter_index": 1,
                    "chapter_key": CHAPTER_TOPIC_MAP[1]["title"],
                    "track": "PF",
                    "status": "active",
                    "study_progress": 0,
                    "completed_lessons": [],
                    "assessment_passed": False,
                },
            )
        await progress_collection.update_one(
            {"_id": progress_doc["_id"]},
            {"$set": {"chapters": chapters, "updated_at": now}},
        )
        updated_doc = await progress_collection.find_one({"_id": progress_doc["_id"]})
        return _build_roadmap_response(updated_doc)

    initial_chapters = []
    for idx in range(1, 18):
        meta = CHAPTER_TOPIC_MAP[idx]
        initial_chapters.append(
            {
                "chapter_index": idx,
                "chapter_key": meta["title"],
                "track": meta["track"],
                "status": "active" if idx == 1 else "locked",
                "study_progress": 0,
                "completed_lessons": [],
                "assessment_passed": False,
            }
        )

    await progress_collection.update_one(
        {"user_id": oid},
        {
            "$set": {
                "user_id": oid,
                "chapters": initial_chapters,
                "created_at": now,
                "updated_at": now,
            }
        },
        upsert=True,
    )
    created_doc = await progress_collection.find_one({"user_id": oid})
    return _build_roadmap_response(created_doc)


@router.post("/initialize")
async def initialize_curriculum_alias(current_user: dict = Depends(get_current_user)):
    return await unlock_chapter_one(current_user)