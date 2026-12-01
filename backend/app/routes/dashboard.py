from fastapi import APIRouter, Depends, HTTPException, status
from app.database import learner_profiles_collection, progress_collection
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


def build_focus_recommendation(profile: dict, active_chapter: dict | None) -> str:
    repeated_doubts = profile.get("question_profile", {}).get("repeated_doubts", [])
    pace = profile.get("learning_pace", "guided_slow")

    if repeated_doubts:
        topics_str = ", ".join(repeated_doubts[:3])
        return f"Review flagged concepts ({topics_str}) using dry-run examples before attempting the chapter assessment."

    if active_chapter:
        chapter_name = active_chapter["chapter_key"]
        pct = active_chapter.get("learning_percentage", 0)
        if pct >= 100 and not active_chapter.get("quiz_passed", False):
            return f"Study phase for {chapter_name} is complete. Proceed to the chapter assessment to unlock the next topic."
        if pace == "guided_slow":
            return f"Break {chapter_name} into small step-by-step code examples and trace variables line by line."
        if pace == "accelerated":
            return f"Explore memory edge cases and compiler behavior for {chapter_name} in the C++ workspace."
        return f"Complete the structured lesson for {chapter_name} and test sample code in the workspace."

    return "Open the Curriculum roadmap to begin or review your C++ modules."


@router.get("/overview")
async def get_dashboard_overview(current_user: dict = Depends(get_current_user)):
    user_id = current_user["_id"]

    progress_doc = await progress_collection.find_one({"user_id": user_id})
    if not progress_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Progress record not found for student."
        )

    profile_doc = await learner_profiles_collection.find_one({"user_id": user_id})
    if not profile_doc:
        profile_doc = {
            "learning_pace": "guided_slow",
            "explanation_style": "analogy_and_dry_run",
            "hint_scaffolding": "high",
            "question_profile": {
                "dominant_depth": "level_1",
                "avg_questions_per_topic": 0.0,
                "repeated_doubts": []
            }
        }

    all_chapters = progress_doc.get("chapters", [])

    # UC-03: Only expose active and completed chapters on Dashboard (never locked chapters)
    active_chapter = next(
        (ch for ch in all_chapters if ch.get("status") == "active"),
        None
    )
    completed_chapters = [
        ch for ch in all_chapters if ch.get("status") == "completed"
    ]

    # PF = Chapters 1..9 (9 topics), OOP = Chapters 10..17 (8 topics)
    pf_completed = sum(
        1 for ch in completed_chapters if 1 <= ch.get("chapter_index", 0) <= 9
    )
    oop_completed = sum(
        1 for ch in completed_chapters if 10 <= ch.get("chapter_index", 0) <= 17
    )

    total_completed = len(completed_chapters)
    overall_percentage = round((total_completed / 17) * 100) if all_chapters else 0

    focus_tip = build_focus_recommendation(profile_doc, active_chapter)

    return {
        "user": {
            "id": user_id,
            "full_name": current_user.get("full_name"),
            "email": current_user.get("email"),
            "university": current_user.get("university"),
            "roll_no": current_user.get("roll_no"),
            "semester": current_user.get("semester"),
            "learning_started": current_user.get("learning_started", False),
            "theme_preference": current_user.get("theme_preference", "system"),
        },
        "active_chapter": active_chapter,
        "completed_chapters": completed_chapters,
        "stats": {
            "total_chapters": 17,
            "completed_count": total_completed,
            "overall_percentage": overall_percentage,
            "pf_completed": pf_completed,
            "pf_total": 9,
            "oop_completed": oop_completed,
            "oop_total": 8,
        },
        "learner_profile": {
            "learning_pace": profile_doc.get("learning_pace", "guided_slow"),
            "explanation_style": profile_doc.get("explanation_style", "analogy_and_dry_run"),
            "hint_scaffolding": profile_doc.get("hint_scaffolding", "high"),
            "dominant_depth": profile_doc.get("question_profile", {}).get("dominant_depth", "level_1"),
            "repeated_doubts": profile_doc.get("question_profile", {}).get("repeated_doubts", []),
            "focus_recommendation": focus_tip,
        },
    }