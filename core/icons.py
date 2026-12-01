"""Icons: Lucide (ISC license, see core/static/icons/LICENSE), vendored as plain SVG files so the app works offline.

Templates: {{ icon("check") }} or {{ icon("info", "s", label="More info") }}.
Sizes are tokens in style.css (--icon-s/m/l). CSS pseudo-elements use the same files through mask-image
(see `--i-*` in style.css), so there is one icon set and one source of truth.
To add an icon: copy its SVG from lucide-static into core/static/icons/<name>.svg.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from markupsafe import Markup, escape

DIR = Path(__file__).parent / "static" / "icons"
SIZES = {"s": "ico-s", "m": "ico-m", "l": "ico-l"}


@lru_cache(maxsize=None)
def _inner(name: str) -> str:
    path = DIR / f"{name}.svg"
    if not re.fullmatch(r"[a-z0-9-]+", name) or not path.exists():
        raise KeyError(f"Unknown icon '{name}': add core/static/icons/{name}.svg (from lucide-static)")
    m = re.search(r"<svg[^>]*>(.*)</svg>", path.read_text(encoding="utf-8"), re.S)
    return m.group(1).strip()


def icon(name: str, size: str = "m", label: str | None = None, cls: str = "") -> Markup:
    """Inline SVG in currentColor. Decorative (aria-hidden) unless a label is given."""
    klass = " ".join(filter(None, ["ico", SIZES[size], cls]))
    a11y = f'role="img" aria-label="{escape(label)}"' if label else 'aria-hidden="true"'
    return Markup(
        f'<svg class="{klass}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" '
        f'stroke-linejoin="round" {a11y}>{_inner(name)}</svg>'
    )
