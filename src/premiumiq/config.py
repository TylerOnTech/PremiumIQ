"""Configuration for data generation, defect injection and loading."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "generated"
DBT_DIR = REPO_ROOT / "dbt_premiumiq"
SEED_DIR = DBT_DIR / "seeds"

STATES = ["IN", "OH", "IL", "MI", "PA", "TX", "GA", "NC", "MO", "WI"]

# Relative weight of each state in the synthetic book.
STATE_WEIGHTS = {
    "IN": 0.16,
    "OH": 0.14,
    "IL": 0.12,
    "MI": 0.10,
    "PA": 0.10,
    "TX": 0.10,
    "GA": 0.08,
    "NC": 0.08,
    "MO": 0.06,
    "WI": 0.06,
}

# Simulated rating factors. These are illustrative only and are not actual rates.
AUTO_STATE_FACTOR = {
    "IN": 1.00,
    "OH": 0.95,
    "IL": 1.08,
    "MI": 1.40,
    "PA": 1.05,
    "TX": 1.15,
    "GA": 1.12,
    "NC": 0.90,
    "MO": 1.02,
    "WI": 0.92,
}
HOME_STATE_FACTOR = {
    "IN": 1.00,
    "OH": 0.95,
    "IL": 1.05,
    "MI": 1.02,
    "PA": 0.93,
    "TX": 1.45,
    "GA": 1.15,
    "NC": 1.10,
    "MO": 1.20,
    "WI": 0.90,
}

PROFILES = {
    # name: (customers, policies, agencies)
    "small": (450, 600, 40),
    "default": (7_500, 10_000, 250),
    "large": (30_000, 40_000, 600),
}


@dataclass(frozen=True)
class GeneratorConfig:
    seed: int = 20240101
    profile: str = "default"
    n_customers: int = 7_500
    n_policies: int = 10_000
    n_agencies: int = 250
    history_start: date = date(2023, 1, 1)
    data_as_of: date = date(2025, 12, 31)
    period_close_day: int = 5
    batch_id: str = "B20251231-001"
    # policy lifecycle behaviour
    auto_share: float = 0.55
    auto_six_month_share: float = 0.5
    installment_share: float = 0.6
    endorsement_rate: float = 1.15  # mean endorsements per term (Poisson)
    late_endorsement_share: float = 0.08
    backposted_share_of_late: float = 0.35
    endorsement_reversal_share: float = 0.05
    customer_cancel_rate: float = 0.06
    nonpayment_rate: float = 0.035
    reinstatement_share: float = 0.35
    nonrenewal_rate: float = 0.10

    @classmethod
    def for_profile(cls, profile: str, seed: int | None = None) -> GeneratorConfig:
        if profile not in PROFILES:
            raise ValueError(f"unknown profile '{profile}'; choose from {sorted(PROFILES)}")
        customers, policies, agencies = PROFILES[profile]
        cfg = cls(profile=profile, n_customers=customers, n_policies=policies, n_agencies=agencies)
        if seed is not None:
            cfg = replace(cfg, seed=seed)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if self.n_customers <= 0 or self.n_policies <= 0 or self.n_agencies <= 0:
            raise ValueError("record counts must be positive")
        if self.n_policies < self.n_customers:
            raise ValueError("n_policies must be >= n_customers (every customer has a policy)")
        if self.n_policies > 2 * self.n_customers:
            raise ValueError("n_policies must be <= 2 * n_customers (at most auto + home each)")
        if self.history_start >= self.data_as_of:
            raise ValueError("history_start must be before data_as_of")
        if not 1 <= self.period_close_day <= 25:
            raise ValueError("period_close_day must be between 1 and 25")
        for name in (
            "auto_share",
            "auto_six_month_share",
            "installment_share",
            "late_endorsement_share",
            "backposted_share_of_late",
            "endorsement_reversal_share",
            "customer_cancel_rate",
            "nonpayment_rate",
            "reinstatement_share",
            "nonrenewal_rate",
        ):
            value = getattr(self, name)
            if not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1, got {value}")


@dataclass(frozen=True)
class DefectConfig:
    seed: int = 7
    # Share of eligible records corrupted for each category. Kept in the 1-3% range
    # for record-level defects; control-total defects use an absolute count.
    rates: dict[str, float] = field(
        default_factory=lambda: {
            "DUPLICATE_POLICY_TRANSACTION": 0.010,
            "DUPLICATE_PAYMENT": 0.010,
            "MISSING_POLICY_REFERENCE": 0.010,
            "NONEXISTENT_POLICY_TERM": 0.010,
            "INVALID_TERM_EFFECTIVE_DATE": 0.010,
            "EXPIRATION_BEFORE_EFFECTIVE": 0.010,
            "ENDORSEMENT_OUTSIDE_TERM": 0.015,
            "INCORRECT_CANCELLATION_DATE": 0.030,
            "MISSING_REVERSAL_REFERENCE": 0.030,
            "INVALID_REVERSAL_AMOUNT": 0.030,
            "DUPLICATE_BILLING_TRANSACTION": 0.010,
            "MISSING_BILLING_ACCOUNT": 0.010,
            "UNMATCHED_PAYMENT": 0.010,
            "INCORRECT_COMMISSION_RATE": 0.010,
            "INCORRECT_COMMISSION_AMOUNT": 0.010,
            "MISSING_COMMISSION": 0.010,
            "DUPLICATE_COMMISSION": 0.010,
            "ORPHANED_COMMISSION": 0.010,
            "INVALID_PAYMENT_STATUS": 0.010,
            "INVALID_MONETARY_VALUE": 0.010,
            "INCORRECT_TRANSACTION_CLASSIFICATION": 0.010,
        }
    )
    control_total_defects: int = 4

    def validate(self) -> None:
        for name, rate in self.rates.items():
            if not 0 <= rate <= 0.05:
                raise ValueError(f"defect rate for {name} must be between 0 and 0.05")
        if self.control_total_defects < 0:
            raise ValueError("control_total_defects must be >= 0")


@dataclass(frozen=True)
class WarehouseConfig:
    target: str
    duckdb_path: Path
    gcp_project: str | None
    bq_raw_dataset: str
    bq_location: str

    @classmethod
    def from_env(cls) -> WarehouseConfig:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env")
        target = os.getenv("PREMIUMIQ_TARGET", "duckdb")
        if target not in {"duckdb", "bigquery"}:
            raise ValueError("PREMIUMIQ_TARGET must be 'duckdb' or 'bigquery'")
        return cls(
            target=target,
            duckdb_path=Path(
                os.getenv("PREMIUMIQ_DUCKDB_PATH", str(REPO_ROOT / "data" / "premiumiq.duckdb"))
            ),
            gcp_project=os.getenv("GCP_PROJECT_ID") or None,
            bq_raw_dataset=os.getenv("BQ_RAW_DATASET", "premiumiq_raw"),
            bq_location=os.getenv("BQ_LOCATION", "US"),
        )


def dataset_dir(variant: str) -> Path:
    if variant not in {"clean", "defects"}:
        raise ValueError("dataset variant must be 'clean' or 'defects'")
    return DATA_DIR / variant
