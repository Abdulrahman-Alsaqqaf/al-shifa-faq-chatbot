"""Development preview isolation and chat input boundaries."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from server import ChatRequest, app


def test_preview_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("SHIFA_UI_PREVIEW", raising=False)
    assert TestClient(app).get("/dev/ui").status_code == 404


def test_preview_is_explicitly_enabled(monkeypatch):
    monkeypatch.setenv("SHIFA_UI_PREVIEW", "1")
    response = TestClient(app).get("/dev/ui")
    assert response.status_code == 200
    assert "/static/dev-fixtures.js" in response.text
    assert "/static/dev-fixtures.js" not in TestClient(app).get("/").text


def test_chat_rejects_overlong_questions():
    assert ChatRequest(question="س" * 2000).question
    with pytest.raises(ValidationError):
        ChatRequest(question="س" * 2001)
