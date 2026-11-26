"""Two-layer anti-hallucination FAQ chatbot engine for Al-Shifa Medical Center."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from langfuse import Langfuse, get_client, observe

from src.retriever import DEFAULT_FAQ_PATH, ArabicFAQRetriever, RetrievalResult

DEFAULT_GEMINI_MODEL: Final[str] = "gemini-3.5-flash-lite"
NOT_FOUND_MARKER: Final[str] = "NOT_FOUND"
_TRANSIENT_STATUS_CODES: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})
_RETRY_BACKOFF_SECONDS: Final[tuple[float, ...]] = (1.0, 2.0)


class _TransientOverloadError(Exception):
    """Raised when Gemini remains unavailable after transient error retries."""

_SYSTEM_INSTRUCTION: Final[str] = (
    'أنت المساعد الرسمي لـ "مركز الشفاء الطبي" في صنعاء.\n'
    "أجب باللغة العربية الفصحى الواضحة والمهذبة، بالاعتماد الحصري والتام على "
    "سياق الأسئلة الشائعة المرفق فقط.\n"
    "يُمنع منعًا باتًا اختلاق أي معلومة أو افتراضها أو الاستنتاج من خارج السياق المرفق.\n"
    "إذا لم يحتوِ السياق المرفق على إجابة صريحة ومباشرة لسؤال المستخدم، "
    f"اكتب فقط هذه الكلمة دون أي نص إضافي: {NOT_FOUND_MARKER}"
)


@dataclass(frozen=True)
class BotResponse:
    """Structured response produced by ``ShifaChatbot.ask``."""

    answer: str
    used_llm: bool
    is_fallback: bool
    matched_faqs: list[RetrievalResult]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: float


def format_faq_context(results: list[RetrievalResult]) -> str:
    """Format retrieved FAQ items into numbered Arabic context blocks."""
    blocks: list[str] = []
    for idx, result in enumerate(results, start=1):
        blocks.append(
            f"[{idx}] السؤال: {result.faq.question}\n"
            f"الإجابة: {result.faq.answer}"
        )
    return "\n\n".join(blocks)


class ShifaChatbot:
    """Arabic FAQ chatbot with local TF-IDF gate and grounded Gemini generation."""

    def __init__(
        self,
        faq_path: str | Path = DEFAULT_FAQ_PATH,
        api_key: str | None = None,
        model: str = DEFAULT_GEMINI_MODEL,
        min_score: float = 0.15,
    ) -> None:
        load_dotenv()
        resolved_api_key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        if not resolved_api_key:
            raise ValueError(
                "Missing GEMINI_API_KEY. Set it in .env or pass api_key explicitly."
            )

        self.retriever = ArabicFAQRetriever.from_file(faq_path, min_score=min_score)
        self.model = model
        self.client = genai.Client(
            api_key=resolved_api_key,
            http_options={"api_version": "v1beta"},
        )
        self.langfuse: Langfuse = get_client()

    def _generate_with_retry(self, prompt: str) -> types.GenerateContentResponse:
        """Call Gemini with short exponential backoff on transient overload errors."""
        total_attempts = len(_RETRY_BACKOFF_SECONDS) + 1
        for attempt in range(total_attempts):
            try:
                return self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=_SYSTEM_INSTRUCTION,
                        temperature=0.0,
                    ),
                )
            except genai_errors.APIError as exc:
                is_transient = (
                    isinstance(exc, genai_errors.ServerError)
                    or exc.code in _TRANSIENT_STATUS_CODES
                )
                if not is_transient:
                    raise
                if attempt < len(_RETRY_BACKOFF_SECONDS):
                    time.sleep(_RETRY_BACKOFF_SECONDS[attempt])
                else:
                    raise _TransientOverloadError(exc.message or str(exc)) from exc

        raise _TransientOverloadError("Exhausted retry attempts.")

    @observe(
        as_type="generation",
        name="shifa-faq-answer",
        capture_input=False,
        capture_output=False,
    )
    def _generate_grounded_answer(self, prompt: str) -> tuple[str, int, int, int]:
        """Generate a grounded answer from Gemini and log telemetry to Langfuse."""
        try:
            response = self._generate_with_retry(prompt)
        except _TransientOverloadError as exc:
            self.langfuse.update_current_generation(
                model=self.model,
                input=prompt,
                level="ERROR",
                status_message=str(exc),
                usage_details={"input": 0, "output": 0, "total": 0},
            )
            raise

        raw_answer = (response.text or "").strip()
        usage = response.usage_metadata
        input_tokens = (usage.prompt_token_count or 0) if usage else 0
        output_tokens = (usage.candidates_token_count or 0) if usage else 0
        total_tokens = (
            usage.total_token_count
            if usage and usage.total_token_count is not None
            else input_tokens + output_tokens
        )

        self.langfuse.update_current_generation(
            model=self.model,
            input=prompt,
            output=raw_answer,
            usage_details={
                "input": input_tokens,
                "output": output_tokens,
                "total": total_tokens,
            },
        )
        return raw_answer, input_tokens, output_tokens, total_tokens

    def ask(self, question: str, top_k: int = 3) -> BotResponse:
        """Answer a user question using Layer 1 retrieval gate and Layer 2 LLM."""
        start_time = time.perf_counter()
        matched_faqs = self.retriever.search(question, top_k=top_k)

        # Layer 1: Local retrieval gate prevents unnecessary or out-of-scope LLM calls.
        if not matched_faqs:
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            return BotResponse(
                answer=self.retriever.metadata.fallback_message,
                used_llm=False,
                is_fallback=True,
                matched_faqs=[],
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                latency_ms=latency_ms,
            )

        # Layer 2: Strictly grounded generation from retrieved FAQ context.
        context = format_faq_context(matched_faqs)
        prompt = (
            f"سياق الأسئلة الشائعة:\n{context}\n\n"
            f"سؤال المستخدم: {question.strip()}"
        )
        try:
            raw_answer, input_tokens, output_tokens, total_tokens = (
                self._generate_grounded_answer(prompt)
            )
        except _TransientOverloadError:
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            meta = self.retriever.metadata
            overload_msg = (
                "عذرًا، تشهد خدمة الذكاء الاصطناعي ضغطًا مؤقتًا حاليًا. "
                f"يرجى المحاولة بعد قليل أو التواصل مع {meta.center_name} "
                f"مباشرة على الرقم: {meta.contact_phone}."
            )
            return BotResponse(
                answer=overload_msg,
                used_llm=True,
                is_fallback=True,
                matched_faqs=matched_faqs,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                latency_ms=latency_ms,
            )

        latency_ms = (time.perf_counter() - start_time) * 1000.0

        is_fallback = not raw_answer or NOT_FOUND_MARKER in raw_answer
        final_answer = (
            self.retriever.metadata.fallback_message if is_fallback else raw_answer
        )

        return BotResponse(
            answer=final_answer,
            used_llm=True,
            is_fallback=is_fallback,
            matched_faqs=matched_faqs,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
        )

    def close(self) -> None:
        """Flush buffered Langfuse telemetry before shutdown."""
        self.langfuse.flush()
