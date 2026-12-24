import logging
from pathlib import Path
from fastapi.staticfiles import StaticFiles
import sqlite3
import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from starlette.exceptions import HTTPException
from pydantic import BaseModel
from . import actors, config, demo, dispatch, orders, payments, support, tracking, worker
from .db import init, transaction


@asynccontextmanager
async def lifespan(app):
    config.validate()
    init()
    stop = threading.Event()
    thread = threading.Thread(target=worker.run, args=(stop,), name="dispatch", daemon=True)
    app.state.worker = thread
    if config.RUN_WORKER:
        thread.start()
    walkthroughs = threading.Thread(target=demo.run, args=(stop,), name="demo", daemon=True)
    if config.EVAL:
        walkthroughs.start()
    try:
        yield
    finally:
        stop.set()
        if walkthroughs.is_alive():
            walkthroughs.join(timeout=5)
        if thread.is_alive():
            thread.join(timeout=6)


class ErrorInfo(BaseModel):
    code: str
    message: str


class ErrorBody(BaseModel):
    error: ErrorInfo


app = FastAPI(title="Tomato Dispatch", version="1.0.0", lifespan=lifespan,
              description="One-city delivery. All amounts use integer paise. "
                          "Use the Authorization button for JWTs. See README for the payment signer.",
              responses={i: {"model": ErrorBody} for i in (401,403,404,409,422,429,503)})


def error(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    return error(exc.status_code, "http_error", str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation(request: Request, exc: RequestValidationError):
    issue = exc.errors()[0]
    path = ".".join(str(x) for x in issue["loc"])
    return error(422, "invalid_input", f"{path} - {issue['msg']}")


@app.exception_handler(sqlite3.OperationalError)
async def db_error(request: Request, exc):
    logging.exception("Database operation failed")
    return error(503, "db_unavailable", "Database unavailable. Please retry")


@app.exception_handler(Exception)
async def unexpected(request: Request, exc):
    logging.exception("Unhandled API error")
    return error(500, "internal_error", "Unexpected server error")


WEB = Path(__file__).with_name("web")
app.mount("/ui", StaticFiles(directory=WEB), name="web")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health(request: Request):
    with transaction() as db:
        db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone()
    state = "embedded" if config.RUN_WORKER else "external"
    if config.RUN_WORKER and not request.app.state.worker.is_alive():
        return error(503, "worker_down", "Dispatch worker stopped")
    return {"ok": True, "worker": state}


for module in (actors, orders, payments, dispatch, tracking, support, demo):
    app.include_router(module.router)
