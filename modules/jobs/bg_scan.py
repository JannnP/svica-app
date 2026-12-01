"""Scan in a background thread, one scan at a time, with progress that any page can read.

The state lives in this process only (the app is one local server). A finished scan stays visible until the user
dismisses it, so the result is not lost when they navigate away.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime

from core.db import connect
from modules.jobs import history
from modules.jobs.scan import run_scan
from modules.jobs.sources import Source

_lock = threading.Lock()
_state: dict = {"state": "idle"}
_thread: threading.Thread | None = None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def snapshot() -> dict:
    """Copy of the current state, safe to turn into JSON."""
    with _lock:
        snap = dict(_state)
        snap["sources"] = [dict(s) for s in _state.get("sources", [])]
        snap["broken"] = list(_state.get("broken", []))
    return snap


def is_running() -> bool:
    with _lock:
        return _state["state"] == "running"


def start(db_path: str, sources: list[Source], skills: set[str], query, families: set[str] | None) -> bool:
    """Start a scan unless one is already running. Returns False when one is (the caller just shows its progress)."""
    global _thread
    auto = [s for s in sources if s.mode == "auto"]
    with _lock:
        if _state["state"] == "running":
            return False
        _state.clear()
        _state.update(
            state="running", started_at=_now(), finished_at=None, total=len(auto), done=0, current=auto[0].name if auto else None,
            new=0, ads=0, broken=[], error=None, run_id=None,
            sources=[{"id": s.id, "name": s.name, "status": "pending", "count": 0, "new": 0, "reason": None, "error": None, "backlog": 0} for s in auto],
        )
    _thread = threading.Thread(target=_run, args=(db_path, auto, skills, query, families), daemon=True, name="svica-scan")
    _thread.start()
    return True


def _entry(source_id: str) -> dict:
    return next(s for s in _state["sources"] if s["id"] == source_id)


def _run(db_path, sources, skills, query, families) -> None:
    conn = connect(db_path)  # SQLite connections stay in the thread that made them
    run_id = None
    began: dict[str, tuple[str, float]] = {}

    def on_progress(event: str, src: Source, info: dict | None) -> None:
        with _lock:
            row = _entry(src.id)
            if event == "start":
                row["status"] = "running"
                _state["current"] = src.name
            else:
                row["status"] = "error" if info["error"] else "done"
                row["count"], row["error"] = info["count"], info["error"]
                row["new"], row["reason"] = info.get("new", 0), history.short_error(info["error"])
                row["backlog"] = info.get("backlog", 0)
                _state["done"] += 1
        if event == "start":
            began[src.id] = (_now(), time.monotonic())
        else:
            started, t0 = began.get(src.id, (_now(), time.monotonic()))
            history.record_site(conn, run_id, src.id, src.name, started, round(time.monotonic() - t0, 1),
                                info["count"], info.get("new", 0), info["error"])

    try:
        run_id = history.start_run(conn)
        with _lock:
            _state["run_id"] = run_id
        report = run_scan(conn, sources, skills, query, families, progress=on_progress)
        history.finish_run(conn, run_id, report.total, report.new)
        with _lock:
            _state.update(new=report.new, ads=report.total,
                          broken=[v["name"] for v in report.per_source.values() if v["error"]])
    except Exception as exc:  # noqa: BLE001 - the island must always end, never hang on "scanning"
        msg = f"{type(exc).__name__}: {exc}"[:300]
        if run_id:
            try:
                history.finish_run(conn, run_id, 0, 0, msg)
            except Exception:  # noqa: BLE001
                pass
        with _lock:
            _state["error"] = msg
    finally:
        conn.close()
        with _lock:
            _state.update(state="finished", current=None, finished_at=_now())


def dismiss() -> None:
    """Hide the finished summary. A running scan cannot be dismissed."""
    with _lock:
        if _state["state"] == "finished":
            _state.clear()
            _state["state"] = "idle"


def wait(timeout: float = 10) -> None:
    """Block until the running scan ends (tests)."""
    t = _thread
    if t is not None:
        t.join(timeout)


def reset() -> None:
    """Forget everything (tests)."""
    wait()
    with _lock:
        _state.clear()
        _state["state"] = "idle"
