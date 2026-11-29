"""Preregistration seal and the one-time holdout guard."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from src.truth.contracts import canonical_hash

from . import spec
from .data import FREEZE_DIR, MANIFEST_PATH, ROOT, load_manifest

DOC_PATH = ROOT / "docs/dynamics-d0-5-preregistration.md"
SEAL_PATH = FREEZE_DIR / "preregistration-seal.json"
HOLDOUT_MARKER = FREEZE_DIR / "holdout-opened.json"
CODE_DIR = Path(__file__).resolve().parent
SEAL_SCHEMA = "dynamics-d05-preregistration-seal/1"


class HoldoutSealedError(PermissionError):
    pass


class PreregistrationError(ValueError):
    pass


def normalized_sha256(path: Path) -> str:
    """SHA-256 of the file with CRLF normalized to LF (checkout-independent)."""
    return sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def code_hashes() -> dict[str, str]:
    return {p.name: normalized_sha256(p) for p in sorted(CODE_DIR.glob("*.py"))}


def build_seal(doc_path: Path = DOC_PATH, manifest_path: Path = MANIFEST_PATH) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    body = {
        "schema": SEAL_SCHEMA,
        "version": spec.VERSION,
        "preregistration_doc": Path(doc_path).resolve().relative_to(ROOT).as_posix(),
        "preregistration_sha256": normalized_sha256(doc_path),
        "spec_sha256": spec.spec_sha256(),
        "input_manifest_sha256": manifest["manifest_sha256"],
        "code_sha256": code_hashes(),
        "holdout_opened": False,
        "claim_flags": {"etf_level_claim": False, "predictive_validity": False,
                        "economic_utility": False, "causal_identification": False},
    }
    return body | {"seal_sha256": canonical_hash(body)}


def verify_seal(seal: dict[str, Any], doc_path: Path = DOC_PATH, manifest_path: Path = MANIFEST_PATH) -> None:
    body = {k: v for k, v in seal.items() if k != "seal_sha256"}
    if seal.get("schema") != SEAL_SCHEMA or canonical_hash(body) != seal.get("seal_sha256"):
        raise PreregistrationError("Preregistration seal is malformed or altered")
    current = build_seal(doc_path, manifest_path)
    for key in ("preregistration_sha256", "spec_sha256", "input_manifest_sha256", "code_sha256"):
        if current[key] != seal[key]:
            raise PreregistrationError("Preregistered " + key + " changed since sealing")


def load_seal(path: Path = SEAL_PATH) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require_on_main(seal_path: Path = SEAL_PATH, ref: str = "origin/main") -> None:
    """Real-data runs need the seal public on main first (stage 1 cannot run real data)."""
    rel = Path(seal_path).resolve().relative_to(ROOT).as_posix()
    shown = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=ROOT, capture_output=True)
    if shown.returncode != 0:
        raise PreregistrationError(f"Preregistration seal is not on {ref}; real-data runs are refused")
    if shown.stdout.replace(b"\r\n", b"\n") != Path(seal_path).read_bytes().replace(b"\r\n", b"\n"):
        raise PreregistrationError(f"Local seal differs from {ref}")


class HoldoutGuard:
    """The outer holdout opens once: explicit flag + recorded preregistration hash + no prior opening."""

    def __init__(self, seal_path: Path = SEAL_PATH, doc_path: Path = DOC_PATH,
                 marker_path: Path = HOLDOUT_MARKER, manifest_path: Path = MANIFEST_PATH):
        self.seal_path, self.doc_path = Path(seal_path), Path(doc_path)
        self.marker_path, self.manifest_path = Path(marker_path), Path(manifest_path)

    def open(self, *, open_holdout: bool = False, prereg_sha256: str | None = None) -> dict[str, Any]:
        if open_holdout is not True:
            raise HoldoutSealedError("Holdout is sealed: pass open_holdout=True (--open-holdout)")
        if not prereg_sha256:
            raise HoldoutSealedError("Holdout is sealed: the recorded preregistration hash is required")
        seal = load_seal(self.seal_path)
        self._verify(seal)
        if prereg_sha256 != seal["preregistration_sha256"] or prereg_sha256 != normalized_sha256(self.doc_path):
            raise HoldoutSealedError("Preregistration hash does not match the recorded seal")
        if self.marker_path.exists():
            raise HoldoutSealedError("Holdout was already opened once: " + self.marker_path.as_posix())
        record = {"opened_at": datetime.now(timezone.utc).isoformat(), "preregistration_sha256": prereg_sha256,
                  "seal_sha256": seal["seal_sha256"]}
        self.marker_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.marker_path, "x", encoding="utf-8") as handle:  # exclusive: never twice
            json.dump(record, handle, indent=2, sort_keys=True)
        return record

    def _verify(self, seal: dict[str, Any]) -> None:
        verify_seal(seal, self.doc_path, self.manifest_path)
