"""Career-page check in a background thread, with progress the island shows on every page.

Same idea as modules/jobs/bg_scan.py: one task at a time, state in this process, a finished result stays until dismissed.
"""
from __future__ import annotations

import threading
from datetime import datetime

from core.db import connect
from modules.hidden_jobs.checker import PAUSE, check_careers, checkable

_lock = threading.Lock()
_state: dict = {"state": "idle"}
_thread: threading.Thread | None = None

NOTES = {"baseline": "starting point saved", "changed": "changed", "unchanged": "no change"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def snapshot() -> dict:
    with _lock:
        snap = dict(_state)
        snap["sources"] = [dict(s) for s in _state.get("sources", [])]
        for k in ("changed", "broken", "baseline", "unchanged"):
            snap[k] = list(_state.get(k, []))
    return snap


def is_running() -> bool:
    with _lock:
        return _state["state"] == "running"


def start(db_path: str, employers: list[dict], page_url: str, pause: float = PAUSE) -> bool:
    """Start a check unless one is running. Returns False when one is."""
    global _thread
    todo = checkable(employers)
    with _lock:
        if _state["state"] == "running":
            return False
        _state.clear()
        _state.update(
            state="running", started_at=_now(), finished_at=None, total=len(todo), done=0, current=todo[0]["name"] if todo else None,
            checked=0, changed=[], broken=[], baseline=[], unchanged=[], error=None, page_url=page_url,
            sources=[{"id": e["id"], "name": e["name"], "status": "pending", "note": None, "flag": None, "plus": 0} for e in todo],
        )
    _thread = threading.Thread(target=_run, args=(db_path, todo, pause), daemon=True, name="svica-career-check")
    _thread.start()
    return True


def _run(db_path, employers, pause) -> None:
    conn = connect(db_path)   # SQLite connections stay in the thread that made them

    def on_progress(event: str, e: dict, info: dict | None) -> None:
        plus = 0
        if event == "done":
            r = conn.execute("SELECT changes FROM hj_checks WHERE employer_id=?", (e["id"],)).fetchone()
            plus = r["changes"] if r else 0
        with _lock:
            row = next(s for s in _state["sources"] if s["id"] == e["id"])
            if event == "start":
                row["status"] = "running"
                _state["current"] = e["name"]
            else:
                outcome = info["outcome"]
                row["status"] = "error" if outcome == "broken" else "done"
                row["flag"], row["plus"] = outcome, plus
                row["note"] = (info["error"] or "did not open") if outcome == "broken" else NOTES[outcome]
                _state["done"] += 1

    try:
        res = check_careers(conn, employers, pause=pause, progress=on_progress)
        with _lock:
            _state.update(checked=res["checked"], changed=res["changed"], broken=res["broken"],
                          baseline=res["baseline"], unchanged=res["unchanged"])
    except Exception as exc:  # noqa: BLE001 - the island must always end, never hang on "checking"
        with _lock:
            _state["error"] = f"{type(exc).__name__}: {exc}"[:300]
    finally:
        conn.close()
        with _lock:
            _state.update(state="finished", current=None, finished_at=_now())


def dismiss() -> None:
    with _lock:
        if _state["state"] == "finished":
            _state.clear()
            _state["state"] = "idle"


def wait(timeout: float = 10) -> None:
    t = _thread
    if t is not None:
        t.join(timeout)


def reset() -> None:
    wait()
    with _lock:
        _state.clear()
        _state["state"] = "idle"
