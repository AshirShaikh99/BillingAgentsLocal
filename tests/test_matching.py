from pathlib import Path

from invoice_workspace.matching import Matcher, train


def test_training_excludes_held_out_suppliers_and_loads_artifact(tmp_path):
    target = tmp_path / "matcher.joblib"
    report = train(Path(__file__).parents[1] / "datasets/v1/matches.csv", target)
    assert not set(report["train_suppliers"]) & set(report["test_suppliers"])
    assert report["training_pairs"] + report["test_pairs"] == 48
    assert "errors" in report and "token_overlap_baseline" in report
    matcher = Matcher(target)
    assert matcher.score(
        "Office task chair graphite", "Graphite task chair"
    ) > matcher.score("Office task chair graphite", "Coffee beans 1kg")


def test_related_duplicates_and_templates_share_a_split_group():
    from invoice_workspace.matching import related_groups

    rows = [
        {
            "supplier": "A",
            "invoice_description": "Desk",
            "order_description": "Office desk",
            "template_id": "T1",
        },
        {
            "supplier": "B",
            "invoice_description": "Desk",
            "order_description": "Office desk",
            "template_id": "T2",
        },
        {
            "supplier": "C",
            "invoice_description": "Chair",
            "order_description": "Task chair",
            "template_id": "T1",
        },
        {
            "supplier": "D",
            "invoice_description": "Paper",
            "order_description": "Copy paper",
            "template_id": "T3",
        },
    ]
    groups = related_groups(rows)
    assert groups[0] == groups[1] == groups[2]
    assert groups[3] != groups[0]
