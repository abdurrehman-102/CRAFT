import asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routes.ask import router as ask_router
from app.routes.auth import router as auth_router
from app.routes.curriculum import router as curriculum_router
from app.routes.dashboard import router as dashboard_router
from app.routes.rag import router as rag_router
from app.routes.study import router as study_router
from app.services.rag_engine import rag_engine
from app.routes import workspace
from app.routes.assessments import router as assessments_router


app = FastAPI(title="CRAFT API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(curriculum_router)
app.include_router(rag_router)
app.include_router(study_router)
app.include_router(ask_router)
app.include_router(workspace.router)
app.include_router(assessments_router)

@app.get("/api/health")
async def health_check():
    return {"status": "ok", "service": "CRAFT FastAPI Backend"}


@app.on_event("startup")
async def _prewarm_rag_on_startup():
    asyncio.create_task(asyncio.to_thread(rag_engine.prewarm_study_cache))