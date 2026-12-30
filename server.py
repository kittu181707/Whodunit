"""One private owner-facing UI. The environment supplies Fly's Sprite URL authentication."""

import http.client
import json
import os
import queue
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from casebook import exclusive, execute
from engine import HOME
from scope import preflight
from sitecheck import inspect_page, target

ROOT = Path(__file__).parent / "static"
DATA = Path(os.environ.get("WHODUNIT_REVIEW", HOME))
READONLY = "WHODUNIT_REVIEW" in os.environ
ID = re.compile(r"\d{8}T\d{6}Z-[a-f0-9]{4}")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT), name="static")


@app.middleware("http")
async def private(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def board():
    return FileResponse(ROOT / "index.html")


@app.get("/api/board")
def cases():
    reports = []
    patrol = None
    running = False
    active_writer = False
    if not READONLY:
        try:
            with exclusive():
                pass
        except BlockingIOError:
            active_writer = True
    for path in sorted(DATA.glob("*/report.json"), reverse=True):
        if not ID.fullmatch(path.parent.name) or (path.parent / "invalid.txt").exists():
            continue
        case = json.loads(path.read_text(encoding="utf-8"))
        receipt = path.with_name("repair.json")
        if receipt.is_file():
            case["repair"] = json.loads(receipt.read_text(encoding="utf-8"))
        if case["stage"] not in ("Complete", "Archive pending", "Interrupted"):
            if active_writer:
                running = True
            else:
                case.update(
                    stage="Interrupted",
                    verdict="inconclusive",
                    detail="The worker stopped before publishing the result. Open a new case to retry.",
                )
                for row in case["runs"]:
                    if row["outcome"] == "running":
                        row["outcome"] = "error"
        if case["source"] == "nightly" and not patrol:
            patrol = case
        if case["opened"] and len(reports) < 50:
            reports.append(case)
    return {
        "store_url": store_url(),
        "cases": reports,
        "patrol": patrol,
        "busy": running or active_writer,
        "readonly": READONLY,
    }


class Complaint(BaseModel):
    complaint: str = Field(min_length=3, max_length=240)


@app.post("/api/cases", status_code=202)
def start(request: Request, body: Complaint):
    return launch(request, body.complaint.strip())


@app.post("/api/backup-and-check", status_code=202)
def backup_and_check(request: Request):
    return launch(request, "Back up and check now", fresh=True)


def authorize(request):
    if READONLY:
        raise HTTPException(403, "Read-only evidence copy")
    if request.headers.get("x-whodunit") != "board" or urlsplit(
        request.headers.get("origin", "")
    ).netloc != request.headers.get("host"):
        raise HTTPException(403, "Use the case board")


def store_url():
    path = HOME.parent / "store-url.txt"
    return os.environ.get(
        "WHODUNIT_STORE_URL", path.read_text().strip() if path.exists() else ""
    )


class Website(BaseModel):
    url: str = Field(max_length=512)


@app.post("/api/website")
def website(request: Request, body: Website):
    authorize(request)
    try:
        host, path = target(body.url)
        if store_url() and (host, path) == target(store_url()):
            return launch(request, "Check checkout on the connected store", fresh=True)
        return inspect_page(body.url)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except (OSError, http.client.HTTPException) as e:
        raise HTTPException(
            502, "Page unavailable from this network. No checkout was attempted."
        ) from e


def launch(request: Request, complaint: str, fresh=False):
    authorize(request)
    if len(complaint) < 3:
        raise HTTPException(422, "Enter a checkout complaint.")
    if re.search(
        r"@|\bsk-[\w-]+|\d{7,}|\b(password|secret|token)\b", complaint, re.IGNORECASE
    ):
        raise HTTPException(
            422, "Remove credentials and customer information before filing a case."
        )
    reason = preflight(complaint) if not fresh else None
    if reason:
        raise HTTPException(422, reason)
    result = queue.Queue()

    def worker():
        try:
            execute(complaint, started=result.put, fresh=fresh)
        except BlockingIOError:
            result.put(None)
        except Exception:  # noqa: BLE001 - casebook retains the failure without exposing internals
            result.put(False)

    threading.Thread(target=worker, daemon=True).start()
    token = result.get(timeout=5)
    if not token:
        raise HTTPException(
            409,
            "A checkout is already running."
            if token is None
            else "Could not start a case.",
        )
    return {"id": token}


@app.get("/evidence/{token}/{n}/{name}")
def evidence(token: str, n: int, name: str):
    if (
        not ID.fullmatch(token)
        or not 1 <= n <= 12
        or name not in ("checkout.png", "checkout.webm", "php.log")
    ):
        raise HTTPException(404)
    path = DATA / token / str(n) / name
    if not path.is_file():
        raise HTTPException(404)
    if name == "php.log":
        return FileResponse(path, media_type="text/plain", filename="php.log")
    return FileResponse(
        path, media_type="image/png" if name.endswith("png") else "video/webm"
    )
