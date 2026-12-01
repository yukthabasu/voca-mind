import time
import asyncio
from contextlib import suppress
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.api import api_router
from app.config import settings
from app.logger import logger

from app.knowledge.client_manager import close_local_qdrant_client
from app.knowledge.operation_executor import (
    run_knowledge_operation,
    shutdown_knowledge_executor,
)
from app.services.orchestrator_factory import reset_orchestrator_factory_cache
from app.services.appointment_expiration import (
    appointment_expiration_worker,
)
from app.services.push_worker import push_delivery_worker



@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application resources."""
    logger.info("Voca-Mind backend starting.")

    expiration_task = asyncio.create_task(
        appointment_expiration_worker(),
        name="appointment-expiration",
    )
    push_task = asyncio.create_task(push_delivery_worker())

    try:
        yield
    finally:
        push_task.cancel()
        with suppress(asyncio.CancelledError):
            await push_task
        expiration_task.cancel()

        with suppress(asyncio.CancelledError):
            await expiration_task

        reset_orchestrator_factory_cache()
        try:
            await run_knowledge_operation(close_local_qdrant_client)
        finally:
            shutdown_knowledge_executor()
        logger.info("Voca-Mind backend resources released.")


app = FastAPI(
    lifespan=lifespan,
    title="Voca Mind API",
    description="Voice-based AI Emotional-Support Companion Backend API",
    version="0.1.0",
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
)

from app.middleware.api_security import ApiSecurityMiddleware

app.add_middleware(ApiSecurityMiddleware)


# Include master API router under /api/v1
app.include_router(api_router, prefix="/api/v1")


@app.middleware("http")
async def log_requests_middleware(request: Request, call_next):
    """Middleware for structured operational logging (path, method, duration, status).
    
    NEVER logs request payload body, message content, auth tokens, or credentials.
    """
    start_time = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start_time) * 1000

    # Operational log entry
    logger.info(
        f"HTTP {request.method} {request.url.path} - "
        f"Status: {response.status_code} - Duration: {duration_ms:.2f}ms"
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Custom validation error handler returning clean JSON responses."""
    logger.warning(f"Validation error on {request.method} {request.url.path}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Invalid request payload or parameters.",
                "details": [
                {
                    "loc": error["loc"],
                    "type": error["type"],
                    "msg": "Invalid request value",
                }
                for error in exc.errors()
            ],
            }
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global unhandled exception handler that prevents stack trace leaks."""
    logger.error(f"Unhandled request exception: {type(exc).__name__}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please try again later.",
            }
        },
    )
