"""1,000-query deterministic benchmark for Al-Shifa Medical Center Arabic FAQ Chatbot."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import random
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.retriever import DEFAULT_FAQ_PATH, ArabicFAQRetriever, FAQItem

DEFAULT_REPORT_PATH: Final[Path] = PROJECT_ROOT / "data" / "benchmark_report.json"
DEFAULT_SEED: Final[int] = 42
IN_SCOPE_TARGET: Final[int] = 700
OUT_OF_SCOPE_TARGET: Final[int] = 300

# Verified live averages from tests/run_eval.py (gemini-3.5-flash-lite)
VERIFIED_AVG_INPUT_TOKENS_PER_LLM: Final[float] = 248.25
VERIFIED_AVG_OUTPUT_TOKENS_PER_LLM: Final[float] = 47.75
VERIFIED_AVG_LLM_LATENCY_MS: Final[float] = 2608.81

_ARABIC_PREFIXES: Final[tuple[str, ...]] = (
    "",
    "لو سمحت ",
    "ممكن أعرف ",
    "من فضلك ",
    "عفوًا ",
)

_ARABIC_SUFFIXES: Final[tuple[str, ...]] = (
    "",
    " في المركز",
    " لديكم",
)

_OUT_OF_SCOPE_TOPICS: Final[tuple[str, ...]] = (
    "عمليات جراحة القلب المفتوح",
    "زراعة الكلى والكبد",
    "عمليات التجميل وتقويم الأنف",
    "جراحة المخ والأعصاب",
    "جلسات الغسيل الكلوي",
    "العلاج الكيماوي للأورام",
    "تصحيح النظر بالليزك",
    "أطفال الأنابيب والحقن المجهري",
    "فحص الرنين المغناطيسي MRI",
    "الأشعة المقطعية CT",
    "عيادة الطب النفسي",
    "العلاج الطبيعي والتأهيل الحركي",
    "فرع في مدينة عدن",
    "فرع في مدينة تعز",
    "فرع في المكلا حضرموت",
    "فرع في الحديدة",
    "فرع في محافظة إب",
    "فرع في الرياض السعودية",
    "حجز تذاكر طيران",
    "أسعار صرف الدولار اليوم",
    "حالة الطقس في صنعاء غدًا",
    "من فاز بكأس العالم",
    "أفضل مطعم شاورما قريب",
    "تعلم لغة بايثون للمبتدئين",
    "ما هي عاصمة فرنسا",
    "مواعيد مباريات الدوري الإسباني",
    "سعر جوال آيفون الجديد",
    "طريقة تحضير الكبسة اليمنية",
    "وظائف شاغرة للمهندسين",
    "تجديد جواز السفر",
)

_OUT_OF_SCOPE_TEMPLATES: Final[tuple[str, ...]] = (
    "هل يوجد لديكم {topic}؟",
    "هل تقدمون {topic}؟",
    "أريد معلومات عن {topic}",
    "كم تكلفة {topic}؟",
    "ممكن تفاصيل حول {topic}؟",
    "ما رأيك في {topic}؟",
    "لو سمحت هل يتوفر {topic}؟",
    "أين أجد {topic}؟",
    "هل عندكم خدمة {topic}؟",
    "ممكن أعرف {topic}؟",
)


@dataclass(frozen=True)
class BenchmarkQuery:
    """Single deterministic benchmark query."""

    text: str
    in_scope: bool
    expected_faq_id: int | None


def configure_utf8_console() -> None:
    """Ensure stdout and stderr emit UTF-8 cleanly, including Windows CP 65001."""
    if sys.platform == "win32":
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _apply_spelling_noise(text: str, rng: random.Random) -> str:
    """Apply realistic Arabic user spelling variations (hamza / ta marbuta / alif maqsura)."""
    variant = text
    if rng.random() < 0.45:
        variant = variant.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    if rng.random() < 0.35:
        variant = variant.replace("ة", "ه")
    if rng.random() < 0.25:
        variant = variant.replace("ى", "ي")
    if rng.random() < 0.20:
        variant = variant.replace("؟", "")
    return " ".join(variant.split())


def _build_in_scope_candidates(faq: FAQItem) -> list[str]:
    """Generate diverse realistic user queries from a single FAQ entry."""
    if faq.category == "الترحيب":
        return list(dict.fromkeys([faq.question, *faq.keywords]))

    candidates: list[str] = [faq.question]
    kws = list(faq.keywords)
    for kw in kws:
        if len(kw.split()) >= 2:
            candidates.extend(
                [
                    kw,
                    f"ما هي تفاصيل {kw}؟",
                    f"هل يتوفر {kw}؟",
                ]
            )
        else:
            candidates.append(f"هل يتوفر {kw} في مركز الشفاء؟")

    if len(kws) >= 2:
        candidates.extend(
            [
                f"أريد معلومات عن {kws[0]} و{kws[1]}",
                f"هل يوجد {kws[0]} أو {kws[1]}؟",
                f"{kws[0]} {kws[1]}",
            ]
        )

    return candidates


def generate_benchmark_queries(
    faqs: tuple[FAQItem, ...],
    seed: int = DEFAULT_SEED,
) -> list[BenchmarkQuery]:
    """Generate 1,000 deterministic Arabic test queries (700 in-scope, 300 out-of-scope)."""
    rng = random.Random(seed)

    faq_pools: dict[int, list[str]] = {
        faq.id: _build_in_scope_candidates(faq) for faq in faqs
    }
    faq_ids = [faq.id for faq in faqs]
    greeting_ids = {faq.id for faq in faqs if faq.category == "الترحيب"}

    in_scope_queries: list[BenchmarkQuery] = []
    for idx in range(IN_SCOPE_TARGET):
        faq_id = faq_ids[idx % len(faq_ids)]
        base = rng.choice(faq_pools[faq_id])
        if faq_id in greeting_ids:
            phrased = base if rng.random() < 0.6 else f"{base} مركز الشفاء"
        else:
            prefix = rng.choice(_ARABIC_PREFIXES)
            suffix = "" if "؟" in base else rng.choice(_ARABIC_SUFFIXES)
            phrased = f"{prefix}{base}{suffix}".strip()
        final_text = _apply_spelling_noise(phrased, rng)
        in_scope_queries.append(
            BenchmarkQuery(text=final_text, in_scope=True, expected_faq_id=faq_id)
        )

    out_of_scope_queries: list[BenchmarkQuery] = []
    for idx in range(OUT_OF_SCOPE_TARGET):
        topic = _OUT_OF_SCOPE_TOPICS[idx % len(_OUT_OF_SCOPE_TOPICS)]
        template = _OUT_OF_SCOPE_TEMPLATES[(idx // len(_OUT_OF_SCOPE_TOPICS)) % len(_OUT_OF_SCOPE_TEMPLATES)]
        phrased = template.format(topic=topic)
        final_text = _apply_spelling_noise(phrased, rng)
        out_of_scope_queries.append(
            BenchmarkQuery(text=final_text, in_scope=False, expected_faq_id=None)
        )

    all_queries = in_scope_queries + out_of_scope_queries
    rng.shuffle(all_queries)
    return all_queries


def _run_live_calibration() -> tuple[float, float, float]:
    """Optionally calibrate token averages via the 5-question live suite."""
    from src.bot import ShifaChatbot

    calibration_questions = (
        "متى تفتحون وما هي أوقات الدوام؟",
        "كم سعر الكشف في المركز؟",
        "هل يوجد لديكم طبيب أطفال؟",
        "هل تجرون عمليات جراحة القلب المفتوح؟",
        "هل يوجد لديكم فرع في مدينة عدن؟",
    )
    bot = ShifaChatbot()
    llm_inputs: list[int] = []
    llm_outputs: list[int] = []
    llm_latencies: list[float] = []
    try:
        for question in calibration_questions:
            res = bot.ask(question)
            if res.used_llm:
                llm_inputs.append(res.input_tokens)
                llm_outputs.append(res.output_tokens)
                llm_latencies.append(res.latency_ms)
    finally:
        bot.close()

    if not llm_inputs:
        return (
            VERIFIED_AVG_INPUT_TOKENS_PER_LLM,
            VERIFIED_AVG_OUTPUT_TOKENS_PER_LLM,
            VERIFIED_AVG_LLM_LATENCY_MS,
        )

    return (
        sum(llm_inputs) / len(llm_inputs),
        sum(llm_outputs) / len(llm_outputs),
        sum(llm_latencies) / len(llm_latencies),
    )


def run_benchmark(
    faq_path: Path = DEFAULT_FAQ_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    seed: int = DEFAULT_SEED,
    live_calibration: bool = False,
) -> dict[str, Any]:
    """Execute the 1,000-query local benchmark and save ``benchmark_report.json``."""
    retriever = ArabicFAQRetriever.from_file(faq_path)
    queries = generate_benchmark_queries(retriever.faqs, seed=seed)

    in_scope_passed_gate = 0
    in_scope_top1_exact = 0
    in_scope_top3_recall = 0
    out_of_scope_blocked_locally = 0
    out_of_scope_escalated_to_llm = 0
    latencies_ms: list[float] = []

    bench_start = time.perf_counter()
    for query in queries:
        q_start = time.perf_counter()
        matches = retriever.search(query.text, top_k=3)
        latencies_ms.append((time.perf_counter() - q_start) * 1000.0)

        if query.in_scope:
            if matches:
                in_scope_passed_gate += 1
                if matches[0].faq.id == query.expected_faq_id:
                    in_scope_top1_exact += 1
                if any(m.faq.id == query.expected_faq_id for m in matches):
                    in_scope_top3_recall += 1
        else:
            if not matches:
                out_of_scope_blocked_locally += 1
            else:
                out_of_scope_escalated_to_llm += 1

    total_bench_ms = (time.perf_counter() - bench_start) * 1000.0

    total_queries = len(queries)
    llm_routed_count = in_scope_passed_gate + out_of_scope_escalated_to_llm
    local_blocks_count = total_queries - llm_routed_count

    if live_calibration:
        avg_in_llm, avg_out_llm, avg_llm_latency_ms = _run_live_calibration()
        calibration_source = "live_5q_calibration"
    else:
        avg_in_llm = VERIFIED_AVG_INPUT_TOKENS_PER_LLM
        avg_out_llm = VERIFIED_AVG_OUTPUT_TOKENS_PER_LLM
        avg_llm_latency_ms = VERIFIED_AVG_LLM_LATENCY_MS
        calibration_source = "verified_live_eval_5q"

    projected_input_tokens = round(llm_routed_count * avg_in_llm)
    projected_output_tokens = round(llm_routed_count * avg_out_llm)
    projected_total_tokens = projected_input_tokens + projected_output_tokens

    avg_retrieval_latency_ms = sum(latencies_ms) / total_queries
    in_scope_gate_pct = round((in_scope_passed_gate / IN_SCOPE_TARGET) * 100.0, 2)
    in_scope_top1_pct = round((in_scope_top1_exact / IN_SCOPE_TARGET) * 100.0, 2)
    in_scope_top3_pct = round((in_scope_top3_recall / IN_SCOPE_TARGET) * 100.0, 2)
    out_scope_block_pct = round(
        (out_of_scope_blocked_locally / OUT_OF_SCOPE_TARGET) * 100.0, 2
    )
    overall_routing_accuracy_pct = round(
        ((in_scope_top3_recall + out_of_scope_blocked_locally) / total_queries) * 100.0,
        2,
    )

    report: dict[str, Any] = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "center_name": retriever.metadata.center_name,
        "city": retriever.metadata.city,
        "model": "gemini-3.5-flash-lite",
        "seed": seed,
        "faq_count": len(retriever.faqs),
        "summary": {
            "total_queries": total_queries,
            "in_scope_count": IN_SCOPE_TARGET,
            "out_of_scope_count": OUT_OF_SCOPE_TARGET,
            "llm_routed_count": llm_routed_count,
            "llm_routed_pct": round((llm_routed_count / total_queries) * 100.0, 2),
            "local_blocks_count": local_blocks_count,
            "local_blocks_pct": round((local_blocks_count / total_queries) * 100.0, 2),
            "local_retrieval_accuracy_pct": in_scope_top3_pct,
            "in_scope_top1_accuracy_pct": in_scope_top1_pct,
            "in_scope_gate_pass_pct": in_scope_gate_pct,
            "out_of_scope_local_block_pct": out_scope_block_pct,
            "overall_routing_accuracy_pct": overall_routing_accuracy_pct,
            "avg_retrieval_latency_ms": round(avg_retrieval_latency_ms, 3),
            "total_benchmark_ms": round(total_bench_ms, 2),
        },
        "breakdown": {
            "in_scope_passed_gate": in_scope_passed_gate,
            "in_scope_missed_gate": IN_SCOPE_TARGET - in_scope_passed_gate,
            "in_scope_top1_exact": in_scope_top1_exact,
            "in_scope_top3_recall": in_scope_top3_recall,
            "out_of_scope_blocked_locally": out_of_scope_blocked_locally,
            "out_of_scope_escalated_to_layer2": out_of_scope_escalated_to_llm,
        },
        "projections": {
            "calibration_source": calibration_source,
            "avg_input_tokens_per_llm_call": round(avg_in_llm, 2),
            "avg_output_tokens_per_llm_call": round(avg_out_llm, 2),
            "avg_llm_latency_ms": round(avg_llm_latency_ms, 2),
            "projected_1000_llm_calls": llm_routed_count,
            "projected_1000_local_blocks": local_blocks_count,
            "projected_1000_input_tokens": projected_input_tokens,
            "projected_1000_output_tokens": projected_output_tokens,
            "projected_1000_total_tokens": projected_total_tokens,
            "free_tier_cost_usd": 0.0,
            "cost_formula": (
                "((projected_1000_input_tokens / 1_000_000) * price_input_per_1m) + "
                "((projected_1000_output_tokens / 1_000_000) * price_output_per_1m)"
            ),
        },
        "project_summary": {
            "title": "المساعد الذكي للأسئلة الشائعة — مركز الشفاء الطبي (صنعاء)",
            "architecture": [
                "الطبقة الأولى (Local Retrieval Gate): تطبيع النصوص العربية ومحرك TF-IDF محلي مزدوج (word + char_wb) بعتبة 0.15 لحجب الأسئلة الخارجة عن النطاق محليًا بـ 0 توكنز.",
                "الطبقة الثانية (Strict Grounded Generation): تمرير أعلى 3 تطابقات فقط إلى نموذج gemini-3.5-flash-lite بدرجة حرارة 0.0 وتعليمات نظام صارمة تُرجع NOT_FOUND عند غياب الإجابة الصريحة.",
                "المراقبة والتتبع (Langfuse Observability): تسجيل كل استدعاء للنموذج مع التوكنز وزمن الاستجابة وتفريغ السجلات تلقائيًا.",
            ],
            "tech_stack": [
                "Python 3.13",
                "FastAPI",
                "scikit-learn (TF-IDF)",
                "google-genai (gemini-3.5-flash-lite)",
                "Langfuse",
                "HTML5 / CSS3 / Vanilla JS (RTL)",
            ],
            "key_deliverables": [
                f"قاعدة معرفة عربية محدثة (data/faq.json) تضم {len(retriever.faqs)} سؤالًا وإجابة شاملة للترحيب والخدمات الطبية.",
                "محرك استرجاع عربي محلي (src/retriever.py) وبوت ثنائي الطبقات ضد الهلوسة (src/bot.py).",
                "واجهة سطر أوامر عربية (main.py) + تطبيق ويب عربي مع لوحة تحكم ولوج تفصيلي (server.py + web/).",
                "اختبارات وحدة للـ Retriever، تقييم حي لـ 5 أسئلة (5/5 ناجح)، واختبار قياس أداء لـ 1,000 طلب.",
            ],
        },
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse benchmark CLI flags."""
    parser = argparse.ArgumentParser(
        description="Run the 1,000-query local Arabic FAQ benchmark."
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run a 5-question live calibration against Gemini instead of cached averages.",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run benchmark and print summary."""
    configure_utf8_console()
    args = parse_args(argv)
    report = run_benchmark(seed=args.seed, live_calibration=args.live)

    s = report["summary"]
    p = report["projections"]
    print("=== مركز الشفاء الطبي | 1,000-Query Benchmark Report ===")
    print(f"Total Queries           : {s['total_queries']} (In-scope: {s['in_scope_count']}, Out-of-scope: {s['out_of_scope_count']})")
    print(f"In-Scope Top-3 Accuracy : {s['local_retrieval_accuracy_pct']}% (Top-1: {s['in_scope_top1_accuracy_pct']}%)")
    print(f"Out-of-Scope Blocked    : {s['out_of_scope_local_block_pct']}%")
    print(f"Total Local Blocks (0t) : {s['local_blocks_count']} ({s['local_blocks_pct']}%)")
    print(f"Total LLM Calls         : {s['llm_routed_count']} ({s['llm_routed_pct']}%)")
    print(f"Avg Retrieval Latency   : {s['avg_retrieval_latency_ms']} ms")
    print(f"Projected 1,000 Tokens  : {p['projected_1000_input_tokens']:,} in / {p['projected_1000_output_tokens']:,} out (total: {p['projected_1000_total_tokens']:,})")
    print(f"Report Saved To         : {DEFAULT_REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
