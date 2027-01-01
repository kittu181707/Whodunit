"""Private loopback owner controls, never deployed to the model's Sprite."""

import argparse
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ops import owner
from store.repair import digest

ROOT = Path(__file__).parent / "web"
HOST = "127.0.0.1:8976"


class Decision(BaseModel):
    action: Literal["prepare", "status", "approve", "reject", "recover"]
    case: str = Field(pattern=r"^\d{8}T\d{6}Z-[a-f0-9]{4}$")
    slug: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}$")
    plan: str = ""
    confirmed: bool = False


def present(record):
    plan = record["plan"]
    return {
        "phase": record["phase"],
        "plan": digest(plan),
        **{k: plan[k] for k in ("case", "slug", "from", "to", "expires")},
        "trials": plan.get("trials", []),
        "failure": plan.get("failure"),
        "post_check": record.get("post_check"),
        "database_unchanged": record.get("database_unchanged"),
        "preserved_orders": record.get("preserved_orders"),
        "orders": plan.get("state", {}).get("orders", {}).get("count"),
        "recovery_check": record.get("recovery_check"),
    }


def create_app(org, fly, run=owner.main, *, desktop=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/assets", StaticFiles(directory=ROOT), name="assets")
    lock = threading.Lock()
    state = {"busy": False, "org": org}

    if desktop is not None:
        from ops.desktop import DEMO_ORG

        if org != DEMO_ORG:
            raise ValueError("Demo owner only")
        run = desktop.run

        @app.get("/desktop")
        def desktop_state():
            return desktop.snapshot()

        @app.post("/desktop/{choice}")
        def configure(choice: str):
            if choice in ("enable", "disable"):
                if choice == "enable" and (desktop.feed is None or desktop.error):
                    raise HTTPException(
                        409, "Refresh the owner view before enabling alerts."
                    )
                desktop.settings(choice == "enable")
            elif choice == "refresh":
                threading.Thread(target=desktop.refresh, daemon=True).start()
            elif choice == "quit":
                with lock:
                    if state["busy"] or (
                        desktop and (desktop.stop.is_set() or desktop.restoring)
                    ):
                        raise HTTPException(
                            409, "Wait for the current action to finish."
                        )
                    desktop.stop.set()
            else:
                raise HTTPException(404)
            return {"accepted": True}

    @app.middleware("http")
    async def local(request: Request, call_next):
        if (
            request.headers.get("host") != HOST
            or not request.client
            or request.client.host != "127.0.0.1"
        ):
            return JSONResponse({"detail": "Local owner only"}, 403)
        if request.method == "POST" and (
            request.headers.get("origin") != "http://" + HOST
            or request.headers.get("x-whodunit") != "owner"
        ):
            return JSONResponse({"detail": "Open the owner console"}, 403)
        result = await call_next(request)
        result.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            }
        )
        return result

    @app.get("/")
    def index():
        return FileResponse(ROOT / "index.html")

    @app.get("/static/{asset}")
    def interface(asset: str):
        if asset not in {
            "base.css",
            "schibsted-grotesk.woff2",
            "schibsted-grotesk-license.txt",
            "mark.svg",
        }:
            raise HTTPException(404)
        return FileResponse(ROOT.parents[1] / "agent/static" / asset)

    @app.get("/state")
    def status():
        with lock:
            return state.copy() | {"desktop": desktop is not None}

    @app.post("/decision", status_code=202)
    def decide(body: Decision):
        with lock:
            if state["busy"] or (
                desktop and (desktop.stop.is_set() or desktop.restoring)
            ):
                raise HTTPException(409, "Another decision is being processed.")
            record = state.get("record") or {}
            decision = body.action in ("approve", "reject", "recover")
            if decision:
                phases = (
                    {"switching", "awaiting check", "recovering"}
                    if body.action == "recover"
                    else {"pending"}
                )
                if (
                    not body.confirmed
                    or not body.plan
                    or record.get("phase") not in phases
                    or any(
                        record.get(k) != getattr(body, k)
                        for k in ("case", "slug", "plan")
                    )
                ):
                    raise HTTPException(403, "Review the exact plan before deciding.")
                if body.action == "approve" and time.time() >= record["expires"]:
                    raise HTTPException(409, "Expired proposal. Open a fresh case.")
            value = (
                body.plan if decision else body.slug if body.action == "prepare" else ""
            )
            args = SimpleNamespace(
                action=body.action,
                value=value,
                case=body.case,
                org=org,
                fly=fly,
                slug=body.slug,
            )
            state.update(
                busy=True,
                case=body.case,
                step="Reading the store journal"
                if body.action == "status"
                else "Checking the store and evidence",
                record=None,
            )

        def progress(step):
            with lock:
                state["step"] = step

        def worker():
            try:
                item = present(run(args, progress))
                if item["case"] != body.case or item["slug"] != body.slug:
                    raise ValueError("Different plan")
                with lock:
                    state.update(record=item, step="Store journal updated")
            except Exception:  # noqa: BLE001 - never forward raw remote command output
                progress(
                    "Could not confirm this operation. Read the store journal before retrying. Stale cases need a new investigation."
                )
            finally:
                with lock:
                    state["busy"] = False

        threading.Thread(target=worker, daemon=False).start()
        return {"accepted": True}

    return app


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--fly", default="flyctl")
    options = parser.parse_args()
    uvicorn.run(
        create_app(options.org, options.fly),
        host="127.0.0.1",
        port=8976,
        proxy_headers=False,
    )
