"""Runs a saved search again. Same pattern as the Jobs scan (one background thread, progress any page can read), kept
separate because Jobs' scan island is Jobs-only.

Automatic sources (none are allowed today, see sites.py) are fetched here. Manual sources cannot be fetched: a re-search
opens a run, you open the sites and send ads with the bookmark, and press Finish."""
from __future__ import annotations

import threading
from datetime import datetime

from core.db import connect
from modules.apartments import models, sites
from modules.apartments.filters import from_dict

_lock = threading.Lock()
_state: dict = {"state": "idle"}
_thread: threading.Thread | None = None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def snapshot() -> dict:
    with _lock:
        snap = dict(_state)
        snap["sources"] = [dict(s) for s in _state.get("sources", [])]
    return snap


def is_running() -> bool:
    with _lock:
        return _state["state"] == "running"


def start(db_path: str, search_id: int, auto: list | None = None) -> bool:
    """Begin a re-search. With automatic sources a thread fetches them; without, only a manual run is opened.
    Returns False if a search is already running."""
    global _thread
    auto = sites.AUTO_SOURCES if auto is None else auto
    conn = connect(db_path)
    try:
        run_id = models.start_run(conn, search_id, "auto" if auto else "manual")
    finally:
        conn.close()
    if not auto:
        return True
    with _lock:
        if _state["state"] == "running":
            return False
        _state.clear()
        _state.update(state="running", search_id=search_id, run_id=run_id, started_at=_now(), error=None,
                      sources=[{"id": s.id, "name": s.name, "status": "pending", "count": 0, "new": 0, "error": None} for s in auto])
    _thread = threading.Thread(target=_run, args=(db_path, search_id, run_id, auto), daemon=True, name="svica-flat-search")
    _thread.start()
    return True


def _run(db_path: str, search_id: int, run_id: int, auto: list) -> None:
    conn = connect(db_path)
    per: list[dict] = []
    ok: set[str] = set()
    error = None
    try:
        search = models.get_search(conn, search_id)
        filters = from_dict(search["filters"] if search else {})
        for src in auto:
            row = {"id": src.id, "name": src.name, "status": "running", "count": 0, "new": 0, "error": None}
            _set(src.id, row)
            try:
                items = src.fetch(filters)
                new = 0
                for it in items:
                    _, is_new = models.save_apartment(conn, search_id=search_id, **it)
                    new += int(is_new)
                row.update(status="done", count=len(items), new=new)
                ok.add(src.id)
            except Exception as exc:  # noqa: BLE001 - one broken site never stops the others
                row.update(status="error", error=f"{type(exc).__name__}: {exc}"[:200])
            per.append(row)
            _set(src.id, row)
        models.finish_run(conn, run_id, ok, per)
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"[:300]
        models.finish_run(conn, run_id, None, per, error)
    finally:
        conn.close()
        with _lock:
            _state.update(state="finished", error=error, finished_at=_now())


def _set(source_id: str, row: dict) -> None:
    with _lock:
        for i, s in enumerate(_state.get("sources", [])):
            if s["id"] == source_id:
                _state["sources"][i] = dict(row)


def wait(timeout: float = 10) -> None:
    t = _thread
    if t is not None:
        t.join(timeout)


def dismiss() -> None:
    with _lock:
        if _state["state"] == "finished":
            _state.clear()
            _state["state"] = "idle"


def reset() -> None:
    wait()
    with _lock:
        _state.clear()
        _state["state"] = "idle"
