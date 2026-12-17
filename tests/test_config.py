import pytest

import config
import webapp


def test_version_is_2_0():
    assert config.VERSION == "2.0"


def test_validate_config_reports_required_settings(monkeypatch):
    monkeypatch.setattr(config, "_CONFIG_ERRORS", {})
    monkeypatch.setattr(config, "VK_TOKEN", "")
    monkeypatch.setattr(config, "GROUP_ID", 0)
    monkeypatch.setattr(config, "ALLOWED_USERS", [])
    monkeypatch.setattr(config, "COORDINATORS", [])
    monkeypatch.setattr(config, "BONUS_USERS", [])
    monkeypatch.setattr(config, "WEB_PORT", 70000)
    monkeypatch.setattr(config, "BIRTHDAY_HOUR", 24)
    monkeypatch.setattr(config, "BIRTHDAY_CHAT_ID", 0)
    monkeypatch.setattr(config, "WEB_URL", "ftp://bad")
    with pytest.raises(config.ConfigError) as excinfo:
        config.validate_config()
    message = str(excinfo.value)
    for name in ("VK_TOKEN", "GROUP_ID", "ALLOWED_USERS", "WEB_PORT", "BIRTHDAY_HOUR", "WEB_URL"):
        assert name in message
    assert "Проверьте .env" in message


def test_validate_config_accepts_valid_minimal_settings(monkeypatch):
    monkeypatch.setattr(config, "_CONFIG_ERRORS", {})
    monkeypatch.setattr(config, "VK_TOKEN", "token")
    monkeypatch.setattr(config, "GROUP_ID", 123)
    monkeypatch.setattr(config, "ALLOWED_USERS", [1])
    monkeypatch.setattr(config, "COORDINATORS", [1])
    monkeypatch.setattr(config, "BONUS_USERS", [1])
    monkeypatch.setattr(config, "WEB_PORT", 8000)
    monkeypatch.setattr(config, "BIRTHDAY_HOUR", 9)
    monkeypatch.setattr(config, "BIRTHDAY_CHAT_ID", 2000000001)
    monkeypatch.setattr(config, "WEB_URL", "http://127.0.0.1:8000")
    config.validate_config()


def test_ids_env_marks_bad_tokens_instead_of_crashing(monkeypatch):
    monkeypatch.setattr(config, "_CONFIG_ERRORS", {})
    monkeypatch.setenv("BAD_IDS", "1, ++2, -3, abc, 4")
    assert config._ids_env("BAD_IDS") == [1, 4]
    assert "BAD_IDS" in config._CONFIG_ERRORS
    assert "++2" in config._CONFIG_ERRORS["BAD_IDS"]


def test_generated_web_token_is_logged(monkeypatch, caplog):
    assert webapp.ensure_web_token("configured-token") == "configured-token"
    with caplog.at_level("WARNING"):
        generated = webapp.ensure_web_token("")
    assert len(generated) >= 24
    assert generated in caplog.text
