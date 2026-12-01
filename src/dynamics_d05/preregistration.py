"""Preregistration seal and the one-time, publicly recorded holdout guard."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import Any

from src.truth.contracts import canonical_hash

from . import spec
from .data import FREEZE_DIR, MANIFEST_PATH, ROOT, load_manifest

DOC_PATH = ROOT / "docs/dynamics-d0-5-preregistration.md"
SEAL_PATH = FREEZE_DIR / "preregistration-seal.json"
HOLDOUT_MARKER = FREEZE_DIR / "holdout-opened.json"  # fixed repo path; committed and pushed
HOLDOUT_REPORT = FREEZE_DIR / "holdout-report.json"
CODE_DIR = Path(__file__).resolve().parent
SCRIPTS = ("scripts/run_dynamics_d05.py", "scripts/seal_dynamics_d05_inputs.py",
           "scripts/seal_dynamics_d05_preregistration.py")
SUPPORT = ("src/truth/contracts.py",)  # canonical_hash
PUBLIC_REF = "origin/main"
SEAL_SCHEMA = "dynamics-d05-preregistration-seal/2"


class HoldoutSealedError(PermissionError):
    pass


class PreregistrationError(ValueError):
    pass


def normalized_sha256(path: Path) -> str:
    """SHA-256 of the file with CRLF normalized to LF (checkout-independent)."""
    return sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _lf(data: bytes | None) -> bytes | None:
    return None if data is None else data.replace(b"\r\n", b"\n")


def code_hashes() -> dict[str, str]:
    """src/dynamics_d05, the D0.5 scripts, src/truth/contracts.py, and every src/dynamics/*.py.

    All of src/dynamics is bound, a deterministic superset of the import closure of the Hawkes
    estimator and OU likelihood (the closure computed from sys.modules would depend on what else
    the process had already imported).
    """
    paths = (sorted(CODE_DIR.glob("*.py")) + [ROOT / s for s in SCRIPTS + SUPPORT]
             + sorted((ROOT / "src/dynamics").glob("*.py")))
    return {p.resolve().relative_to(ROOT).as_posix(): normalized_sha256(p) for p in paths}


def library_versions() -> dict[str, str]:
    return {name: version(name) for name in spec.LIBRARIES}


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
        "library_versions": library_versions(),
        "holdout_marker": HOLDOUT_MARKER.relative_to(ROOT).as_posix(),
        "holdout_opened": False,
        "claim_flags": {"etf_level_claim": False, "predictive_validity": False,
                        "economic_utility": False, "causal_identification": False},
    }
    return body | {"seal_sha256": canonical_hash(body)}


def verify_seal(seal: dict[str, Any], doc_path: Path = DOC_PATH, manifest_path: Path = MANIFEST_PATH,
                *, check_environment: bool = False) -> None:
    """Hashes always; exact library versions only where a real run will compute (check_environment)."""
    body = {k: v for k, v in seal.items() if k != "seal_sha256"}
    if seal.get("schema") != SEAL_SCHEMA or canonical_hash(body) != seal.get("seal_sha256"):
        raise PreregistrationError("Preregistration seal is malformed or altered")
    current = build_seal(doc_path, manifest_path)
    for key in ("preregistration_sha256", "spec_sha256", "input_manifest_sha256", "code_sha256"):
        if current[key] != seal[key]:
            raise PreregistrationError("Preregistered " + key + " changed since sealing")
    if check_environment and current["library_versions"] != seal["library_versions"]:
        raise PreregistrationError(f"Library versions differ from the seal: {current['library_versions']}")


def load_seal(path: Path = SEAL_PATH) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


class GitOps:
    """Thin git wrapper so the public-record checks can be tested with a fake remote."""

    def __init__(self, root: Path = ROOT, remote: str = "origin"):
        self.root, self.remote = Path(root), remote

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True)

    def fetch(self) -> None:
        if self._git("fetch", self.remote).returncode != 0:
            raise PreregistrationError("git fetch failed; public-record checks cannot run")

    def refs(self) -> list[str]:
        out = self._git("for-each-ref", "--format=%(refname:short)", f"refs/remotes/{self.remote}")
        return [r for r in out.stdout.decode().split() if not r.endswith("/HEAD")]

    def show(self, ref: str, rel: str) -> bytes | None:
        out = self._git("show", f"{ref}:{rel}")
        return out.stdout if out.returncode == 0 else None


class InMemoryGit:
    """Fake remote for synthetic dry runs and tests: {ref: {relpath: bytes}}."""

    def __init__(self, remote: dict[str, dict[str, bytes]] | None = None):
        self.remote = remote if remote is not None else {"origin/main": {}}
        self.fetches = 0

    def fetch(self) -> None:
        self.fetches += 1

    def refs(self) -> list[str]:
        return sorted(self.remote)

    def show(self, ref: str, rel: str) -> bytes | None:
        return self.remote.get(ref, {}).get(rel)

    def push(self, ref: str, rel: str, data: bytes) -> None:
        self.remote.setdefault(ref, {})[rel] = data


def require_on_main(seal_path: Path = SEAL_PATH, ref: str = "origin/main", git: Any = None,
                    root: Path = ROOT) -> None:
    """Real-data runs need the seal public on main first; fetches before checking."""
    git = git or GitOps(root)
    git.fetch()
    rel = Path(seal_path).resolve().relative_to(Path(root).resolve()).as_posix()
    shown = git.show(ref, rel)
    if shown is None:
        raise PreregistrationError(f"Preregistration seal is not on {ref}; real-data runs are refused")
    if _lf(shown) != _lf(Path(seal_path).read_bytes()):
        raise PreregistrationError(f"Local seal differs from {ref}")


class HoldoutGuard:
    """The outer holdout opens once, on the public record.

    Phase A (``open``): flag + recorded preregistration hash + seal checks; after a fresh fetch,
    refuses if the marker exists on any remote ref or locally; writes the marker at the fixed repo
    path. The operator then commits it and merges it to main. Phase B (``require_pushed``): after a
    fresh fetch, the marker must be on origin/main byte-for-byte (a branch can be deleted and leave no
    record, so only main counts), and no holdout report may exist locally or on any remote ref.
    Only then may a holdout forecast be computed.
    """

    def __init__(self, seal_path: Path = SEAL_PATH, doc_path: Path = DOC_PATH,
                 manifest_path: Path = MANIFEST_PATH, *, git: Any = None, root: Path = ROOT,
                 marker_path: Path = HOLDOUT_MARKER, report_path: Path = HOLDOUT_REPORT):
        self.seal_path, self.doc_path, self.manifest_path = Path(seal_path), Path(doc_path), Path(manifest_path)
        self.root = Path(root)
        self.git = git or GitOps(self.root)
        self.marker_path, self.report_path = Path(marker_path), Path(report_path)

    def _rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root.resolve()).as_posix()

    def _check(self, prereg_sha256: str | None) -> dict[str, Any]:
        if not prereg_sha256:
            raise HoldoutSealedError("Holdout is sealed: the recorded preregistration hash is required")
        seal = load_seal(self.seal_path)
        self._verify(seal)
        if prereg_sha256 != seal["preregistration_sha256"] or prereg_sha256 != normalized_sha256(self.doc_path):
            raise HoldoutSealedError("Preregistration hash does not match the recorded seal")
        return seal

    def _on_remote(self, rel: str) -> dict[str, bytes]:
        found = {}
        for ref in self.git.refs():
            data = self.git.show(ref, rel)
            if data is not None:
                found[ref] = data
        return found

    def open(self, *, open_holdout: bool = False, prereg_sha256: str | None = None) -> dict[str, Any]:
        if open_holdout is not True:
            raise HoldoutSealedError("Holdout is sealed: pass open_holdout=True (--open-holdout)")
        seal = self._check(prereg_sha256)
        self.git.fetch()
        remote = self._on_remote(self._rel(self.marker_path))
        if remote:
            raise HoldoutSealedError("Holdout was already opened (marker on " + ", ".join(sorted(remote)) + ")")
        if self.marker_path.exists():
            raise HoldoutSealedError("Holdout marker already exists locally: " + self.marker_path.as_posix())
        record = {"opened_at": datetime.now(timezone.utc).isoformat(), "preregistration_sha256": prereg_sha256,
                  "seal_sha256": seal["seal_sha256"],
                  "next": "commit this file and merge it to main; holdout forecasts are refused until it is on origin/main"}
        self.marker_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.marker_path, "x", encoding="utf-8") as handle:  # exclusive
            json.dump(record, handle, indent=2, sort_keys=True)
        return record

    def require_pushed(self, *, prereg_sha256: str | None = None) -> dict[str, Any]:
        self._check(prereg_sha256)
        if not self.marker_path.exists():
            raise HoldoutSealedError("No holdout marker: run the opening step first")
        self.git.fetch()
        local = _lf(self.marker_path.read_bytes())
        if _lf(self.git.show(PUBLIC_REF, self._rel(self.marker_path))) != local:
            raise HoldoutSealedError(f"Holdout marker is not on {PUBLIC_REF}; no holdout forecast is computed")
        pushed = [PUBLIC_REF]
        reported = self._on_remote(self._rel(self.report_path))
        if reported or self.report_path.exists():
            raise HoldoutSealedError("Holdout results already exist; the holdout is evaluated once")
        return {"marker_on": sorted(pushed)}

    def _verify(self, seal: dict[str, Any]) -> None:
        verify_seal(seal, self.doc_path, self.manifest_path, check_environment=True)
