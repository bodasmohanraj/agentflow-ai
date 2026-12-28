from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core.config import settings
from backend.app.api import auth, agency
from backend.app.agents.llm_provider import configured_chain
from backend.app.db.session import engine
from backend.app.queue import CampaignWorker

production = settings.ENVIRONMENT.lower() == "production"


@asynccontextmanager
async def lifespan(app):
    worker = None
    if settings.WORKFLOW_WORKER_ENABLED and settings.WORKFLOW_AI_ENABLED:
        if production:
            configured_chain()
        worker = CampaignWorker()
        worker.thread.start()
    app.state.worker = worker
    try:
        yield
    finally:
        if worker:
            worker.close()


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=None if production else f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Avoid reflecting passwords, entire request bodies or client profiles.
    fields = [{"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
              for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": fields})


@app.middleware("http")
async def protect_responses(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(agency.router, prefix=settings.API_V1_STR)


@app.get("/")
def root():
    return {"message": "AgentFlow AI API Server is running", "status": "online"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            version = conn.scalar(text("SELECT version_num FROM alembic_version"))
            conn.execute(text("SELECT run_id FROM workflow_jobs LIMIT 0"))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None
    if version != "20261228_0003":
        raise HTTPException(503, "Database migration required")
    if settings.WORKFLOW_AI_ENABLED:
        worker = getattr(app.state, "worker", None)
        if not worker or not worker.thread.is_alive():
            raise HTTPException(503, "Worker unavailable")
    return {"status": "ready", "generation_enabled": settings.WORKFLOW_AI_ENABLED}
