"""Every dashboard page renders without an exception on the built warehouse."""

from __future__ import annotations

from pathlib import Path

import pytest

from premiumiq.config import WarehouseConfig

pytestmark = pytest.mark.integration

DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard"


@pytest.fixture(scope="module", autouse=True)
def warehouse():
    pytest.importorskip("streamlit")
    if not WarehouseConfig.from_env().duckdb_path.exists():
        pytest.skip("no DuckDB warehouse; run `make demo` first")


def test_app_shell_renders():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=60).run()
    assert not app.exception, app.exception
    assert not app.error, [e.value for e in app.error]


@pytest.mark.parametrize("view", ["close", "premium", "billing", "commissions", "quality"])
def test_view_renders(view):
    from streamlit.testing.v1 import AppTest

    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(DASHBOARD)!r})\n"
        f"from views import {view}\n"
        f"{view}.render()\n"
    )
    app = AppTest.from_string(script, default_timeout=60).run()
    assert not app.exception, app.exception
    assert not app.error, [e.value for e in app.error]
    assert app.header, "page rendered no header"
