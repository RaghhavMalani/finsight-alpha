"""Write examples/synthetic_trials.csv: 40 strategies without any skill. Seeded; no market data."""
from pathlib import Path

import numpy as np
import pandas as pd

if __name__ == "__main__":
    rng = np.random.default_rng(11)
    days = pd.bdate_range("2023-01-02", periods=504).strftime("%Y-%m-%d")
    table = pd.DataFrame(rng.normal(0, 0.01, (504, 40)).round(5), index=days, columns=[f"rule_{i:02d}" for i in range(1, 41)])
    with (Path(__file__).parent / "synthetic_trials.csv").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# SYNTHETIC: 40 strategies with no skill, seed 11. Not market data.\n")
        table.to_csv(f, index_label="date", lineterminator="\n")
