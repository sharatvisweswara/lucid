"""Error handling — every failure renders as JSON ``{"error": {"code", "message"}}``."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

log = logging.getLogger(__name__)


class APIError(Exception):
    """An error to surface to the client with a stable code and HTTP status."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        """Create an API error carrying a machine-readable code and HTTP status."""
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _error_body(code: str, message: str) -> dict:
    """Build the canonical error envelope."""
    return {"error": {"code": code, "message": message}}


def register_error_handlers(app: FastAPI) -> None:
    """Attach handlers so all errors return the JSON error envelope, never HTML."""
    from lucid.ingest.policy import ProcessingPolicyError
    from lucid.schedules.profiles import ScheduleExecutionError

    @app.exception_handler(ScheduleExecutionError)
    async def _handle_scheduled_chat(_request: Request, exc: ScheduleExecutionError):
        message = (
            "Continue this scheduled conversation using the durable chat turns endpoint."
            if exc.code == "use_scheduled_conversation_turns"
            else "This scheduled conversation cannot access its saved evidence or model."
        )
        return JSONResponse(status_code=409, content=_error_body(exc.code, message))

    @app.exception_handler(ProcessingPolicyError)
    async def _handle_processing_policy(_request: Request, exc: ProcessingPolicyError):
        return JSONResponse(
            status_code=409,
            content=_error_body("local_model_required", str(exc)),
        )

    @app.exception_handler(APIError)
    async def _handle_api_error(_request: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.code, exc.message),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(code, str(exc.detail)),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_error_body(
                "validation_error",
                "; ".join(
                    f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors()
                ),
            ),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error in API request")
        return JSONResponse(
            status_code=500,
            content=_error_body("internal_error", "An unexpected error occurred."),
        )
