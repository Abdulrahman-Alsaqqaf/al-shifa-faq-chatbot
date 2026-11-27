"""Agentic FAQ chatbot engine with Gemini tool calling for Al-Shifa Medical Center."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from langfuse import Langfuse, get_client, observe

from src.retriever import DEFAULT_FAQ_PATH, ArabicFAQRetriever, RetrievalResult

DEFAULT_GEMINI_MODEL: Final[str] = "gemini-3.5-flash-lite"
NOT_FOUND_MARKER: Final[str] = "NOT_FOUND"
MAX_TOOL_TURNS: Final[int] = 5
_TRANSIENT_STATUS_CODES: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})
_RETRY_BACKOFF_SECONDS: Final[tuple[float, ...]] = (1.0, 2.0)


class _TransientOverloadError(Exception):
    """Raised when Gemini remains unavailable after transient error retries."""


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
            f"[{idx}] (ID: {result.faq.id} | التصنيف: {result.faq.category} | "
            f"التطابق: {result.score:.3f})\n"
            f"السؤال: {result.faq.question}\n"
            f"الإجابة: {result.faq.answer}"
        )
    return "\n\n".join(blocks)


def _build_system_instruction(center_name: str, city: str, fallback_message: str) -> str:
    """Build strict Arabic agentic system instruction grounded in ``data/faq.json``."""
    return (
        f'أنت المساعد الذكي الرسمي لـ "{center_name}" في {city}.\n'
        "لديك أداتا بحث عن قاعدة معرفة المركز (`data/faq.json`): "
        "`search_faq` و`get_all_faq_questions`.\n"
        "قواعد صارمة يجب الالتزام بها في كل إجابة:\n"
        "1. قبل الإجابة عن أي سؤال، استدعِ أداة `search_faq` باستخدام كلمات مفتاحية واضحة "
        "باللغة العربية الفصحى.\n"
        "2. إذا كان سؤال المستخدم بالعامية أو غير مباشر (مثل: «هل تفتحوا يوم السبت» أو "
        "«بكم الكشفية»)، حوّله إلى كلمات فصحى مناسبة (مثل: «أوقات الدوام» أو «سعر الكشف») "
        "واستدعِ `search_faq`. للأسئلة المركبة يمكنك استدعاء `search_faq` أكثر من مرة، "
        "ويمكنك استخدام `get_all_faq_questions` لمعرفة الأسئلة المتوفرة إذا لم تجد تطابقًا مباشرًا.\n"
        "3. أجب باللغة العربية الفصحى الواضحة والمهذبة **حصريًا وفقط** من النتائج التي "
        "أعادتها الأدوات من `data/faq.json`. يُمنع منعًا باتًا اختلاق أو افتراض أو إضافة أي "
        "معلومة من خارج نتائج الأدوات.\n"
        "4. إذا لم تجد في البيانات المسترجعة إجابة صريحة ومباشرة لسؤال المستخدم، "
        f"أجب فقط بهذه الرسالة الحرفية دون أي زيادة:\n{fallback_message}"
    )


def _extract_usage_counts(response: types.GenerateContentResponse) -> tuple[int, int, int]:
    """Safely extract (input, output, total) token counts from a Gemini response."""
    usage = getattr(response, "usage_metadata", None)
    input_tokens = (getattr(usage, "prompt_token_count", None) or 0) if usage else 0
    output_tokens = (getattr(usage, "candidates_token_count", None) or 0) if usage else 0
    raw_total = getattr(usage, "total_token_count", None) if usage else None
    total_tokens = raw_total if raw_total is not None else input_tokens + output_tokens
    return int(input_tokens), int(output_tokens), int(total_tokens)


class ShifaChatbot:
    """Agentic Arabic FAQ chatbot using Gemini tool calling grounded in ``data/faq.json``."""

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
        meta = self.retriever.metadata
        self._system_instruction = _build_system_instruction(
            meta.center_name,
            meta.city,
            meta.fallback_message,
        )

    def _search_faq_entries(
        self,
        query: str,
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        """Search FAQ entries with strict threshold first, then a soft fallback threshold."""
        results = self.retriever.search(query, top_k=top_k)
        if not results:
            results = self.retriever.search(query, top_k=top_k, min_score=0.05)
        return results

    def search_faq(self, query: str) -> str:
        """Search the Al-Shifa Medical Center FAQ knowledge base for relevant answers."""
        results = self._search_faq_entries(query, top_k=5)
        if not results:
            return (
                "لم يتم العثور على نتائج مطابقة في قاعدة المعرفة لهذا البحث. "
                "جرّب البحث بكلمات عربية فصحى أخرى أو استدعِ get_all_faq_questions."
            )
        return format_faq_context(results)

    def get_all_faq_questions(self) -> str:
        """List all FAQ IDs, categories, and question titles available in the knowledge base."""
        lines = [
            f"[ID: {item.id}] ({item.category}) {item.question}"
            for item in self.retriever.faqs
        ]
        return "\n".join(lines)

    def _generate_with_retry(
        self,
        contents: list[Any],
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse:
        """Call Gemini with short exponential backoff on transient overload errors."""
        total_attempts = len(_RETRY_BACKOFF_SECONDS) + 1
        for attempt in range(total_attempts):
            try:
                return self.client.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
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
    def _run_agentic_turn(
        self,
        question: str,
        top_k: int,
    ) -> tuple[str, list[RetrievalResult], int, int, int]:
        """Run the Gemini tool-calling loop and log telemetry to Langfuse."""
        collected_matches: dict[int, RetrievalResult] = {}
        effective_top_k = max(top_k, 4)

        def search_faq(query: str) -> str:
            """ابحث في قاعدة الأسئلة الشائعة لمركز الشفاء الطبي باستخدام كلمات مفتاحية بالعربية الفصحى."""
            results = self._search_faq_entries(query, top_k=effective_top_k)
            for item in results:
                existing = collected_matches.get(item.faq.id)
                if existing is None or item.score > existing.score:
                    collected_matches[item.faq.id] = item
            if not results:
                return (
                    "لم يتم العثور على نتائج مطابقة في قاعدة المعرفة لهذا البحث. "
                    "جرّب البحث بكلمات عربية فصحى أخرى أو استدعِ get_all_faq_questions."
                )
            return format_faq_context(results)

        def get_all_faq_questions() -> str:
            """اعرض قائمة جميع الأسئلة وتصنيفاتها المتوفرة في قاعدة معرفة المركز."""
            return self.get_all_faq_questions()

        config = types.GenerateContentConfig(
            system_instruction=self._system_instruction,
            temperature=0.0,
            tools=[search_faq, get_all_faq_questions],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            ),
        )
        contents: list[Any] = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=question)],
            )
        ]

        total_input = 0
        total_output = 0
        total_tokens = 0
        raw_answer = ""

        try:
            for _ in range(MAX_TOOL_TURNS):
                response = self._generate_with_retry(contents, config)
                in_tok, out_tok, tot_tok = _extract_usage_counts(response)
                total_input += in_tok
                total_output += out_tok
                total_tokens += tot_tok

                function_calls = getattr(response, "function_calls", None) or []
                if not function_calls:
                    raw_answer = (getattr(response, "text", None) or "").strip()
                    break

                candidates = getattr(response, "candidates", None) or []
                if candidates and getattr(candidates[0], "content", None):
                    contents.append(candidates[0].content)

                response_parts: list[types.Part] = []
                for fc in function_calls:
                    fn_name = getattr(fc, "name", "")
                    fn_args = getattr(fc, "args", None) or {}
                    if fn_name == "search_faq":
                        tool_result = search_faq(str(fn_args.get("query", "")))
                    elif fn_name == "get_all_faq_questions":
                        tool_result = get_all_faq_questions()
                    else:
                        tool_result = f"أداة غير معروفة: {fn_name}"

                    response_parts.append(
                        types.Part.from_function_response(
                            name=fn_name,
                            response={"result": tool_result},
                        )
                    )

                contents.append(types.Content(role="user", parts=response_parts))
        except _TransientOverloadError as exc:
            self.langfuse.update_current_generation(
                model=self.model,
                input=question,
                level="ERROR",
                status_message=str(exc),
                usage_details={"input": 0, "output": 0, "total": 0},
            )
            raise

        sorted_matches = sorted(
            collected_matches.values(),
            key=lambda item: item.score,
            reverse=True,
        )
        self.langfuse.update_current_generation(
            model=self.model,
            input=question,
            output=raw_answer,
            usage_details={
                "input": total_input,
                "output": total_output,
                "total": total_tokens,
            },
        )
        return raw_answer, sorted_matches, total_input, total_output, total_tokens

    def ask(self, question: str, top_k: int = 4) -> BotResponse:
        """Answer a user question via Gemini agentic tool calling grounded in ``data/faq.json``."""
        start_time = time.perf_counter()
        cleaned_question = question.strip()
        if not cleaned_question:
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

        try:
            raw_answer, matched_faqs, input_tokens, output_tokens, total_tokens = (
                self._run_agentic_turn(cleaned_question, top_k=top_k)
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
                matched_faqs=[],
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                latency_ms=latency_ms,
            )

        latency_ms = (time.perf_counter() - start_time) * 1000.0
        fallback_msg = self.retriever.metadata.fallback_message
        is_fallback = (
            not raw_answer
            or NOT_FOUND_MARKER in raw_answer
            or fallback_msg in raw_answer
            or "لا تتوفر لدي معلومات حول هذا السؤال" in raw_answer
        )
        final_answer = fallback_msg if is_fallback else raw_answer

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
