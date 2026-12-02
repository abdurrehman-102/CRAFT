from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from app.database import progress_collection
from app.services.rag_engine import rag_engine
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/rag", tags=["Curated RAG"])


class RAGRetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    chapter_index: int | None = Field(default=None, ge=1, le=17)
    top_k: int = Field(default=4, ge=1, le=10)


@router.get("/status")
async def get_rag_status(current_user: dict = Depends(get_current_user)):
    try:
        stats = rag_engine.get_health_stats()
        return {"status": "ready", **stats}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"RAG Engine initialization failed: {str(exc)}",
        )


@router.post("/retrieve")
async def retrieve_grounded_context(
    payload: RAGRetrieveRequest,
    current_user: dict = Depends(get_current_user),
):
    try:
        progress_doc = await progress_collection.find_one({"user_id": current_user["_id"]})
        unlocked_indices = sorted(
            [
                c["chapter_index"]
                for c in (progress_doc.get("chapters", []) if progress_doc else [])
                if c.get("status") in ("active", "completed")
            ]
        )

        # If 0 chapters unlocked (user hasn't started guided path yet), allow all 17 chapters
        effective_allowed = unlocked_indices if len(unlocked_indices) > 0 else None

        result = rag_engine.retrieve(
            query=payload.query,
            chapter_index=payload.chapter_index,
            top_k=payload.top_k,
            allowed_chapter_indices=effective_allowed,
        )
        return result
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"RAG retrieval error: {str(exc)}",
        )