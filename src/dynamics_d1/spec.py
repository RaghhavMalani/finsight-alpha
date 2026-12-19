"""Preregistered constants for dynamics-d1. See docs/dynamics-d1-preregistration.md. Do not edit after the freeze."""

from __future__ import annotations

VERSION = "dynamics-d1"
WINDOW_START = "1990-01-01"
INDUSTRIES = ("NoDur", "Durbl", "Manuf", "Enrgy", "HiTec", "Telcm", "Shops", "Hlth", "Utils", "Other")
SECTION = "Average Value Weighted Returns -- Daily"
ALPHA = 0.05
SEEDS = {"surrogates": 60_101}

# D1 densities
HORIZON = 20
FIT_WINDOW = 1000
EWMA = 0.94
MAX_JUMPS = 60  # Poisson terms summed
MAX_FAILED_SHARE = 0.02
DENSITY_MODELS = ("merton", "merton_scaled", "heston")

# D2 Ising
BETA_WINDOW = 252
SD_WINDOW = 60
CHI_WINDOW = 60
COUPLING_WINDOW = 250
COUPLING_EVERY = 20
COUPLING_L2 = 0.01
EVENT_BREADTH = 9
EVENT_SD = 1.0
EVENT_HORIZON = 20
DEVELOPMENT_SHARE = 0.60
LOG_LOSS_LAGS = 19
MIN_CLUSTERS = 10
PREDICTORS = ("log_chi", "coupling", "abs_m")

# D3 transfer entropy
BINS = 3
SURROGATES = 9_999
MIN_SHIFT = 250

# D4 equation discovery
SINDY = {"degree": 2, "threshold": 0.05}  # D0.5's US finalist, unchanged
SINDY_BASELINES = (("naive", {"window": 20}), ("har", {"scale": "log"}), ("garch", {"dist": "t"}))
SINDY_FAMILY = "dynamics-d1:sindy-industries"
SINDY_EXCLUDED = ("HiTec",)  # already used in dynamics-d0.5.1

NOT_MEASURED = {
    "interest rates": "no daily rates dataset with a registered publication licence",
    "banks": "the ten-industry file puts banks inside 'Other'; the finer files are not registered",
    "real estate": "inside 'Other', as above",
    "credit spreads": "the usual series carry third-party index licences",
    "PySR": "needs a Julia backend, which is not installed here",
    "India sectors": "the registered IIMA file holds market factors only",
}
CLAIM_FLAGS = {"causal_identification": False, "economic_utility": False, "predictive_validity": False}
