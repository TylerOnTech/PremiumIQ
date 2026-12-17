from __future__ import annotations

import pytest

from premiumiq.config import DefectConfig, GeneratorConfig
from premiumiq.controls import build_controls
from premiumiq.defects import inject
from premiumiq.generator import generate


@pytest.fixture(scope="session")
def small_config() -> GeneratorConfig:
    return GeneratorConfig.for_profile("small")


@pytest.fixture(scope="session")
def clean_tables(small_config):
    return generate(small_config)


@pytest.fixture(scope="session")
def controls(clean_tables, small_config):
    return build_controls(clean_tables, small_config)


@pytest.fixture(scope="session")
def injected(clean_tables, controls):
    return inject(clean_tables, controls, DefectConfig())
