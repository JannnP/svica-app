"""Module registry: every feature lives in modules/<name>/ and exposes MODULE."""
from __future__ import annotations

import importlib
import pkgutil
import sqlite3
from dataclasses import dataclass
from typing import Callable, Optional

from flask import Blueprint


@dataclass
class Module:
    id: str
    name: str
    colour: str
    order: int
    blueprint: Optional[Blueprint] = None
    init_db: Optional[Callable[[sqlite3.Connection], None]] = None
    enabled: bool = True
    soon: bool = False  # shown greyed out in the menu, "coming soon"
    description: str = ""
    # Optional: returns this module's data for the Home page (core/templates/home.html renders it)
    home_summary: Optional[Callable[[sqlite3.Connection], dict]] = None

    @property
    def url(self) -> str:
        return f"/{self.id.replace('_', '-')}"


def discover_modules() -> list[Module]:
    """Import every package under modules/ and collect its MODULE object."""
    import modules

    found: list[Module] = []
    for info in pkgutil.iter_modules(modules.__path__):
        if not info.ispkg:
            continue
        pkg = importlib.import_module(f"modules.{info.name}")
        mod = getattr(pkg, "MODULE", None)
        if isinstance(mod, Module):
            found.append(mod)
    return sorted(found, key=lambda m: m.order)
