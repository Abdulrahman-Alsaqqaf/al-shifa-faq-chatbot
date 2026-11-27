"""Unit and integration tests for the agentic tool-calling ShifaChatbot."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from google.genai import errors as genai_errors

from src.bot import ShifaChatbot


def test_search_faq_finds_working_hours_for_saturday_colloquial_query() -> None:
    """Verify search_faq retrieves Saturday working hours even for colloquial phrasing."""
    bot = ShifaChatbot(api_key="test-key")
    try:
        result = bot.search_faq("هل تفتحوا يوم السبت")
        assert "السبت" in result
        assert "8:00" in result
    finally:
        bot.close()


def test_agentic_tool_calling_answers_saturday_question_via_tool_loop() -> None:
    """Verify ShifaChatbot.ask executes search_faq tool calls and aggregates usage."""
    bot = ShifaChatbot(api_key="test-key")
    try:
        turn1 = SimpleNamespace(
            function_calls=[
                SimpleNamespace(name="search_faq", args={"query": "أوقات الدوام يوم السبت"})
            ],
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(role="model", parts=[])
                )
            ],
            text="",
            usage_metadata=SimpleNamespace(
                prompt_token_count=120,
                candidates_token_count=15,
                total_token_count=135,
            ),
        )
        turn2 = SimpleNamespace(
            function_calls=[],
            candidates=[SimpleNamespace(content=None)],
            text="نعم، يستقبل مركز الشفاء الطبي المراجعين من السبت إلى الخميس من 8:00 صباحًا حتى 1:30 ظهرًا ومن 4:00 عصرًا حتى 9:30 مساءً.",
            usage_metadata=SimpleNamespace(
                prompt_token_count=200,
                candidates_token_count=35,
                total_token_count=235,
            ),
        )

        with patch.object(bot.client.models, "generate_content", side_effect=[turn1, turn2]):
            res = bot.ask("هل تفتحوا يوم السبت")

        assert res.used_llm is True
        assert res.is_fallback is False
        assert "السبت" in res.answer
        assert res.matched_faqs
        assert res.matched_faqs[0].faq.id == 1
        assert res.input_tokens == 320
        assert res.output_tokens == 50
        assert res.total_tokens == 370
    finally:
        bot.close()


def test_ask_handles_empty_input_and_fallback_and_503_retry() -> None:
    """Verify blank queries skip LLM, fallback is detected, and 503 retries cleanly."""
    bot = ShifaChatbot(api_key="test-key")
    try:
        empty_res = bot.ask("   ")
        assert empty_res.used_llm is False
        assert empty_res.is_fallback is True
        assert empty_res.total_tokens == 0

        not_found_turn = SimpleNamespace(
            function_calls=[],
            candidates=[],
            text="NOT_FOUND",
            usage_metadata=SimpleNamespace(
                prompt_token_count=100,
                candidates_token_count=2,
                total_token_count=102,
            ),
        )
        with patch.object(bot.client.models, "generate_content", return_value=not_found_turn):
            fb_res = bot.ask("هل يوجد فرع في عدن؟")
        assert fb_res.used_llm is True
        assert fb_res.is_fallback is True
        assert "01-456789" in fb_res.answer

        err_503 = genai_errors.ServerError(503, {"error": {"message": "overloaded"}})
        with patch("src.bot.time.sleep") as mock_sleep, patch.object(
            bot.client.models,
            "generate_content",
            side_effect=[err_503, err_503, err_503],
        ):
            overload_res = bot.ask("هل تفتحوا يوم السبت")
        assert mock_sleep.call_count == 2
        assert overload_res.used_llm is True
        assert overload_res.is_fallback is True
        assert overload_res.total_tokens == 0
        assert "01-456789" in overload_res.answer
    finally:
        bot.close()
