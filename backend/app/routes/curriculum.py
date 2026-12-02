from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from app.database import users_collection, progress_collection
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/curriculum", tags=["Curriculum"])


@router.get("/roadmap")
async def get_curriculum_roadmap(current_user: dict = Depends(get_current_user)):
    user_id = current_user["_id"]

    progress_doc = await progress_collection.find_one({"user_id": user_id})
    if not progress_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Curriculum progress record not found for student."
        )

    raw_chapters = sorted(
        progress_doc.get("chapters", []),
        key=lambda c: c.get("chapter_index", 0)
    )

    enriched_chapters = []
    completed_count = 0
    pf_completed = 0
    oop_completed = 0
    active_chapter_index = None

    for ch in raw_chapters:
        idx = ch.get("chapter_index", 0)
        ch_status = ch.get("status", "locked")
        is_pf = 1 <= idx <= 9

        if ch_status == "completed":
            completed_count += 1
            if is_pf:
                pf_completed += 1
            else:
                oop_completed += 1
        elif ch_status == "active":
            active_chapter_index = idx

        if ch_status == "locked":
            if idx == 1:
                unlock_requirement = "Click 'Unlock Chapter 1' to begin your guided C++ path."
            else:
                unlock_requirement = (
                    f"Complete Chapter {idx - 1} study (100%) and pass its assessment to unlock."
                )
        else:
            unlock_requirement = None

        enriched_chapters.append({
            "chapter_index": idx,
            "chapter_key": ch.get("chapter_key"),
            "track": "Programming Fundamentals" if is_pf else "Object-Oriented Programming",
            "track_code": "PF" if is_pf else "OOP",
            "status": ch_status,
            "learning_percentage": ch.get("learning_percentage", 0),
            "quiz_passed": ch.get("quiz_passed", False),
            "unlock_requirement": unlock_requirement,
        })

    return {
        "learning_started": current_user.get("learning_started", False),
        "active_chapter_index": active_chapter_index,
        "summary": {
            "total_chapters": len(enriched_chapters),
            "completed_count": completed_count,
            "overall_percentage": round((completed_count / 17) * 100) if enriched_chapters else 0,
            "pf_completed": pf_completed,
            "pf_total": 9,
            "oop_completed": oop_completed,
            "oop_total": 8,
        },
        "chapters": enriched_chapters,
    }


@router.post("/unlock-first")
async def unlock_first_chapter(current_user: dict = Depends(get_current_user)):
    user_id = current_user["_id"]

    progress_doc = await progress_collection.find_one({"user_id": user_id})
    if not progress_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Curriculum progress record not found."
        )

    chapters = progress_doc.get("chapters", [])
    if not chapters:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No chapters initialized in progress record."
        )

    first_chapter = next((c for c in chapters if c.get("chapter_index") == 1), None)
    if not first_chapter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chapter 1 not found."
        )

    if first_chapter.get("status") == "locked":
        await progress_collection.update_one(
            {"user_id": user_id, "chapters.chapter_index": 1},
            {
                "$set": {
                    "chapters.$.status": "active",
                    "updated_at": datetime.now(timezone.utc),
                }
            }
        )

    if not current_user.get("learning_started", False):
        await users_collection.update_one(
            {"_id": user_id},
            {
                "$set": {
                    "learning_started": True,
                    "updated_at": datetime.now(timezone.utc),
                }
            }
        )

    return {
        "message": "Chapter 1 unlocked successfully.",
        "learning_started": True,
        "unlocked_chapter": {
            "chapter_index": 1,
            "chapter_key": first_chapter.get("chapter_key"),
            "status": "active",
        },
    }


@router.get("/chapter/{chapter_index}/access")
async def verify_chapter_access(
    chapter_index: int,
    current_user: dict = Depends(get_current_user)
):
    if chapter_index < 1 or chapter_index > 17:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chapter index must be between 1 and 17."
        )

    progress_doc = await progress_collection.find_one({"user_id": current_user["_id"]})
    if not progress_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Progress record not found."
        )

    chapter = next(
        (c for c in progress_doc.get("chapters", []) if c.get("chapter_index") == chapter_index),
        None
    )
    if not chapter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chapter not found."
        )

    if chapter.get("status") == "locked":
        prereq_msg = (
            "Please unlock Chapter 1 from the Curriculum page first."
            if chapter_index == 1
            else f"Chapter {chapter_index} is locked. Complete Chapter {chapter_index - 1} and pass its assessment first."
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=prereq_msg
        )

    return {
        "allowed": True,
        "chapter": chapter,
    }