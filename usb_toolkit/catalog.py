"""Load and filter catalog.json."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "catalog.json"
TIERS = {"minimal": 1, "standard": 2, "full": 3}
SOURCE_TYPES = {"direct", "github", "scrape", "json", "fido", "manual"}


def load(path: Path = CATALOG_PATH) -> list[dict]:
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    validate(items)
    return items


def validate(items: list[dict]) -> None:
    seen = set()
    for it in items:
        for key in ("id", "name", "category", "tier", "dest", "source"):
            if key not in it:
                raise ValueError(f"catalog item {it.get('id', it)!r} missing {key!r}")
        if it["id"] in seen:
            raise ValueError(f"duplicate id {it['id']!r}")
        seen.add(it["id"])
        if it["tier"] not in TIERS:
            raise ValueError(f"{it['id']}: bad tier {it['tier']!r}")
        if it["source"].get("type") not in SOURCE_TYPES:
            raise ValueError(f"{it['id']}: bad source type")


def select(items: list[dict], profile: str | None = None, only: list[str] | None = None,
           category: list[str] | None = None, skip: list[str] | None = None) -> list[dict]:
    out = items
    if profile:
        out = [i for i in out if TIERS[i["tier"]] <= TIERS[profile]]
    if only:
        unknown = set(only) - {i["id"] for i in items}
        if unknown:
            raise ValueError(f"unknown item id(s): {', '.join(sorted(unknown))}")
        out = [i for i in items if i["id"] in only]
    if category:
        out = [i for i in out if i["category"] in category]
    if skip:
        out = [i for i in out if i["id"] not in skip]
    return out


def total_gb(items: list[dict]) -> float:
    return sum(i.get("size_gb", 0) for i in items)
