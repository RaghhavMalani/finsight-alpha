"""Read the two existing captures. Raw returns stay outside the repository and are never written out."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import numpy as np

from src.dynamics_d05.data import LOCAL_SOURCES, SOURCES, _french_rows, data_root
from src.licensing.registry import publication_license

from . import spec


@dataclass(frozen=True)
class Panel:
    dates: np.ndarray  # YYYY-MM-DD strings
    market: np.ndarray  # log total return
    industries: np.ndarray  # (sessions, 10) log total returns
    provenance: dict[str, Any]


def _read(key: str) -> tuple[bytes, dict[str, Any]]:
    local = key in LOCAL_SOURCES
    source = (LOCAL_SOURCES if local else SOURCES)[key]
    licence = publication_license(source.dataset_key)
    if licence["status"] != "ACTIVE" or "publish_derived" not in licence["permitted_uses"]:
        raise PermissionError(f"{source.dataset_key} has no publication licence")
    raw = (data_root() / ("local-only/french" if local else "published") / source.name).read_bytes()
    return raw, {"dataset_key": source.dataset_key, "url": source.url, "sha256": sha256(raw).hexdigest(),
                 "attribution": licence["attribution"]}


def load_panel() -> Panel:
    raw_m, prov_m = _read("ff3")
    raw_i, prov_i = _read("ind10")
    market = dict(_french_rows(raw_m, None, ("Mkt-RF", "RF")))
    columns = [dict(_french_rows(raw_i, spec.SECTION, (c,))) for c in spec.INDUSTRIES]
    days = sorted(d for d in set(market).intersection(*columns) if d >= spec.WINDOW_START)
    dropped = sum(d >= spec.WINDOW_START for d in set(market).union(*columns)) - len(days)
    m = np.log1p(np.array([market[d] for d in days]))
    x = np.log1p(np.array([[c[d] for c in columns] for d in days]))
    if not (np.isfinite(m).all() and np.isfinite(x).all()):
        raise ValueError("a captured return is missing")
    return Panel(np.array(days), m, x, {"sources": [prov_m, prov_i], "sessions": len(days), "first": days[0],
                                        "last": days[-1], "sessions_dropped_as_unmatched": int(dropped)})
