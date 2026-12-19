import json

from scripts import export_router_view, pinned_view


def test_the_published_router_view_is_the_corrected_report():
    built = export_router_view.build()
    data, pin = built
    assert data.read_bytes() == built[data] and pin.read_bytes().replace(b"\r\n", b"\n") == built[pin]
    assert [p.name for p in data.parent.glob("router-view.*.json")] == [data.name]
    view, report = json.loads(built[data]), json.loads((pinned_view.ROOT / "eval/router/erratum.json").read_text(encoding="utf-8"))["report"]
    learned = next(p for p in view["policies"] if p["id"] == "learned_from_logs")
    assert learned["verified"] == 0 and learned["mean_regret"] == report["results"]["learned_from_logs"]["mean_regret"]
    assert len(view["tasks"]) == 12 and all(len(report["paths"][k][t["id"]]) == 1 for t in view["tasks"] for k in t["paths"])
    assert [c["id"] for c in view["correction"]["policies"]] == ["run_everything", "learned_from_replay"]
