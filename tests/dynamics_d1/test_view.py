import json

from scripts import export_dynamics_d1_view, pinned_view


def test_the_published_view_is_the_frozen_report():
    built = export_dynamics_d1_view.build()
    data, pin = built
    assert data.read_bytes() == built[data] and pin.read_bytes().replace(b"\r\n", b"\n") == built[pin]
    view = json.loads(built[data])
    report = json.loads((pinned_view.ROOT / export_dynamics_d1_view.SOURCE).read_text(encoding="utf-8"))
    assert view["status"] == "EXPLORATORY" and not any(view["claims"].values())
    d = view["densities"]
    for m, total in d["running_gain"].items():
        assert abs(total[-1] / d["n_scored"] - report["d1_densities"]["models"][m]["gain_over_normal"]) < 1e-6
    c = d["concentration"]
    best = sorted((o["heston"] for o in report["d1_densities"]["origins"]), reverse=True)
    assert c["forecasts"] == 5 and abs(c["gain"] - sum(best[:5])) < 1e-3 and abs(c["total"] - sum(best)) < 1e-3
    assert c["gain"] / c["total"] > 0.8  # "most of it came from five"
    ising = view["ising"]
    assert ising["constant_rate_log_loss"] < ising["baseline_log_loss"]  # "a weak baseline"
    assert sum(e["loss"]["sindy"] < e["loss"]["naive"] for e in view["equations"]) == 8
    def beats_naive(row):
        checks = [c for r in row["verifiers"]["results"] for c in r.get("checks", []) if c["code"] == "beats:naive"]
        assert len(checks) == 1
        return checks[0]["passed"]

    assert sum(beats_naive(v) for v in report["d4_equations"]["industries"].values()) == 6  # "clearly in six"
    # The page's sentences: one density model wins, no warning sign, no link, no equation.
    assert [m for m, r in d["models"].items() if r["label"] == "BEATS_NORMAL"] == ["heston"]
    assert all(r["label"] == "NO_EVIDENCE" and r["coefficient"] < 0 for r in view["ising"]["predictors"].values())
    assert view["information"]["n_discovered"] == 0 and len(view["information"]["edges"]) == 90
    assert all(e["verdict"] == "REJECTED" and min(e["loss"], key=e["loss"].get) == "garch" for e in view["equations"])
