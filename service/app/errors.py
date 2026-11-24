"""The one error handler. Every 4xx and 5xx body is {"error": message}. Shared by every agent."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import agent


log = logging.getLogger("uvicorn.error")


def error_body(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def on_error(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, StarletteHTTPException):
        return error_body(exc.status_code, str(exc.detail))
    if isinstance(exc, RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        msg = first.get("msg", "invalid request")
        return error_body(422, f"{where}: {msg}" if where else msg)
    for kind, code in agent.ERRORS.items():          # the agent's own errors, such as a file of a newer version
        if isinstance(exc, kind):
            log.error("%s on %s %s: %s", type(exc).__name__, request.method, request.url.path, exc)
            return error_body(code, str(exc))
    status = getattr(exc, "public_status", None)       # an error that carries a message and status for the owner
    if isinstance(status, int):
        log.error("%s on %s %s: %s", type(exc).__name__, request.method, request.url.path, exc)
        return error_body(status, str(exc))
    log.error("unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path, exc_info=exc)
    return error_body(500, "Something went wrong on the server. Try again.")


def install(app: FastAPI) -> None:
    for kind in (Exception, StarletteHTTPException, RequestValidationError):
        app.add_exception_handler(kind, on_error)
