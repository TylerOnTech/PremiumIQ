"""Copy the clean baseline to data/generated/defects/ and inject controlled defects."""

import argparse
import json

import _bootstrap  # noqa: F401

from premiumiq.config import DefectConfig
from premiumiq.pipeline import run_inject

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--seed", type=int, default=7)
parser.add_argument("--control-defects", type=int, default=4)
args = parser.parse_args()
counts = run_inject(DefectConfig(seed=args.seed, control_total_defects=args.control_defects))
print(json.dumps(dict(sorted(counts.items())), indent=2))
