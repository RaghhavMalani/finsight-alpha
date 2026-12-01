"""D0.5 inputs: licensed published proxies (sealed by hash) and a LOCAL-ONLY yfinance replication set.

Repo rule: licence unclear -> local-only with a visible badge; never into published artifacts.
Raw source bytes are never committed. They live under the user data dir; the committed
manifest carries only URLs, clocks, hashes, session counts and first/last session dates.
"""

from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from src.data.license_policy import derived_publication_license
from src.data_organ.adapters import capture as organ_capture
from src.data_organ.contracts import validate_observation
from src.truth.contracts import canonical_hash

from . import spec

ROOT = Path(__file__).resolve().parents[2]
FREEZE_DIR = ROOT / "eval/dynamics_d05"
MANIFEST_PATH = FREEZE_DIR / "input-manifest.json"
MANIFEST_SCHEMA = "dynamics-d05-input-manifest/1"
LOCAL_ONLY_BADGE = "LOCAL-ONLY: Yahoo Finance via yfinance, licence unclear; never published or committed"
FRENCH_LOCAL_BADGE = ("LOCAL-ONLY: Kenneth R. French Data Library (dataset key not registered), licence unverified; "
                      "never published or committed")
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FRENCH_TERMS = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html"
FORBIDDEN_SOURCE_MARKERS = ("yfinance", "yahoo", "finance.yahoo")


class InputPolicyError(ValueError):
    """A published input would violate the licence or point-in-time rules."""


@dataclass(frozen=True)
class SourceFile:
    name: str
    url: str
    dataset_key: str


# Published sources: licence keys registered in src/data/license_policy.py PUBLIC_RESEARCH_SOURCES.
SOURCES = {
    "ff3": SourceFile("french-ff3-daily.zip", FRENCH + "F-F_Research_Data_Factors_daily_CSV.zip", "ken-french:daily-factors"),
    "iima": SourceFile(
        "iima-daily.csv",
        "https://faculty.iima.ac.in/iffm/Indian-Fama-French-Momentum/DATA/2025-12_FourFactors_and_Market_Returns_Daily_SurvivorshipBiasAdjusted.csv",
        "iima:daily-factors",
    ),
}
# Same Data Library, but these dataset keys are NOT registered: licence unclear -> LOCAL-ONLY.
LOCAL_SOURCES = {
    "me": SourceFile("french-me-daily.zip", FRENCH + "Portfolios_Formed_on_ME_daily_CSV.zip", "ken-french:size-portfolios-daily"),
    "ind10": SourceFile("french-ind10-daily.zip", FRENCH + "10_Industry_Portfolios_daily_CSV.zip", "ken-french:industry10-daily"),
}


@dataclass(frozen=True)
class PublishedSeries:
    series_id: str
    label: str
    proxy_for: str
    source: str
    section: str | None
    columns: tuple[str, ...]  # summed, in percent: total return = sum of columns
    definition: str


PUBLISHED = {
    "us_market": PublishedSeries(
        "us_market", "US market factor (French), SPY proxy", "SPY", "ff3", None, ("Mkt-RF", "RF"),
        "CRSP value-weighted US market total return = (Mkt-RF) + RF; not the ETF",
    ),
    "in_market": PublishedSeries(
        "in_market", "India market factor (IIMA), NIFTY 50 proxy", "NIFTY 50",
        "iima", None, ("MF", "RF"),
        "IIMA survivorship-bias-adjusted Indian market return = MF (Rm-Rf) + RF; not the NIFTY 50 index",
    ),
}
LOCAL_FRENCH = {
    "local:fr_hitec": PublishedSeries(
        "local:fr_hitec", "US business-equipment industry portfolio (French 10-industry HiTec, VW), QQQ proxy", "QQQ",
        "ind10", "Average Value Weighted Returns -- Daily", ("HiTec",),
        "Value-weighted HiTec industry portfolio return; not the Nasdaq-100 or the ETF",
    ),
    "local:fr_small": PublishedSeries(
        "local:fr_small", "US small-cap portfolio (French ME Lo 30, VW), IWM proxy", "IWM",
        "me", "Average Value Weighted Returns -- Daily", ("Lo 30",),
        "Value-weighted bottom-30% (NYSE breakpoints) size portfolio return; not the Russell 2000 or the ETF",
    ),
}
DROPPED = [
    {"series_id": "us_hitec", "proxy_for": "QQQ", "moved_to": "local:fr_hitec",
     "reason": "ken-french:industry10-daily is not registered in src/data/license_policy.py; licence unclear -> local-only"},
    {"series_id": "us_small", "proxy_for": "IWM", "moved_to": "local:fr_small",
     "reason": "ken-french:size-portfolios-daily is not registered in src/data/license_policy.py; licence unclear -> local-only"},
]
LOCAL_ONLY_TICKERS = {"local:yf_spy": "SPY", "local:yf_qqq": "QQQ", "local:yf_iwm": "IWM", "local:yf_nsei": "^NSEI"}


def licence_for(source: str) -> dict[str, Any]:
    if source in LOCAL_SOURCES:
        return {"status": "UNVERIFIED", "permitted_uses": [], "dataset_key": LOCAL_SOURCES[source].dataset_key,
                "reason": "Not registered in PUBLIC_RESEARCH_SOURCES; owner confirmation of Data Library terms pending"}
    return derived_publication_license(SOURCES[source].dataset_key, None)


def data_root() -> Path:
    explicit = os.getenv("FINSIGHT_D05_DIR")
    root = Path(explicit).expanduser() if explicit else Path.home() / ".finsight-forge" / "dynamics-d05"
    root = root.resolve()
    if root == ROOT or ROOT in root.parents:
        raise InputPolicyError("D0.5 source bytes must live outside the repository")
    return root


def refuse_forbidden(record: dict[str, Any]) -> None:
    text = json.dumps(record, sort_keys=True, default=str).lower()
    if any(marker in text for marker in FORBIDDEN_SOURCE_MARKERS) or record.get("local_only"):
        raise InputPolicyError("Published D0.5 inputs refuse yfinance / LOCAL-ONLY data")
    licence = record.get("licence") or {}
    if licence.get("status") != "ACTIVE" or "publish_derived" not in licence.get("permitted_uses", []):
        raise InputPolicyError("Published D0.5 inputs need an ACTIVE publish_derived licence")


# ----------------------------------------------------------------------------- parsing

def _french_rows(raw: bytes, section: str | None, columns: Iterable[str]) -> list[tuple[str, float]]:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = [m for m in archive.infolist() if m.filename.lower().endswith((".csv", ".txt"))]
        if len(members) != 1:
            raise InputPolicyError("Ambiguous French archive")
        text = archive.read(members[0]).decode("utf-8-sig")
    lines = text.splitlines()
    start = 0
    if section is not None:
        hits = [i for i, line in enumerate(lines) if line.strip() == section]
        if len(hits) != 1:
            raise InputPolicyError("French section not found exactly once: " + section)
        start = hits[0] + 1
    header = None
    out: list[tuple[str, float]] = []
    for fields in csv.reader(lines[start:]):
        fields = [f.strip() for f in fields]
        if header is None:
            if fields and not fields[0] and len(fields) > 1:
                header = fields[1:]
                index = [header.index(c) for c in columns]
            continue
        if not fields or not fields[0].isdigit():
            break  # next section, blank line or copyright
        if len(fields[0]) != 8:
            continue
        values = [float(fields[1 + i]) for i in index]
        if any(v in (-99.99, -999.0) for v in values):
            raise InputPolicyError("French missing-value sentinel in a selected column")
        day = fields[0]
        out.append((f"{day[:4]}-{day[4:6]}-{day[6:]}", sum(values) / 100.0))
    if header is None or not out:
        raise InputPolicyError("No French daily rows parsed")
    return out


def _iima_rows(raw: bytes, columns: Iterable[str]) -> list[tuple[str, float]]:
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if reader.fieldnames != ["Date", "SMB", "HML", "WML", "MF", "RF"]:
        raise InputPolicyError("Unknown IIMA schema")
    out = []
    for row in reader:
        values = [row[c] for c in columns]
        if any(v in ("", "NA") for v in values):
            continue  # IIMA leaves RF missing on its first row; such rows are not admitted
        out.append((row["Date"], sum(float(v) for v in values) / 100.0))
    return out


def parse_series(series: PublishedSeries, raw: bytes) -> list[tuple[str, float]]:
    rows = _iima_rows(raw, series.columns) if series.source == "iima" else _french_rows(raw, series.section, series.columns)
    rows = [r for r in rows if r[0] >= spec.WINDOW_START]
    dates = [d for d, _ in rows]
    if dates != sorted(set(dates)):
        raise InputPolicyError("Sessions must be strictly increasing and unique")
    if any(not np.isfinite(v) or v <= -1 for _, v in rows):
        raise InputPolicyError("Invalid simple return")
    return rows


# ----------------------------------------------------------------------------- capture + seal

def _fetch_into(directory: Path, sources: dict[str, SourceFile]) -> dict[str, dict[str, Any]]:
    import requests

    directory.mkdir(parents=True, exist_ok=True)
    metas = {}
    for key, source in sources.items():
        response = requests.get(source.url, timeout=(10, 60))
        if response.status_code != 200 or len(response.content) > 32 * 1024 * 1024:
            raise InputPolicyError(f"Source unavailable or oversized: {key}")
        clock = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        digest = sha256(response.content).hexdigest()
        (directory / source.name).write_bytes(response.content)
        meta = {"source_url": source.url, "captured_at": clock, "sha256": digest, "bytes": len(response.content)}
        (directory / (source.name + ".meta.json")).write_text(json.dumps(meta, sort_keys=True, indent=2), encoding="utf-8")
        metas[key] = meta
    return metas


def capture_published(root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Network fetch of the licensed (published) source files into the user data dir (not the repo)."""
    return _fetch_into((root or data_root()) / "published", SOURCES)


def _read_capture(root: Path, source_key: str) -> tuple[bytes, dict[str, Any]]:
    local = source_key in LOCAL_SOURCES
    source = (LOCAL_SOURCES if local else SOURCES)[source_key]
    directory = root / ("local-only/french" if local else "published")
    raw = (directory / source.name).read_bytes()
    meta = json.loads((directory / (source.name + ".meta.json")).read_text(encoding="utf-8"))
    if meta["sha256"] != sha256(raw).hexdigest() or meta["source_url"] != source.url:
        raise InputPolicyError("Capture bytes or URL changed: " + source_key)
    return raw, meta


def _observations(series: PublishedSeries, rows, meta, capture) -> list[dict[str, Any]]:
    # Existing Data Organ PIT helper: observed_at <= available_at <= captured_at, CAPTURE_ONLY.
    return [
        validate_observation(
            {"asset": series.series_id, "field": "total_return", "value": value,
             "observed_at": day + "T00:00:00Z", "available_at": meta["captured_at"]},
            capture,
        )
        for day, value in rows
    ]


def _organ_capture(source_key: str, raw: bytes, meta: dict[str, Any]):
    source = SOURCES[source_key]
    return organ_capture(
        source.dataset_key, source.url, raw, meta["captured_at"],
        schema={"total_return": "float"}, quality="CAPTURE_ONLY",
        definition="daily total return, proportional; research portfolio, not a ticker",
        licence=licence_for(source_key),
    )


def series_hash(rows: list[tuple[str, float]]) -> str:
    return canonical_hash([[d, round(v, 12)] for d, v in rows])


def build_manifest(root: Path | None = None) -> dict[str, Any]:
    root = root or data_root()
    published = []
    for series in PUBLISHED.values():
        raw, meta = _read_capture(root, series.source)
        capture = _organ_capture(series.source, raw, meta)
        rows = parse_series(series, raw)
        observations = _observations(series, rows, meta, capture)
        record = {
            "series_id": series.series_id,
            "label": series.label,
            "proxy_for": series.proxy_for,
            "proxy_note": "Labelled proxy; never called the ETF/index",
            "definition": series.definition,
            "dataset_key": SOURCES[series.source].dataset_key,
            "source_url": SOURCES[series.source].url,
            "section": series.section,
            "columns": list(series.columns),
            "licence": capture.licence,
            "capture_sha256": meta["sha256"],
            "captured_at": meta["captured_at"],
            "clock_quality": capture.clock_quality,
            "available_at_rule": "every observation available_at = captured_at (CAPTURE_ONLY; revised research vintage, no backdating)",
            "window_start": spec.WINDOW_START,
            "first_session": rows[0][0],
            "last_session": rows[-1][0],
            "n_sessions": len(rows),
            "n_observations_validated": len(observations),
            "series_sha256": series_hash(rows),
            "local_only": False,
        }
        refuse_forbidden(record)
        published.append(record)
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "version": spec.VERSION,
        "published": published,
        "dropped": DROPPED,
        "raw_bytes": "NOT_COMMITTED: user data dir only (FINSIGHT_D05_DIR or ~/.finsight-forge/dynamics-d05/published)",
        "statistics": "NONE: no return moments, volatility or target statistics computed at sealing",
        "local_only": {
            "badge": LOCAL_ONLY_BADGE,
            "french_badge": FRENCH_LOCAL_BADGE,
            "tickers": LOCAL_ONLY_TICKERS,
            "french_proxies": {k: {"label": v.label, "dataset_key": LOCAL_SOURCES[v.source].dataset_key}
                               for k, v in LOCAL_FRENCH.items()},
            "provider": "src.data.providers.yfinance_provider (Yahoo Finance); French Data Library (unregistered keys)",
            "stored_under": "FINSIGHT_D05_DIR or ~/.finsight-forge/dynamics-d05/local-only",
            "committed": False,
            "use": "replication of the published decision labels only; results never published",
        },
    }
    manifest["manifest_sha256"] = canonical_hash({k: v for k, v in manifest.items() if k != "manifest_sha256"})
    return manifest


def verify_manifest(manifest: dict[str, Any]) -> None:
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise InputPolicyError("Unknown D0.5 input manifest schema")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if canonical_hash(body) != manifest.get("manifest_sha256"):
        raise InputPolicyError("Input manifest hash mismatch")
    for record in manifest["published"]:
        refuse_forbidden(record)


def load_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    verify_manifest(manifest)
    return manifest


@dataclass
class ReturnSeries:
    series_id: str
    label: str
    dates: list[str]
    simple_returns: np.ndarray
    available_at: str
    local_only: bool = False
    badge: str | None = None
    provenance: dict[str, Any] = field(default_factory=dict)

    @property
    def log_returns(self) -> np.ndarray:
        return np.log1p(self.simple_returns)


def load_published(series_id: str, manifest: dict[str, Any] | None = None, root: Path | None = None) -> ReturnSeries:
    manifest = manifest or load_manifest()
    verify_manifest(manifest)
    record = next(r for r in manifest["published"] if r["series_id"] == series_id)
    series = PUBLISHED[series_id]
    raw, meta = _read_capture(root or data_root(), series.source)
    if meta["sha256"] != record["capture_sha256"]:
        raise InputPolicyError("Capture differs from the sealed manifest: " + series_id)
    rows = parse_series(series, raw)
    if series_hash(rows) != record["series_sha256"] or len(rows) != record["n_sessions"]:
        raise InputPolicyError("Parsed series differs from the sealed manifest: " + series_id)
    return ReturnSeries(series_id, series.label, [d for d, _ in rows], np.asarray([v for _, v in rows]),
                        meta["captured_at"], provenance=record)


# ----------------------------------------------------------------------------- local-only set

def capture_local_only(root: Path | None = None, *, french: bool = True) -> dict[str, Any]:
    """LOCAL-ONLY replication inputs: yfinance SPY/QQQ/IWM/^NSEI and the unregistered French proxies."""
    from src.data.providers.yfinance_provider import YFinanceProvider

    root = (root or data_root()) / "local-only"
    root.mkdir(parents=True, exist_ok=True)
    provider = YFinanceProvider()
    clock = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    index = {"badge": LOCAL_ONLY_BADGE, "captured_at": clock, "local_only": True, "files": {}}
    for series_id, ticker in LOCAL_ONLY_TICKERS.items():
        frame = provider.get_historical_data(ticker, start_date=spec.WINDOW_START, end_date=clock[:10])
        raw = frame.to_csv().encode("utf-8")
        name = ticker.replace("^", "") + ".csv"
        (root / name).write_bytes(raw)
        index["files"][series_id] = {"ticker": ticker, "file": name, "sha256": sha256(raw).hexdigest()}
    if french:
        _fetch_into(root / "french", LOCAL_SOURCES)
    (root / "local-only-index.json").write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
    return index


def load_local_only(series_id: str, root: Path | None = None) -> ReturnSeries:
    base = root or data_root()
    if series_id in LOCAL_FRENCH:
        series = LOCAL_FRENCH[series_id]
        raw, meta = _read_capture(base, series.source)
        rows = parse_series(series, raw)
        return ReturnSeries(series_id, series.label + " (" + FRENCH_LOCAL_BADGE + ")", [d for d, _ in rows],
                            np.asarray([v for _, v in rows]), meta["captured_at"], local_only=True,
                            badge=FRENCH_LOCAL_BADGE,
                            provenance={"source": "Kenneth R. French Data Library",
                                        "dataset_key": LOCAL_SOURCES[series.source].dataset_key,
                                        "licence": "UNVERIFIED", "capture_sha256": meta["sha256"], "local_only": True})
    root = base / "local-only"
    index = json.loads((root / "local-only-index.json").read_text(encoding="utf-8"))
    entry = index["files"][series_id]
    raw = (root / entry["file"]).read_bytes()
    if sha256(raw).hexdigest() != entry["sha256"]:
        raise InputPolicyError("Local-only bytes changed")
    reader = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    date_key = next(k for k in reader[0] if k.lower() in ("date", "datetime"))
    price_key = next(k for k in ("Adj Close", "adj_close", "Close", "close") if k in reader[0])
    dates = [r[date_key][:10] for r in reader]
    prices = np.asarray([float(r[price_key]) for r in reader])
    return ReturnSeries(series_id, entry["ticker"] + " (" + LOCAL_ONLY_BADGE + ")", dates[1:],
                        prices[1:] / prices[:-1] - 1.0, index["captured_at"], local_only=True,
                        badge=LOCAL_ONLY_BADGE, provenance=entry | {"local_only": True})
