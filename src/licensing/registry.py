"""Dataset keys registered after ``src/data/license_policy.py`` was sealed.

The sealed policy is byte-frozen by the factor and Risk Manager freezes, so new registrations
live here and are consulted only after it. A key may be registered in one place, never both:
``publication_license`` refuses a key that the sealed policy already resolves, so an entry here
can never weaken or shadow a sealed decision.
"""

from __future__ import annotations

from typing import Any

from src.data.license_policy import ACTIVE, PUBLIC_RESEARCH_SOURCES, derived_publication_license

FRENCH_LIBRARY = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html"

ADDITIONAL_PUBLIC_RESEARCH_SOURCES: dict[str, dict[str, Any]] = {
    "ken-french:size-portfolios-daily": {
        "attribution": "Kenneth R. French Data Library; Portfolios Formed on Size (ME), daily.",
        "source_urls": [FRENCH_LIBRARY + "#Size",
                        "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Portfolios_Formed_on_ME_daily_CSV.zip"],
        "terms_url": FRENCH_LIBRARY,
        "basis": ("Public research-return library, same terms as ken-french:daily-factors; attributed derived "
                  "research publication only. No raw CRSP redistribution. Registered 2026-12-07 on the "
                  "owner's decision (U6 decision 2)."),
        "registered_at": "2026-12-07",
    },
    "ken-french:industry10-daily": {
        "attribution": "Kenneth R. French Data Library; 10 Industry Portfolios, daily.",
        "source_urls": [FRENCH_LIBRARY + "#Industry",
                        "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/10_Industry_Portfolios_daily_CSV.zip"],
        "terms_url": FRENCH_LIBRARY,
        "basis": ("Public research-return library, same terms as ken-french:daily-factors; attributed derived "
                  "research publication only. No raw CRSP redistribution. Registered 2026-12-07 on the "
                  "owner's decision (U6 decision 2)."),
        "registered_at": "2026-12-07",
    },
}

_overlap = set(ADDITIONAL_PUBLIC_RESEARCH_SOURCES) & set(PUBLIC_RESEARCH_SOURCES)
if _overlap:  # pragma: no cover - import-time guard
    raise RuntimeError("keys registered twice: " + ", ".join(sorted(_overlap)))


def publication_license(dataset_key: str, organization_id: int | None = None) -> dict[str, Any]:
    """The sealed policy's answer, or this registry's for keys the sealed policy does not know."""
    sealed = derived_publication_license(dataset_key, organization_id)
    if sealed.get("status") == ACTIVE and "publish_derived" in sealed.get("permitted_uses", []):
        return sealed
    if dataset_key in ADDITIONAL_PUBLIC_RESEARCH_SOURCES:
        return {"status": ACTIVE, "permitted_uses": ["publish_derived"], "dataset_key": dataset_key,
                "valid_through": None, "registry": "src/licensing/registry.py",
                **ADDITIONAL_PUBLIC_RESEARCH_SOURCES[dataset_key]}
    return sealed
