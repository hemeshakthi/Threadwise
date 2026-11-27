import uuid
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from src.backend.config import settings
from src.backend.database import init_db
from src.backend.models.common import ErrorResponse
from src.backend.routers import health, workspaces, sources, evidence, retrieval, assistant, intelligence, temporal, graph, execution, signals, workflows, reports

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.init_storage()
    init_db()
    yield

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="Persistent, time-aware team project intelligence platform.",
        lifespan=lifespan
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        req_id = getattr(request.state, "request_id", None)
        envelope = ErrorResponse(
            error_code=f"HTTP_{exc.status_code}",
            message=str(exc.detail),
            request_id=req_id
        )
        return JSONResponse(status_code=exc.status_code, content=envelope.model_dump())

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        req_id = getattr(request.state, "request_id", None)
        envelope = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=exc.errors(),
            request_id=req_id
        )
        return JSONResponse(status_code=422, content=envelope.model_dump())

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        req_id = getattr(request.state, "request_id", None)
        envelope = ErrorResponse(
            error_code="INTERNAL_ERROR",
            message="An unexpected internal error occurred.",
            request_id=req_id
        )
        return JSONResponse(status_code=500, content=envelope.model_dump())

    # Mount API routers
    app.include_router(health.router)
    app.include_router(workspaces.router)
    app.include_router(sources.router)
    app.include_router(evidence.router)
    app.include_router(retrieval.router)
    app.include_router(assistant.router)
    app.include_router(intelligence.router)
    app.include_router(temporal.router)
    app.include_router(graph.router)
    app.include_router(execution.router)
    app.include_router(signals.router)
    app.include_router(workflows.router)
    app.include_router(reports.router)

    # Mount frontend static distribution if built
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if dist_dir.exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app

app = create_app()
