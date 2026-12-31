"""One private owner-facing UI. The environment supplies Fly's Sprite URL authentication."""

import http.client
import io
import json
import os
import queue
import re
import threading
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from casebook import attempt_budget, execute, writing
from companion import PRIVATE, health, remember
from detective import MAX_ATTEMPTS
from engine import HOME
from planner import Planner
from scope import preflight
from sitecheck import inspect_page, target
from snapshots import request_mismatch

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


@app.get("/wordpress/whodunit.zip")
def extension():
    file = ROOT.parent / "wordpress" / "whodunit" / "whodunit.php"
    if not file.is_file():
        raise HTTPException(404)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(file, "whodunit/whodunit.php")
    return Response(
        output.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=whodunit.zip"},
    )


@app.get("/api/board")
def board_snapshot(include: str | None = None):
    return cases(include=include)


def cases(*, full=False, include=None):
    timeline = []
    reports = []
    patrol = None
    running = False
    active_writer = not READONLY and writing()
    for path in sorted(DATA.glob("*/report.json"), reverse=True):
        if not ID.fullmatch(path.parent.name) or (path.parent / "invalid.txt").exists():
            continue
        case = json.loads(path.read_text(encoding="utf-8"))
        # Re-evaluate old claims for display without rewriting archived evidence.
        if case.get("verdict") == "solved" and (reason := request_mismatch(case)):
            case.update(
                verdict="inconclusive", detail=reason, validated_alternatives=[]
            )
            for card in case["cards"]:
                card["status"] = "unproven"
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
        if not case.get("scenario_origin"):
            timeline.append(case)
        if case["source"] == "nightly" and not patrol:
            patrol = case
        if full or (case["opened"] and len(reports) < 50) or case["id"] == include:
            reports.append(case)
    return {
        "health": health(timeline),
        "conversation": not READONLY,
        "attempt_budget": attempt_budget(),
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


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=240)


@app.get("/api/discussion/{token}")
def discussion(token: str):
    if not ID.fullmatch(token) or READONLY:
        raise HTTPException(404)
    path = DATA / token / "discussion.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


@app.post("/api/discussion/{token}")
def ask(token: str, request: Request, body: Question):
    authorize(request)
    if not ID.fullmatch(token):
        raise HTTPException(404)
    snapshot = cases(full=True)
    by_id = {c["id"]: c for c in [*snapshot["cases"], snapshot["patrol"]] if c}
    if token not in by_id:
        raise HTTPException(404)
    try:
        return remember(
            DATA,
            by_id[token],
            [
                by_id[i]
                for i in sorted(by_id, reverse=True)
                if by_id[i].get("scenario_origin")
                == by_id[token].get("scenario_origin")
            ],
            body.text,
            Planner,
            status=None if by_id[token].get("scenario_origin") else snapshot["health"],
        )
    except ValueError as exc:
        raise HTTPException(
            422, "Remove private data and ask a case question."
        ) from exc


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
    if PRIVATE.search(complaint):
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
        or not 1 <= n <= MAX_ATTEMPTS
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
