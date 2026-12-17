"""Generate the clean synthetic baseline into data/generated/clean/."""

import argparse
import json

import _bootstrap  # noqa: F401

from premiumiq.config import PROFILES, GeneratorConfig
from premiumiq.pipeline import run_generate

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--profile", choices=sorted(PROFILES), default="default")
parser.add_argument("--seed", type=int, default=None, help="random seed (default 20240101)")
args = parser.parse_args()
print(json.dumps(run_generate(GeneratorConfig.for_profile(args.profile, args.seed)), indent=2))
