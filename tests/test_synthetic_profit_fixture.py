"""A delivered synthetic bundle must be reproducible and preserve old files."""

import json

import pandas as pd
import pytest

from scripts.create_synthetic_profit_fixture import create_bundle, sha256


def test_synthetic_bundle_reproduces_threshold_change_and_byte_exact_legacy_read(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    manifest = create_bundle(first)
    create_bundle(second)
    assert {path.name: path.read_bytes() for path in first.iterdir()} == {
        path.name: path.read_bytes() for path in second.iterdir()
    }
    assert manifest["all_checks_passed"] is True
    assert manifest["source"]["kind"] == "synthetic"
    for name, digest in manifest["files_sha256"].items():
        assert sha256((first / name).read_bytes()) == digest
    frame = pd.read_csv(first / "synthetic_input.csv")
    assert len(frame) == 1300
    assert set(frame.source_kind) == {"synthetic"}
    assert frame.good_score.tolist() == pytest.approx((1000 * (1 - frame.pd)).tolist())
    assert frame.groupby("risk_band").size().eq(100).all()
    # Independent hand-calculated optima for the fixed 13-band input. These
    # assertions would catch a missing cutoff, inverted score, or wrong horizon.
    old, new = manifest["optima"]["old"], manifest["optima"]["new"]
    assert (old["minimum_good_score"], old["result"]["approved_count"]) == (700, 1100)
    assert (new["minimum_good_score"], new["result"]["approved_count"]) == (740, 1000)
    assert old["result"]["expected_profit"] == pytest.approx(1_227_000)
    assert new["result"]["expected_profit"] == pytest.approx(1_064_400)
    bands = pd.read_csv(first / "risk_band_comparison.csv")
    marginal = bands.loc[bands.pd == 0.30].iloc[0]
    assert marginal.old_profit_per_loan == pytest.approx(150)
    assert marginal.new_profit_per_loan == pytest.approx(-210)
    assert bool(marginal.old_pricing_feasible) is True
    assert bool(marginal.new_pricing_feasible) is False
    legacy = json.loads((first / "legacy_read_evidence.json").read_text())
    assert legacy["retained_net_profit"] == 1350
    assert legacy["source_file_sha256_before"] == legacy["source_file_sha256_after"] == legacy["readback_sha256"]
    raw_legacy = json.loads((first / "synthetic_legacy_profit_artifact.json").read_text())
    assert "profit_convention" not in raw_legacy["normalized_input"]
    assert "旧利润口径" in (first / "synthetic_legacy_display.txt").read_text()


def test_nonempty_destination_is_preserved(tmp_path):
    original = b"existing artifact must not be replaced\n"
    marker = tmp_path / "synthetic_input.csv"
    marker.write_bytes(original)
    with pytest.raises(ValueError, match="existing artifacts are preserved"):
        create_bundle(tmp_path)
    assert list(tmp_path.iterdir()) == [marker]
    assert marker.read_bytes() == original
