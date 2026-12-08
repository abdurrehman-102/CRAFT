from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.services.orchestrator_service import orchestrator_service

try:
    from app.routes.auth import get_current_user
except ImportError:
    from app.auth import get_current_user  # type: ignore

router = APIRouter(tags=["Workspace & Multi-Agent Orchestrator"])


class OrchestrateRequest(BaseModel):
    action: str = Field(default="run_and_analyze", max_length=40)
    code: str = Field(default="")
    stdin: str = Field(default="")
    query: str = Field(default="", max_length=2000)
    chapter_index: int | None = Field(default=None, ge=1, le=17)
    task_context: dict[str, Any] | None = Field(default=None)
    exclude_titles: list[str] = Field(default_factory=list)
    mode: str = Field(default="sandbox", max_length=32)
    sandbox_session_id: str | None = Field(default=None, max_length=64)
    sandbox_goal: str = Field(default="", max_length=500)


class PracticeTaskRequest(BaseModel):
    chapter_index: int | None = Field(default=None, ge=1, le=17)
    exclude_titles: list[str] = Field(default_factory=list)


@router.get("/api/workspace/context")
async def get_workspace_context(current_user: dict = Depends(get_current_user)):
    return await orchestrator_service.get_user_workspace_summary(current_user)


@router.post("/api/orchestrate")
async def central_orchestrate(
    payload: OrchestrateRequest,
    current_user: dict = Depends(get_current_user),
):
    try:
        return await orchestrator_service.dispatch(
            current_user=current_user,
            action=payload.action,
            code=payload.code,
            stdin_data=payload.stdin,
            query=payload.query,
            chapter_index=payload.chapter_index,
            task_context=payload.task_context,
            exclude_titles=payload.exclude_titles,
            workspace_mode=payload.mode,
            sandbox_session_id=payload.sandbox_session_id,
            sandbox_goal=payload.sandbox_goal,
        )
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except RuntimeError as run_err:
        raise HTTPException(status_code=503, detail=str(run_err))


@router.post("/api/workspace/run")
async def run_and_analyze_code(
    payload: OrchestrateRequest,
    current_user: dict = Depends(get_current_user),
):
    try:
        return await orchestrator_service.dispatch(
            current_user=current_user,
            action="run_and_analyze",
            code=payload.code,
            stdin_data=payload.stdin,
            query=payload.query,
            chapter_index=payload.chapter_index,
            task_context=payload.task_context,
            exclude_titles=payload.exclude_titles,
            workspace_mode=payload.mode,
            sandbox_session_id=payload.sandbox_session_id,
            sandbox_goal=payload.sandbox_goal,
        )
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except RuntimeError as run_err:
        raise HTTPException(status_code=503, detail=str(run_err))


@router.post("/api/workspace/practice-task")
async def request_practice_task(
    payload: PracticeTaskRequest,
    current_user: dict = Depends(get_current_user),
):
    try:
        return await orchestrator_service.dispatch(
            current_user=current_user,
            action="practice_task",
            chapter_index=payload.chapter_index,
            exclude_titles=payload.exclude_titles,
            workspace_mode="challenge",
        )
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except RuntimeError as run_err:
        raise HTTPException(status_code=503, detail=str(run_err))