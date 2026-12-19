"""Preferred Kroger location IDs must survive the user_settings round-trip.

Bug: ``_load_preferences`` int()-coerced every all-digit value, so the stored
"03400357" came back as 3400357 and every deals/product search 400'd.
"""

import pytest

from kroger_mcp.analytics.database import get_db_connection
from kroger_mcp.auth.dependencies import default_user_id
from kroger_mcp.tools.shared import get_preferred_location_id, set_preferred_location_id


def _clear() -> None:
    conn = get_db_connection()
    try:
        conn.execute(
            "DELETE FROM user_settings WHERE user_id = ? AND setting_key = ?",
            (default_user_id(), "preferred_location_id"),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def _isolate():
    _clear()
    yield
    _clear()


def test_leading_zero_location_id_round_trips_as_string():
    set_preferred_location_id("03400357", user_id=default_user_id())
    assert get_preferred_location_id(default_user_id()) == "03400357"


def test_already_truncated_location_id_is_repadded():
    """Rows the old loader re-saved without the zero must still work."""
    set_preferred_location_id("3400357", user_id=default_user_id())
    assert get_preferred_location_id(default_user_id()) == "03400357"
