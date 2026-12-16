import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.database.connection import init_db, SessionLocal
from app.database.seed import seed_database, seed_demo_dataset
from app.api.routes.health import router as health_router
from app.api.routes.leads import router as leads_router
from app.api.routes.follow_ups import router as follow_ups_router
from app.api.routes.campaigns import router as campaigns_router
from app.api.routes.social_posts import router as social_posts_router
from app.api.routes.transactions import router as transactions_router
from app.api.routes.assistant import router as assistant_router
from app.api.routes.resources import router as resources_router
from app.api.routes.seed_status import router as seed_router
from app.api.routes.analytics import router as analytics_router
from app.api.routes.imports import router as imports_router
from app.api.routes.datasets import router as datasets_router
from app.api.routes.eda import router as eda_router
from app.api.routes.ml_workflows import router as ml_workflows_router
from app.api.routes.auth import router as auth_router
from app.models import Lead, User
from app.services.auth import get_current_user
from app.services.lead_scoring import lead_scoring_model

logger = logging.getLogger(__name__)


def _initialize_application() -> None:
    db = SessionLocal()
    try:
        seed_database(db)
        training_result = lead_scoring_model.train(db)
        if training_result["model_ready"]:
            for lead in db.query(Lead).filter(
                Lead.status.notin_(("converted", "lost")),
                Lead.is_training_sample.is_(False),
            ).all():
                prediction = lead_scoring_model.predict(lead)
                lead.score = prediction["score"]
                lead.conversion_probability = prediction["conversion_probability"]
                lead.classification = prediction["classification"]
            db.commit()

        for (user_id,) in db.query(User.id).order_by(User.id.asc()).all():
            seed_demo_dataset(db, user_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


async def _initialize_application_in_background(app: FastAPI) -> None:
    try:
        await asyncio.to_thread(init_db)
    except Exception:
        app.state.startup_status = "failed"
        logger.exception("Application database schema initialization failed.")
        return

    app.state.startup_status = "ready"
    try:
        await asyncio.to_thread(_initialize_application)
    except Exception:
        logger.exception("Background demo seeding or model training failed.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.startup_status = "initializing"
    startup_task = asyncio.create_task(
        _initialize_application_in_background(app),
        name="initialize-application-database",
    )
    app.state.startup_task = startup_task
    # Do not join the database worker here: startup must not wait for migrations,
    # large demo imports, or model training.
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description="Backend foundation for BizzGrowth AI",
    lifespan=lifespan,
)

@app.middleware("http")
async def require_database_initialization(request: Request, call_next):
    if request.url.path == f"{settings.api_prefix}/health":
        return await call_next(request)
    startup_status = getattr(request.app.state, "startup_status", "initializing")
    if startup_status != "ready":
        detail = (
            "Application initialization failed."
            if startup_status == "failed"
            else "Application is initializing."
        )
        return JSONResponse(
            status_code=503,
            content={"detail": detail},
            headers={"Retry-After": "2"},
        )
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Conversation-ID", "X-Groq-Model", "X-Ollama-Model"],
)


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(request: Request, exc: SQLAlchemyError):
    return JSONResponse(
        status_code=500,
        content={"detail": "A database error occurred", "path": str(request.url.path)},
    )


api = APIRouter(prefix=settings.api_prefix)
api.include_router(health_router)
api.include_router(auth_router)
for protected_router in (
    analytics_router,
    imports_router,
    datasets_router,
    eda_router,
    ml_workflows_router,
    leads_router,
    follow_ups_router,
    campaigns_router,
    social_posts_router,
    transactions_router,
    assistant_router,
    resources_router,
    seed_router,
):
    api.include_router(protected_router, dependencies=[Depends(get_current_user)])
app.include_router(api)
