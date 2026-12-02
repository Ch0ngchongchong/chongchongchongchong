# 정리기 고르기 (app/services/structurer.py)
# 다른 테스트는 conftest.py에서 STRUCTURER=rule로 고정하므로,
# 기본값은 이 파일에서 확인한다.
# 실제 OpenAI는 부르지 않는다 (OpenAI 클라이언트는 만들기만 하고 요청은 보내지 않음).

import logging

import pytest

from app.services.structurer import (
    OpenAIStructurer,
    RuleBasedStructurer,
    check_structurer_setup,
    get_structurer,
)


def test_openai_is_default_when_api_key_is_set(monkeypatch):
    # STRUCTURER를 주지 않고 OpenAI 키가 있으면 LLM 정리기를 쓴다
    monkeypatch.delenv("STRUCTURER", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert isinstance(get_structurer(), OpenAIStructurer)


def test_rule_is_default_without_api_key(monkeypatch):
    # 키가 없으면 LLM을 부를 수 없으니 규칙 방식으로 돈다
    monkeypatch.delenv("STRUCTURER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert isinstance(get_structurer(), RuleBasedStructurer)


def test_structurer_setting_wins_over_api_key(monkeypatch):
    monkeypatch.setenv("STRUCTURER", "rule")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert isinstance(get_structurer(), RuleBasedStructurer)


def test_unknown_structurer_is_rejected(monkeypatch):
    monkeypatch.setenv("STRUCTURER", "claude")
    with pytest.raises(RuntimeError):
        get_structurer()


def test_rule_structurer_warns_at_startup(monkeypatch, caplog):
    monkeypatch.delenv("STRUCTURER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with caplog.at_level(logging.WARNING, logger="app.services.structurer"):
        check_structurer_setup()
    assert "정리기 rule" in caplog.text


def test_openai_without_key_warns_at_startup(monkeypatch, caplog):
    monkeypatch.setenv("STRUCTURER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with caplog.at_level(logging.WARNING, logger="app.services.structurer"):
        check_structurer_setup()
    assert "OPENAI_API_KEY" in caplog.text


def test_openai_with_key_is_quiet_at_startup(monkeypatch, caplog):
    monkeypatch.delenv("STRUCTURER", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with caplog.at_level(logging.WARNING, logger="app.services.structurer"):
        check_structurer_setup()
    assert caplog.text == ""
