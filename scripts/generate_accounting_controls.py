"""Compute independent accounting control totals from the clean baseline."""

import _bootstrap  # noqa: F401

from premiumiq.pipeline import run_controls

print(f"control rows: {run_controls()}")
