from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from premiumiq.config import PROFILES, DefectConfig, GeneratorConfig, WarehouseConfig, dataset_dir


def test_profiles_are_valid():
    for name in PROFILES:
        cfg = GeneratorConfig.for_profile(name)
        assert cfg.n_policies == PROFILES[name][1]


def test_unknown_profile_rejected():
    with pytest.raises(ValueError, match="unknown profile"):
        GeneratorConfig.for_profile("huge")


def test_seed_override():
    assert GeneratorConfig.for_profile("small", seed=99).seed == 99


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"n_policies": 0}, "positive"),
        ({"n_customers": 500, "n_policies": 400}, ">= n_customers"),
        ({"n_customers": 100, "n_policies": 300}, "<= 2"),
        ({"history_start": date(2026, 1, 1)}, "history_start"),
        ({"period_close_day": 0}, "period_close_day"),
        ({"customer_cancel_rate": 1.5}, "customer_cancel_rate"),
    ],
)
def test_generator_config_validation(changes, message):
    with pytest.raises(ValueError, match=message):
        replace(GeneratorConfig(), **changes).validate()


def test_defect_rates_bounded():
    DefectConfig().validate()
    bad = DefectConfig(rates={"DUPLICATE_PAYMENT": 0.2})
    with pytest.raises(ValueError):
        bad.validate()
    with pytest.raises(ValueError):
        DefectConfig(control_total_defects=-1).validate()


def test_default_defect_rates_in_documented_range():
    assert all(0.01 <= r <= 0.03 for r in DefectConfig().rates.values())


def test_warehouse_config_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("PREMIUMIQ_TARGET", "bigquery")
    monkeypatch.setenv("GCP_PROJECT_ID", "example-project")
    monkeypatch.setenv("PREMIUMIQ_DUCKDB_PATH", str(tmp_path / "x.duckdb"))
    cfg = WarehouseConfig.from_env()
    assert cfg.target == "bigquery"
    assert cfg.gcp_project == "example-project"
    assert cfg.bq_raw_dataset == "premiumiq_raw"


def test_warehouse_config_rejects_unknown_target(monkeypatch):
    monkeypatch.setenv("PREMIUMIQ_TARGET", "snowflake")
    with pytest.raises(ValueError):
        WarehouseConfig.from_env()


def test_dataset_dir_variants():
    assert dataset_dir("clean").name == "clean"
    with pytest.raises(ValueError):
        dataset_dir("other")
