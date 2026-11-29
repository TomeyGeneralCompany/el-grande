import pytest
from sqlalchemy import select

from app.models import AppSetting
import app.ai_classifier as ai_classifier


def _add_setting(session, key, value):
    session.add(AppSetting(key=key, value=value))


@pytest.mark.asyncio
async def test_classifier_uses_only_local_qwen_controller(session, monkeypatch):
    _add_setting(session, "ai_reply_classifier_enabled", "true")
    _add_setting(session, "ai_reply_classifier_provider", "el_grande_qwen")
    _add_setting(session, "ai_reply_classifier_model", "qwen3:4b")
    await session.commit()

    calls = []
    def fake_completion(**kwargs):
        calls.append(kwargs)
        return {"label": "interested"}

    monkeypatch.setattr(ai_classifier, "complete_json", fake_completion)
    result = await ai_classifier.classify_reply(session, "Hi, tell me more.")

    assert result == "interested"
    assert len(calls) == 1
    assert calls[0]["service"] == "quickly"
    assert calls[0]["operation"] == "classify_email_reply"
    assert calls[0]["output_schema"]["properties"]["label"]["enum"] == list(ai_classifier.LABELS)
