import json
import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from time import monotonic
from uuid import uuid4

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(mode=0o700, exist_ok=True)
logger = logging.getLogger("rapidflare.chat")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(RotatingFileHandler(
        LOG_DIR / "chat.jsonl", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    ))

# Each concurrent request gets its own ID, including both providers and tool threads.
request = ContextVar("request", default=None)


@contextmanager
def trace_request():
    env = dotenv_values(ROOT / ".env")
    keys = [value for name in ("GEMINI_API_KEY", "OPENAI_API_KEY")
            for value in (env.get(name), os.getenv(name)) if value]
    token = request.set((uuid4().hex, keys))
    try:
        yield
    finally:
        request.reset(token)


def log(event, **fields):
    if request.get() is None:
        return
    request_id, keys = request.get()
    line = json.dumps({"time": datetime.now(timezone.utc).isoformat(),
                       "request_id": request_id, "event": event, **fields}, ensure_ascii=False)
    for key in keys:
        line = line.replace(key, "[REDACTED]")
    logger.info(line)


@contextmanager
def trace(function, **arguments):
    start = monotonic()
    call_id = uuid4().hex[:12]
    details = {"function": function, "call_id": call_id}
    log("call", **details, arguments=arguments)
    response = {}
    try:
        yield response
    except BaseException as error:
        response["error"] = type(error).__name__
        response["status"] = getattr(error, "status_code", None)
        raise
    finally:
        log("response", **details, ms=round((monotonic() - start) * 1000), **response)
