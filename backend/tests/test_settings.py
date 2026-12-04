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


def test_the_gap_defaults_to_ten_minutes(monkeypatch):
    from datetime import timedelta

    monkeypatch.delenv("KITTY_GAP_MINUTES", raising=False)
    assert Settings.from_env().rules().gap == timedelta(minutes=10)


def test_the_gap_can_be_tuned(monkeypatch):
    from datetime import timedelta

    monkeypatch.setenv("KITTY_GAP_MINUTES", "2.5")
    assert Settings.from_env().rules().gap == timedelta(minutes=2.5)


@pytest.mark.parametrize("value", ["-1", "soon", "99999"])
def test_a_bad_gap_fails_at_startup_with_a_clear_message(monkeypatch, value):
    monkeypatch.setenv("KITTY_GAP_MINUTES", value)
    with pytest.raises(ValueError, match="KITTY_GAP_MINUTES"):
        Settings.from_env()


def test_the_push_contact_defaults_to_the_project_page_and_accepts_mailto_or_https(monkeypatch):
    monkeypatch.delenv("KITTY_PUSH_CONTACT", raising=False)
    assert Settings.from_env().push_contact.startswith("https://")
    monkeypatch.setenv("KITTY_PUSH_CONTACT", "mailto:me@example.com")
    assert Settings.from_env().push_contact == "mailto:me@example.com"


@pytest.mark.parametrize("value", ["me@example.com", "http://example.com", "ftp://x", ""])
def test_a_malformed_push_contact_fails_at_startup(monkeypatch, value):
    monkeypatch.setenv("KITTY_PUSH_CONTACT", value)
    with pytest.raises(ValueError, match="KITTY_PUSH_CONTACT"):
        Settings.from_env()
