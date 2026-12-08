"""U7 verifier network: independent statistical verifiers and anti-data-mining guards.

It sits beside the sealed ``src/verifiers`` (Forge finding verifiers) and reuses its result
contracts. See docs/u7-verifier-network.md.
"""

from .claim import POLICY_ALPHA, Claim, Equation, Parameter, PlausibilityRule
from .cv import leaks, purged_kfold, purged_walk_forward
from .ledger import LedgerRegistry, TrialLedger
from .network import NetworkReport, SelfGradingError, VerifierNetwork
from .verifiers import (
    BaselineDominance,
    EconomicPlausibility,
    MultipleTesting,
    NetworkResult,
    ParameterIdentifiability,
    StatisticalPower,
    Stationarity,
    StructuralBreak,
    TheoryComplexity,
)

__all__ = [
    "POLICY_ALPHA", "BaselineDominance", "Claim", "LedgerRegistry", "EconomicPlausibility", "Equation", "MultipleTesting", "NetworkReport",
    "NetworkResult", "Parameter", "ParameterIdentifiability", "PlausibilityRule", "SelfGradingError",
    "StatisticalPower", "Stationarity", "StructuralBreak", "TheoryComplexity", "TrialLedger",
    "VerifierNetwork", "leaks", "purged_kfold", "purged_walk_forward",
]
