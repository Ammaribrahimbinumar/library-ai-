from __future__ import annotations

import install_ai


def test_installer_helper_waits_until_ai_is_ready(monkeypatch, capsys):
    states = iter([
        {"status": "downloading_model", "stage": "Downloading model", "percent": 40, "message": ""},
        {"status": "ready", "stage": "AI ready", "percent": 100, "message": "", "model_ready": True},
    ])
    monkeypatch.setattr(install_ai, "start_setup", lambda: {})
    monkeypatch.setattr(install_ai, "setup_status", lambda: next(states))
    monkeypatch.setattr(install_ai.time, "sleep", lambda _seconds: None)

    assert install_ai.main() == 0
    assert "completed successfully" in capsys.readouterr().out


def test_installer_helper_reports_setup_failure(monkeypatch, capsys):
    monkeypatch.setattr(install_ai, "start_setup", lambda: {})
    monkeypatch.setattr(
        install_ai,
        "setup_status",
        lambda: {"status": "error", "stage": "AI setup needs attention",
                 "message": "Retry later", "error": "Network unavailable"},
    )

    assert install_ai.main() == 1
    output = capsys.readouterr().out
    assert "Network unavailable" in output
    assert "retry from LibraryAI" in output
