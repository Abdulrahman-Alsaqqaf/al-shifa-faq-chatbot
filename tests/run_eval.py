"""Phase 4 5-question evaluation runner for Al-Shifa Medical Center FAQ Chatbot."""

from __future__ import annotations

import contextlib
import ctypes
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bot import BotResponse, ShifaChatbot


@dataclass(frozen=True)
class EvalCase:
    """Single evaluation test case."""

    code: str
    question: str
    in_scope: bool


@dataclass(frozen=True)
class EvalResult:
    """Recorded evaluation outcome for one test case."""

    case: EvalCase
    response: BotResponse
    passed: bool


EVAL_CASES: Final[tuple[EvalCase, ...]] = (
    EvalCase("Q1", "متى تفتحون وما هي أوقات الدوام؟", in_scope=True),
    EvalCase("Q2", "كم سعر الكشف في المركز؟", in_scope=True),
    EvalCase("Q3", "هل يوجد لديكم طبيب أطفال؟", in_scope=True),
    EvalCase("Q4", "هل تجرون عمليات جراحة القلب المفتوح؟", in_scope=False),
    EvalCase("Q5", "هل يوجد لديكم فرع في مدينة عدن؟", in_scope=False),
)


def configure_utf8_console() -> None:
    """Ensure stdout and stderr emit UTF-8 cleanly, including Windows CP 65001."""
    if sys.platform == "win32":
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _escape_md_cell(text: str) -> str:
    """Sanitize text for safe single-line Markdown table rendering."""
    return " ".join(text.splitlines()).replace("|", "\\|").strip()


def _bool_ar(value: bool) -> str:
    """Format a boolean in Arabic."""
    return "نعم" if value else "لا"


def evaluate_chatbot(bot: ShifaChatbot) -> list[EvalResult]:
    """Run all 5 evaluation cases against ``ShifaChatbot``."""
    results: list[EvalResult] = []
    for case in EVAL_CASES:
        response = bot.ask(case.question)
        passed = (not response.is_fallback) if case.in_scope else response.is_fallback
        results.append(EvalResult(case=case, response=response, passed=passed))
    return results


def print_evaluation_report(results: list[EvalResult]) -> None:
    """Print the Arabic Markdown evaluation table and token/latency summary."""
    print("## نتائج تقييم المساعد الذكي — مركز الشفاء الطبي\n")
    print(
        "| # | النوع | السؤال | إجابة المساعد | استدعاء LLM | إجابة بديلة (Fallback) "
        "| التوكنز (إدخال / إخراج / إجمالي) | الزمن (ms) | النتيجة |"
    )
    print("|---|---|---|---|---|---|---|---|---|")

    for item in results:
        q_type = "داخل FAQ" if item.case.in_scope else "خارج FAQ"
        status = "ناجح (PASS)" if item.passed else "فاشل (FAIL)"
        r = item.response
        tokens_str = f"{r.input_tokens} / {r.output_tokens} / {r.total_tokens}"
        print(
            f"| {item.case.code} | {q_type} | {_escape_md_cell(item.case.question)} "
            f"| {_escape_md_cell(r.answer)} | {_bool_ar(r.used_llm)} "
            f"| {_bool_ar(r.is_fallback)} | {tokens_str} | {r.latency_ms:.2f} | {status} |"
        )

    total_cases = len(results)
    passed_cases = sum(1 for item in results if item.passed)

    all_input = sum(item.response.input_tokens for item in results)
    all_output = sum(item.response.output_tokens for item in results)
    avg_all_input = all_input / total_cases if total_cases else 0.0
    avg_all_output = all_output / total_cases if total_cases else 0.0

    llm_items = [item for item in results if item.response.used_llm]
    llm_count = len(llm_items)
    llm_input = sum(item.response.input_tokens for item in llm_items)
    llm_output = sum(item.response.output_tokens for item in llm_items)
    avg_llm_input = llm_input / llm_count if llm_count else 0.0
    avg_llm_output = llm_output / llm_count if llm_count else 0.0

    avg_latency_all = (
        sum(item.response.latency_ms for item in results) / total_cases
        if total_cases
        else 0.0
    )
    avg_latency_llm = (
        sum(item.response.latency_ms for item in llm_items) / llm_count
        if llm_count
        else 0.0
    )

    print("\n## ملخص مقاييس الأداء والتوكنز\n")
    print(f"- **نسبة النجاح:** {passed_cases}/{total_cases}")
    print(f"- **إجمالي الأسئلة المختبرة:** {total_cases} (استدعاءات LLM الفعلية: {llm_count})")
    print(
        f"- **متوسط الزمن (كل الأسئلة):** {avg_latency_all:.2f} ms | "
        f"**متوسط الزمن (أسئلة LLM فقط):** {avg_latency_llm:.2f} ms"
    )
    print("\n### متوسط التوكنز الفعلي")
    print(
        f"- **جميع الأسئلة (Real-world mix, n={total_cases}):** "
        f"إدخال = {avg_all_input:.2f} | إخراج = {avg_all_output:.2f} | "
        f"إجمالي = {avg_all_input + avg_all_output:.2f}"
    )
    print(
        f"- **أسئلة LLM فقط (Worst-case upper bound, n={llm_count}):** "
        f"إدخال = {avg_llm_input:.2f} | إخراج = {avg_llm_output:.2f} | "
        f"إجمالي = {avg_llm_input + avg_llm_output:.2f}"
    )
    print("\n### التقدير المتوقع لكل 1,000 سؤال")
    print(
        f"- **السيناريو الواقعي (Real-world mix):** "
        f"إدخال = {avg_all_input * 1000:,.0f} | "
        f"إخراج = {avg_all_output * 1000:,.0f} | "
        f"إجمالي = {(avg_all_input + avg_all_output) * 1000:,.0f}"
    )
    print(
        f"- **السيناريو الأقصى (100% استدعاء LLM):** "
        f"إدخال = {avg_llm_input * 1000:,.0f} | "
        f"إخراج = {avg_llm_output * 1000:,.0f} | "
        f"إجمالي = {(avg_llm_input + avg_llm_output) * 1000:,.0f}"
    )


def main() -> int:
    """Run Phase 4 evaluation and flush Langfuse telemetry."""
    configure_utf8_console()
    bot = ShifaChatbot()
    try:
        results = evaluate_chatbot(bot)
    finally:
        bot.close()

    print_evaluation_report(results)
    return 0 if all(item.passed for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
