import json

from scripts import export_risk_depth_view, pinned_view


def test_the_published_view_is_the_report():
    built = export_risk_depth_view.build()
    data, pin = built
    assert data.read_bytes() == built[data] and pin.read_bytes().replace(b"\r\n", b"\n") == built[pin]
    r = json.loads(built[data])
    assert r == json.loads((pinned_view.ROOT / export_risk_depth_view.SOURCE).read_text(encoding="utf-8"))
    # The page's sentences: which forecast holds up, and what is not measured.
    tests = {k: v for k, v in r["backtest"].items() if isinstance(v, dict)}
    good = [k for k, v in tests.items() if v["p_coverage"] >= 0.05 and v["shortfall"]["p"] >= 0.05]
    assert good == ["past shocks at today's volatility"] == list(tests)[-1:]
    assert all(v["p_independence"] < 0.05 for v in tests.values())
    assert r["liquidity"]["cost"] is None and r["liquidity"]["missing"] == ["half_spread", "daily_volume_value"]
    assert r["drawdown"]["horizon"] == 250 and not any(r["claim_flags"].values())
