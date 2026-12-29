from libraryai import ai_provider


def test_provider_settings_default_to_local(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_provider, "_settings_path", lambda: tmp_path / "ai_provider.json")
    assert ai_provider.provider_settings()["provider"] == "local"
    assert ai_provider.provider_settings()["has_api_key"] is False


def test_save_gemini_provider_requires_key(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_provider, "_settings_path", lambda: tmp_path / "ai_provider.json")
    try:
        ai_provider.save_provider_settings("gemini")
    except ValueError as exc:
        assert "API key" in str(exc)
    else:
        raise AssertionError("Gemini mode must require an API key")


def test_save_and_read_provider_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_provider, "_settings_path", lambda: tmp_path / "ai_provider.json")
    saved = ai_provider.save_provider_settings("hybrid", api_key="test-secret")
    assert saved["provider"] == "hybrid"
    assert saved["has_api_key"] is True
    raw = (tmp_path / "ai_provider.json").read_text(encoding="utf-8")
    assert "test-secret" not in raw
    assert "api_key" in raw
    assert ai_provider._api_key() == "test-secret"
