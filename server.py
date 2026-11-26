"""FastAPI backend serving the Al-Shifa Medical Center Arabic FAQ web UI and telemetry."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from google.genai import errors as genai_errors
from pydantic import BaseModel, Field

from src.bot import BotResponse, ShifaChatbot

WEB_DIR: Final[Path] = Path(__file__).resolve().parent / "web"
BENCHMARK_REPORT_PATH: Final[Path] = (
    Path(__file__).resolve().parent / "data" / "benchmark_report.json"
)


def _load_benchmark_report(
    report_path: Path = BENCHMARK_REPORT_PATH,
) -> dict[str, Any] | None:
    """Load the precomputed 1,000-query benchmark JSON report if present."""
    if not report_path.exists():
        return None
    with report_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class ChatRequest(BaseModel):
    """Incoming payload for ``POST /api/chat``."""

    question: str = Field(..., min_length=1, max_length=2000, description="User question in Arabic.")


def _serialize_log_entry(
    log_id: int,
    question: str,
    response: BotResponse,
) -> dict[str, Any]:
    """Convert a ``BotResponse`` into a JSON-serializable request log entry."""
    matched_faqs = [
        {
            "id": item.faq.id,
            "question": item.faq.question,
            "score": round(item.score, 4),
        }
        for item in response.matched_faqs
    ]
    top_score = matched_faqs[0]["score"] if matched_faqs else 0.0

    return {
        "id": log_id,
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "question": question,
        "answer": response.answer,
        "used_llm": response.used_llm,
        "is_fallback": response.is_fallback,
        "top_score": top_score,
        "matched_faqs": matched_faqs,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "total_tokens": response.total_tokens,
        "latency_ms": round(response.latency_ms, 2),
    }


def compute_stats(logs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute aggregated session metrics and 1,000-query token projections."""
    total_requests = len(logs)
    llm_calls = sum(1 for entry in logs if entry["used_llm"])
    local_blocks = total_requests - llm_calls
    fallback_count = sum(1 for entry in logs if entry["is_fallback"])
    answered_count = total_requests - fallback_count

    total_input_tokens = sum(entry["input_tokens"] for entry in logs)
    total_output_tokens = sum(entry["output_tokens"] for entry in logs)
    total_tokens = sum(entry["total_tokens"] for entry in logs)
    total_latency_ms = sum(entry["latency_ms"] for entry in logs)

    if total_requests > 0:
        avg_latency_ms = round(total_latency_ms / total_requests, 2)
        avg_input_tokens = round(total_input_tokens / total_requests, 2)
        avg_output_tokens = round(total_output_tokens / total_requests, 2)
        projected_1000_input_tokens = round((total_input_tokens / total_requests) * 1000)
        projected_1000_output_tokens = round(
            (total_output_tokens / total_requests) * 1000
        )
    else:
        avg_latency_ms = 0.0
        avg_input_tokens = 0.0
        avg_output_tokens = 0.0
        projected_1000_input_tokens = 0
        projected_1000_output_tokens = 0

    return {
        "total_requests": total_requests,
        "llm_calls": llm_calls,
        "local_blocks": local_blocks,
        "fallback_count": fallback_count,
        "answered_count": answered_count,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "total_tokens": total_tokens,
        "avg_latency_ms": avg_latency_ms,
        "avg_input_tokens": avg_input_tokens,
        "avg_output_tokens": avg_output_tokens,
        "projected_1000_input_tokens": projected_1000_input_tokens,
        "projected_1000_output_tokens": projected_1000_output_tokens,
        "langfuse_enabled": bool(
            os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
            and os.getenv("LANGFUSE_SECRET_KEY", "").strip()
        ),
    }


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize a single ``ShifaChatbot`` on startup and flush on shutdown."""
    application.state.bot = ShifaChatbot()
    application.state.request_logs = []
    application.state.next_log_id = 1
    application.state.logs_lock = threading.Lock()
    application.state.benchmark_report = _load_benchmark_report()
    try:
        yield
    finally:
        application.state.bot.close()


app = FastAPI(
    title="مركز الشفاء الطبي — API المساعد الذكي",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    """Serve the Arabic RTL single-page interface."""
    return FileResponse(WEB_DIR / "index.html")


@app.get("/dev/ui", include_in_schema=False)
async def ui_preview() -> HTMLResponse:
    """Opt-in fixture preview; never initializes or writes synthetic chat logs."""
    if os.getenv("SHIFA_UI_PREVIEW") != "1":
        raise HTTPException(status_code=404)
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace(
        '<script src="/static/app.js"></script>',
        '<script src="/static/dev-fixtures.js"></script>\n'
        '<script src="/static/app.js"></script>',
    ), headers={"Cache-Control": "no-store"})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    """Return 204 so browser favicon requests never clutter logs with 404s."""
    return Response(status_code=204)


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok"}


@app.post("/api/chat")
async def chat_endpoint(payload: ChatRequest, request: Request) -> dict[str, Any]:
    """Answer an Arabic FAQ query and record session telemetry."""
    question = payload.question.strip()
    if not question:
        raise HTTPException(
            status_code=422,
            detail="السؤال مطلوب ولا يمكن أن يكون فارغًا.",
        )

    bot: ShifaChatbot = request.app.state.bot
    try:
        bot_response = await run_in_threadpool(bot.ask, question)
    except genai_errors.APIError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"تعذر الاتصال بخدمة Gemini (HTTP {exc.code}): {exc.message or exc}",
        ) from exc
    except (httpx.HTTPError, OSError) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"حدث خطأ في الشبكة أثناء معالجة الطلب: {exc}",
        ) from exc

    lock: threading.Lock = request.app.state.logs_lock
    with lock:
        log_id: int = request.app.state.next_log_id
        request.app.state.next_log_id += 1
        log_entry = _serialize_log_entry(log_id, question, bot_response)
        logs: list[dict[str, Any]] = request.app.state.request_logs
        logs.append(log_entry)
        stats = compute_stats(logs)

    return {"log": log_entry, "stats": stats}


@app.get("/api/stats")
async def get_stats(request: Request) -> dict[str, Any]:
    """Return aggregated metrics for the current running session."""
    lock: threading.Lock = request.app.state.logs_lock
    with lock:
        logs: list[dict[str, Any]] = request.app.state.request_logs
        return compute_stats(logs)


@app.get("/api/logs")
async def get_logs(request: Request) -> list[dict[str, Any]]:
    """Return all recorded session requests, newest first."""
    lock: threading.Lock = request.app.state.logs_lock
    with lock:
        logs: list[dict[str, Any]] = request.app.state.request_logs
        return list(reversed(logs))


@app.get("/api/benchmark")
async def get_benchmark(request: Request) -> dict[str, Any]:
    """Return the precomputed 1,000-query benchmark report and project summary."""
    report: dict[str, Any] | None = request.app.state.benchmark_report
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="لم يتم العثور على تقرير الاختبار data/benchmark_report.json.",
        )
    return report


@app.get("/api/faqs")
async def get_faqs(request: Request) -> dict[str, Any]:
    """Return center metadata and all FAQ entries from the active retriever."""
    bot: ShifaChatbot = request.app.state.bot
    meta = bot.retriever.metadata
    return {
        "center_name": meta.center_name,
        "city": meta.city,
        "contact_phone": meta.contact_phone,
        "fallback_message": meta.fallback_message,
        "faqs": [
            {
                "id": item.id,
                "category": item.category,
                "question": item.question,
                "answer": item.answer,
            }
            for item in bot.retriever.faqs
        ],
    }
