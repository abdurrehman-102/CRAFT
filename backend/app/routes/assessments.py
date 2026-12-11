import random
from typing import Any
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.agents.planner_agent import infer_learner_level
from app.database import db, progress_collection
from app.routes.auth import get_current_user
from app.services.orchestrator_service import orchestrator_service
from app.services.rag_engine import CHAPTER_TOPIC_MAP

router = APIRouter(prefix="/api/assessments", tags=["Assessments"])


class StartAssessmentRequest(BaseModel):
    mode: str = Field(default="guided", pattern="^(guided|open|final_exam)$")
    chapter_index: int | None = None
    question_count: int | None = Field(default=None, ge=5, le=15)


class SubmitAssessmentRequest(BaseModel):
    session_id: str
    mcq_answers: dict[str, int] = Field(default_factory=dict)
    part_b_response: str = ""


@router.get("/overview")
async def get_assessments_overview(
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    raw_id = current_user.get("_id")
    user_id_str = str(raw_id)
    oid = (
        ObjectId(raw_id)
        if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
        else raw_id
    )
    learner_state = current_user.get("learner_state", {})
    current_level = infer_learner_level(learner_state)

    progress_doc = await progress_collection.find_one(
        {"user_id": {"$in": [oid, user_id_str]}}
    )

    guided_chapters: list[dict[str, Any]] = []
    passed_chapter_indices: set[int] = set()

    if progress_doc:
        for ch in progress_doc.get("chapters", []):
            idx = int(ch.get("chapter_index", 0))
            if idx not in CHAPTER_TOPIC_MAP:
                continue
            status = ch.get("status", "locked")
            is_passed = bool(ch.get("assessment_passed", False))
            if is_passed:
                passed_chapter_indices.add(idx)

            if status in ("active", "completed"):
                study_progress = int(ch.get("study_progress", 0))
                study_ready = (
                    bool(ch.get("study_gate_passed"))
                    or study_progress >= 100
                    or status == "completed"
                )
                guided_chapters.append({
                    "chapter_index": idx,
                    "title": CHAPTER_TOPIC_MAP[idx]["title"],
                    "track": CHAPTER_TOPIC_MAP[idx]["track"],
                    "status": status,
                    "study_progress": study_progress,
                    "study_ready": study_ready,
                    "assessment_passed": is_passed,
                })

    guided_chapters.sort(key=lambda c: c["chapter_index"])

    total_chapters_count = len(CHAPTER_TOPIC_MAP)
    completed_chapters_count = len(passed_chapter_indices)
    all_chapters_completed = completed_chapters_count >= total_chapters_count

    if not guided_chapters:
        guided_state = "no_course_unlocked"
    elif any(c["study_ready"] for c in guided_chapters):
        guided_state = "ready"
    else:
        guided_state = "study_in_progress"

    all_chapters = [
        {
            "chapter_index": idx,
            "title": meta["title"],
            "track": meta["track"],
        }
        for idx, meta in sorted(CHAPTER_TOPIC_MAP.items())
    ]

    return {
        "guided_state": guided_state,
        "guided_chapters": guided_chapters,
        "all_chapters": all_chapters,
        "final_exam_status": {
            "eligible": all_chapters_completed,
            "completed_chapters_count": completed_chapters_count,
            "total_chapters_count": total_chapters_count,
            "passed": bool(learner_state.get("final_exam_passed", False)),
            "certificate_id": learner_state.get("certificate_id"),
            "certified_tier": learner_state.get("certified_tier"),
        },
        "learner_metrics": {
            "current_level": current_level,
            "daily_streak": int(learner_state.get("daily_streak", 0)),
        },
    }


@router.get("/certificate")
async def get_user_certificates(
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    raw_id = current_user.get("_id")
    user_id_str = str(raw_id)
    oid = (
        ObjectId(raw_id)
        if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
        else raw_id
    )
    learner_state = current_user.get("learner_state", {})
    current_level = infer_learner_level(learner_state)

    progress_doc = await progress_collection.find_one(
        {"user_id": {"$in": [oid, user_id_str]}}
    )
    passed_indices = {
        int(ch.get("chapter_index", 0))
        for ch in (progress_doc or {}).get("chapters", [])
        if ch.get("assessment_passed") and int(ch.get("chapter_index", 0)) in CHAPTER_TOPIC_MAP
    }

    total_chapters = len(CHAPTER_TOPIC_MAP)
    completed_chapters = len(passed_indices)
    student_name = (
        current_user.get("full_name")
        or current_user.get("name")
        or current_user.get("username")
        or (current_user.get("email") or "CRAFT Student").split("@")[0]
    )

    is_certified = bool(learner_state.get("final_exam_passed", False))
    cpp_credential = {
        "course_key": "cpp20_core",
        "course_title": "C++20 Programming Fundamentals & Object-Oriented Programming",
        "student_name": student_name,
        "certified": is_certified,
        "certificate_id": learner_state.get("certificate_id") if is_certified else None,
        "certified_tier": (
            learner_state.get("certified_tier") or current_level.title()
        ),
        "certified_at": learner_state.get("certified_at") if is_certified else None,
        "eligible_for_final_exam": completed_chapters >= total_chapters,
        "completed_chapters_count": completed_chapters,
        "total_chapters_count": total_chapters,
    }

    # Scalable list so future course certifications automatically render in the gallery
    extra_certificates = learner_state.get("additional_certificates") or []
    certificates_list = [cpp_credential, *extra_certificates]

    return {
        **cpp_credential,
        "certificates": certificates_list,
    }


@router.post("/start")
async def start_assessment(
    payload: StartAssessmentRequest,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    raw_id = current_user.get("_id")
    oid = (
        ObjectId(raw_id)
        if isinstance(raw_id, str) and ObjectId.is_valid(raw_id)
        else raw_id
    )
    learner_state = current_user.get("learner_state", {})

    if payload.mode == "final_exam":
        if learner_state.get("final_exam_passed"):
            raise HTTPException(
                status_code=400,
                detail="You have already passed the Final Certification Exam and earned your official certificate.",
            )

        progress_doc = await progress_collection.find_one(
            {"user_id": {"$in": [oid, str(raw_id)]}}
        )
        passed_indices = {
            int(ch.get("chapter_index", 0))
            for ch in (progress_doc or {}).get("chapters", [])
            if ch.get("assessment_passed") and int(ch.get("chapter_index", 0)) in CHAPTER_TOPIC_MAP
        }
        if len(passed_indices) < len(CHAPTER_TOPIC_MAP):
            raise HTTPException(
                status_code=400,
                detail=f"Complete and pass all {len(CHAPTER_TOPIC_MAP)} chapters first ({len(passed_indices)}/{len(CHAPTER_TOPIC_MAP)} passed) to unlock the Final Certification Exam.",
            )
        include_part_b = True
        resolved_q_count = 15

    elif payload.mode == "guided":
        if not payload.chapter_index or payload.chapter_index not in CHAPTER_TOPIC_MAP:
            raise HTTPException(
                status_code=400, detail="Select a valid unlocked chapter."
            )

        progress_doc = await progress_collection.find_one(
            {"user_id": {"$in": [oid, str(raw_id)]}}
        )
        target_ch = next(
            (
                c
                for c in (progress_doc or {}).get("chapters", [])
                if int(c.get("chapter_index", 0)) == payload.chapter_index
            ),
            None,
        )
        if not target_ch or target_ch.get("status") not in ("active", "completed"):
            raise HTTPException(
                status_code=400,
                detail="This chapter is not unlocked yet. Use Open Practice Assessment or unlock it in Curriculum.",
            )
        study_ready = (
            bool(target_ch.get("study_gate_passed"))
            or int(target_ch.get("study_progress", 0)) >= 100
            or target_ch.get("status") == "completed"
        )
        if not study_ready:
            raise HTTPException(
                status_code=400,
                detail="Complete 100% of Guided Study for this chapter first before taking the Guided Assessment.",
            )

        include_part_b = random.choice([True, False])
        resolved_q_count = (
            random.randint(5, 8) if include_part_b else random.randint(6, 10)
        )
    else:
        include_part_b = True
        resolved_q_count = max(5, min(10, int(payload.question_count or 7)))

    try:
        return await orchestrator_service.dispatch_assessment_generation(
            current_user=current_user,
            mode=payload.mode,
            chapter_index=payload.chapter_index,
            question_count=resolved_q_count,
            include_part_b=include_part_b,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/submit")
async def submit_assessment(
    payload: SubmitAssessmentRequest,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return await orchestrator_service.dispatch_assessment_grading(
            current_user=current_user,
            session_id=payload.session_id,
            mcq_answers=payload.mcq_answers,
            part_b_response=payload.part_b_response,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))