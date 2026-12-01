"""The island at the top of every page shows one background task at a time (job scan, career-page check...).

Each task module registers a snapshot and a dismiss function. The island reads the combined state from here, so it
looks the same on every page and a task keeps showing while the user moves around the app.
"""
from __future__ import annotations

from typing import Callable

_providers: dict[str, tuple[Callable[[], dict], Callable[[], None]]] = {}


def register(kind: str, snapshot: Callable[[], dict], dismiss: Callable[[], None]) -> None:
    _providers[kind] = (snapshot, dismiss)


def running_kind() -> str | None:
    """Kind of the task that is running now, or None. Only one task runs at a time."""
    for kind, (snap, _) in _providers.items():
        if snap().get("state") == "running":
            return kind
    return None


def snapshot() -> dict:
    """State of the task to show: the running one, else the most recently finished one, else idle."""
    snaps = [(kind, snap()) for kind, (snap, _) in _providers.items()]
    for kind, s in snaps:
        if s.get("state") == "running":
            return {**s, "kind": kind}
    done = [(kind, s) for kind, s in snaps if s.get("state") == "finished"]
    if done:
        kind, s = max(done, key=lambda ks: ks[1].get("finished_at") or "")
        return {**s, "kind": kind}
    return {"state": "idle", "kind": None}


def dismiss() -> None:
    for _, d in _providers.values():
        d()
