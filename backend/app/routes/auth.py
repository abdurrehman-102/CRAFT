from datetime import datetime, timezone
from bson import ObjectId
from fastapi import APIRouter, HTTPException, status, Depends
from app.models.auth_schemas import SignUpRequest, LoginRequest, TokenResponse
from app.database import users_collection, learner_profiles_collection, progress_collection
from app.utils.security import hash_password, verify_password, create_access_token, get_current_user
from app.models.auth_schemas import SignUpRequest, LoginRequest, ResetPasswordRequest, TokenResponse
from datetime import datetime, timezone
from typing import Literal
from bson import ObjectId
from pydantic import BaseModel


router = APIRouter(prefix="/api/auth", tags=["Authentication"])

APPROVED_17_CHAPTERS = [
    "Variables and data types",
    "if/switch",
    "loops",
    "functions",
    "arrays",
    "strings",
    "pointers",
    "dynamic memory",
    "structures",
    "classes",
    "inheritance",
    "polymorphism",
    "templates",
    "STL",
    "exceptions",
    "file handling",
    "common programming errors"
]

@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def signup(data: SignUpRequest):
    normalized_email = data.email.lower().strip()
    existing_user = await users_collection.find_one({"email": normalized_email})
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists."
        )

    now = datetime.now(timezone.utc)
    user_doc = {
        "full_name": data.full_name.strip(),
        "email": normalized_email,
        "hashed_password": hash_password(data.password),
        "university": data.university.strip(),
        "roll_no": data.roll_no.strip(),
        "semester": data.semester,
        "theme_preference": "system",
        "learning_started": False,
        "created_at": now
    }

    result = await users_collection.insert_one(user_doc)
    user_id = str(result.inserted_id)

    # Initialize Beginner-First Behavioral Learner Profile
    learner_profile_doc = {
        "user_id": user_id,
        "learning_pace": "guided_slow",
        "explanation_style": "analogy_and_dry_run",
        "hint_scaffolding": "high",
        "question_profile": {
            "dominant_depth": "level_1",
            "avg_questions_per_topic": 0.0,
            "repeated_doubts": []
        },
        "topic_history": [],
        "updated_at": now
    }
    await learner_profiles_collection.insert_one(learner_profile_doc)

    # Initialize Progress (All 17 chapters locked until student clicks Start Learning)
    chapters_state = [
        {
            "chapter_index": idx + 1,
            "chapter_key": ch,
            "status": "locked",
            "learning_percentage": 0,
            "quiz_passed": False
        }
        for idx, ch in enumerate(APPROVED_17_CHAPTERS)
    ]
    await progress_collection.insert_one({
        "user_id": user_id,
        "chapters": chapters_state,
        "updated_at": now
    })

    token = create_access_token(user_id=user_id, email=normalized_email)
    return TokenResponse(
        access_token=token,
        is_new_user=True,
        user={
            "id": user_id,
            "full_name": user_doc["full_name"],
            "email": user_doc["email"],
            "university": user_doc["university"],
            "roll_no": user_doc["roll_no"],
            "semester": user_doc["semester"],
            "theme_preference": user_doc["theme_preference"],
            "learning_started": False
        }
    )

@router.post("/login", response_model=TokenResponse)
async def login(data: LoginRequest):
    normalized_email = data.email.lower().strip()
    user = await users_collection.find_one({"email": normalized_email})
    if not user or not verify_password(data.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )

    user_id = str(user["_id"])
    token = create_access_token(user_id=user_id, email=user["email"])
    return TokenResponse(
        access_token=token,
        is_new_user=False,
        user={
            "id": user_id,
            "full_name": user["full_name"],
            "email": user["email"],
            "university": user["university"],
            "roll_no": user["roll_no"],
            "semester": user["semester"],
            "theme_preference": user.get("theme_preference", "system"),
            "learning_started": user.get("learning_started", False)
        }
    )

@router.post("/start-learning")
async def start_learning(current_user: dict = Depends(get_current_user)):
    """UC-01: Unlocks Chapter 1 only when the student explicitly initiates learning."""
    user_id = current_user["_id"]

    await users_collection.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"learning_started": True}}
    )

    progress = await progress_collection.find_one({"user_id": user_id})
    if progress and progress.get("chapters"):
        if progress["chapters"][0]["status"] == "locked":
            await progress_collection.update_one(
                {"user_id": user_id},
                {
                    "$set": {
                        "chapters.0.status": "active",
                        "updated_at": datetime.now(timezone.utc)
                    }
                }
            )

    return {"message": "Chapter 1 unlocked.", "learning_started": True}

@router.get("/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    return current_user

# File ke bilkul aakhir mein yeh route add karein:
@router.post("/reset-password")
async def reset_password(data: ResetPasswordRequest):
    normalized_email = data.email.lower().strip()
    normalized_roll = data.roll_no.strip()

    user = await users_collection.find_one({"email": normalized_email})
    if not user or user.get("roll_no", "").strip().lower() != normalized_roll.lower():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student account matches this email and roll number."
        )

    await users_collection.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "hashed_password": hash_password(data.new_password),
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    return {"message": "Password reset successfully. Please sign in with your new password."}


class ThemePreferenceUpdate(BaseModel):
    theme_preference: Literal["light", "dark", "system"]


@router.patch("/theme")
async def update_theme_preference(
    payload: ThemePreferenceUpdate,
    current_user: dict = Depends(get_current_user),
):
    raw_id = current_user.get("_id")
    query_filter = (
        {"_id": ObjectId(raw_id)}
        if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
        else {"_id": raw_id}
    )

    result = await users_collection.update_one(
        query_filter,
        {
            "$set": {
                "theme_preference": payload.theme_preference,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )

    if result.matched_count == 0 and current_user.get("email"):
        result = await users_collection.update_one(
            {"email": current_user["email"]},
            {
                "$set": {
                    "theme_preference": payload.theme_preference,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

    return {
        "message": "Theme preference updated successfully.",
        "theme_preference": payload.theme_preference,
        "matched": result.matched_count,
    }