import pytest

from app.config import Settings
from tests.test_health import make_client


def test_ui_settings_endpoint_reports_ambient_config():
    body = make_client().get("/api/settings").json()
    assert body == {
        "idle_seconds": 300,
        "dim_level": 0.8,
        "night": {"start": "21:00", "end": "07:00", "dim_level": 0.92},
    }


def test_defaults_are_sensible(monkeypatch):
    for name in ("KITTY_IDLE_MINUTES", "KITTY_DIM_LEVEL", "KITTY_NIGHT_START", "KITTY_NIGHT_END"):
        monkeypatch.delenv(name, raising=False)
    s = Settings.from_env()
    assert (s.idle_minutes, s.dim_level, s.night_start, s.night_end) == (5, 0.8, "21:00", "07:00")


def test_idle_can_be_fractional_and_zero_turns_it_off(monkeypatch):
    monkeypatch.setenv("KITTY_IDLE_MINUTES", "0.5")
    assert Settings.from_env().idle_minutes == 0.5
    monkeypatch.setenv("KITTY_IDLE_MINUTES", "0")
    assert Settings.from_env().idle_minutes == 0


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("KITTY_IDLE_MINUTES", "soon"),
        ("KITTY_IDLE_MINUTES", "-1"),
        ("KITTY_DIM_LEVEL", "1.5"),
        ("KITTY_NIGHT_DIM_LEVEL", "dark"),
        ("KITTY_NIGHT_START", "9pm"),
        ("KITTY_NIGHT_END", "25:00"),
        ("KITTY_NIGHT_START", "21:75"),
    ],
)
def test_bad_values_fail_at_startup_with_a_clear_message(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Settings.from_env()


def test_home_away_rules_default_to_ten_minutes_outside_and_a_day_inside(monkeypatch):
    from datetime import timedelta

    monkeypatch.delenv("KITTY_AWAY_GRACE_MINUTES", raising=False)
    monkeypatch.delenv("KITTY_NAP_HOURS", raising=False)
    rules = Settings.from_env().rules()
    assert rules.outside_grace == timedelta(minutes=10) and rules.nap_limit == timedelta(hours=24)


def test_home_away_rules_can_be_tuned(monkeypatch):
    from datetime import timedelta

    monkeypatch.setenv("KITTY_AWAY_GRACE_MINUTES", "2.5")
    monkeypatch.setenv("KITTY_NAP_HOURS", "36")
    rules = Settings.from_env().rules()
    assert rules.outside_grace == timedelta(minutes=2.5) and rules.nap_limit == timedelta(hours=36)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("KITTY_AWAY_GRACE_MINUTES", "-1"),
        ("KITTY_AWAY_GRACE_MINUTES", "soon"),
        ("KITTY_NAP_HOURS", "9999"),
    ],
)
def test_bad_home_away_values_fail_at_startup(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        Settings.from_env()
