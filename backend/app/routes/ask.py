from datetime import datetime, timezone
import json
from typing import Literal
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from app.database import db
from app.services.ask_agent_service import ask_agent_service
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/ask", tags=["Ask CRAFT Q&A"])
ask_sessions_collection = db["ask_craft_sessions"]


class AskStreamRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)
    scope_mode: Literal["open", "chapters"] = Field(default="open")
    selected_chapter: int | None = Field(default=None, ge=1, le=50)


def _user_id_str(current_user: dict) -> str:
    return str(current_user.get("_id"))


def _format_sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _make_session_title(query: str) -> str:
    cleaned = " ".join((query or "").strip().split())
    if len(cleaned) <= 52:
        return cleaned
    return cleaned[:49].rstrip() + "..."


@router.get("/chapters-scope")
async def get_ask_chapters_scope(current_user: dict = Depends(get_current_user)):
    return await ask_agent_service.get_chapters_scope_metadata(current_user)


@router.get("/sessions")
async def list_ask_sessions(current_user: dict = Depends(get_current_user)):
    uid = _user_id_str(current_user)
    cursor = ask_sessions_collection.find(
        {"user_id": uid},
        {"messages": 0},
    ).sort("updated_at", -1).limit(30)

    sessions = []
    async for doc in cursor:
        updated_at = doc.get("updated_at")
        sessions.append(
            {
                "session_id": str(doc["_id"]),
                "title": doc.get("title", "Study Question"),
                "preferred_language": doc.get("preferred_language", "English"),
                "message_count": int(doc.get("message_count", 0)),
                "updated_at": updated_at.isoformat() if updated_at else None,
            }
        )
    return {"sessions": sessions}


@router.get("/sessions/{session_id}")
async def get_ask_session_detail(
    session_id: str = Path(..., min_length=12, max_length=64),
    current_user: dict = Depends(get_current_user),
):
    if not ObjectId.is_valid(session_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid session identifier.",
        )

    uid = _user_id_str(current_user)
    doc = await ask_sessions_collection.find_one(
        {"_id": ObjectId(session_id), "user_id": uid}
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session not found.",
        )

    return {
        "session_id": str(doc["_id"]),
        "title": doc.get("title", "Study Question"),
        "preferred_language": doc.get("preferred_language", "English"),
        "messages": doc.get("messages", []),
    }


@router.delete("/sessions/{session_id}")
async def delete_ask_session(
    session_id: str = Path(..., min_length=12, max_length=64),
    current_user: dict = Depends(get_current_user),
):
    if not ObjectId.is_valid(session_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid session identifier.",
        )

    uid = _user_id_str(current_user)
    res = await ask_sessions_collection.delete_one(
        {"_id": ObjectId(session_id), "user_id": uid}
    )
    if res.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found or already deleted.",
        )
    return {"deleted": True, "session_id": session_id}


@router.post("/stream")
async def stream_ask_craft(
    payload: AskStreamRequest,
    current_user: dict = Depends(get_current_user),
):
    uid = _user_id_str(current_user)
    query_text = payload.query.strip()
    now = datetime.now(timezone.utc)

    session_doc = None
    if payload.session_id and ObjectId.is_valid(payload.session_id):
        session_doc = await ask_sessions_collection.find_one(
            {"_id": ObjectId(payload.session_id), "user_id": uid}
        )

    existing_lang = session_doc.get("preferred_language") if session_doc else None
    resolved_lang = ask_agent_service.resolve_session_language(query_text, existing_lang)

    if session_doc is None:
        new_doc = {
            "user_id": uid,
            "title": _make_session_title(query_text),
            "preferred_language": resolved_lang,
            "messages": [],
            "message_count": 0,
            "created_at": now,
            "updated_at": now,
        }
        insert_res = await ask_sessions_collection.insert_one(new_doc)
        session_oid = insert_res.inserted_id
        existing_messages = []
    else:
        session_oid = session_doc["_id"]
        existing_messages = session_doc.get("messages", [])

    session_id_str = str(session_oid)

    user_message = {
        "role": "user",
        "content": query_text,
        "timestamp": now.isoformat(),
    }

    await ask_sessions_collection.update_one(
        {"_id": session_oid},
        {
            "$push": {"messages": user_message},
            "$inc": {"message_count": 1},
            "$set": {
                "preferred_language": resolved_lang,
                "updated_at": now,
            },
        },
    )

    async def event_generator():
        yield _format_sse(
            "session",
            {
                "session_id": session_id_str,
                "preferred_language": resolved_lang,
                "title": _make_session_title(query_text)
                if not existing_messages
                else session_doc.get("title", _make_session_title(query_text)),
            },
        )

        final_assistant_text = ""
        final_citations = []
        final_locked_notice = None
        final_scope_mismatch = None
        final_in_scope = True
        final_is_quiz_turn = False

        async for event_type, data in ask_agent_service.stream_ask_response(
            query=query_text,
            current_user=current_user,
            chat_history=existing_messages,
            session_language=resolved_lang,
            scope_mode=payload.scope_mode,
            selected_chapter=payload.selected_chapter,
        ):
            if event_type == "done":
                final_assistant_text = data.get("full_text", "")
                final_citations = data.get("citations", [])
                final_locked_notice = data.get("locked_chapter_notice")
                final_scope_mismatch = data.get("chapter_scope_mismatch")
                final_in_scope = bool(data.get("in_scope", True))
                final_is_quiz_turn = bool(data.get("is_quiz_turn", False))
                yield _format_sse(
                    "done",
                    {
                        **data,
                        "session_id": session_id_str,
                        "preferred_language": resolved_lang,
                    },
                )
            else:
                yield _format_sse(event_type, data)

        if final_assistant_text:
            done_time = datetime.now(timezone.utc)
            assistant_message = {
                "role": "assistant",
                "content": final_assistant_text,
                "in_scope": final_in_scope,
                "is_quiz_turn": final_is_quiz_turn,
                "citations": final_citations,
                "locked_chapter_notice": final_locked_notice,
                "chapter_scope_mismatch": final_scope_mismatch,
                "timestamp": done_time.isoformat(),
            }
            await ask_sessions_collection.update_one(
                {"_id": session_oid},
                {
                    "$push": {"messages": assistant_message},
                    "$inc": {"message_count": 1},
                    "$set": {"updated_at": done_time},
                },
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )