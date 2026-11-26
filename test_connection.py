"""Phase 1 connectivity verification for Google Gemini (Vertex AI Express Mode) and Langfuse."""

from __future__ import annotations

import contextlib
import ctypes
import os
import sys
import time
from typing import Final

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors
from langfuse import Langfuse, get_client, observe

GEMINI_MODEL: Final[str] = "gemini-3.5-flash-lite"
TEST_PROMPT: Final[str] = "مرحبا، أجب بكلمة واحدة فقط: نعم"

REQUIRED_ENV_VARS: Final[tuple[str, ...]] = (
    "GEMINI_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_BASE_URL",
)

_PLACEHOLDER_VALUES: Final[frozenset[str]] = frozenset(
    {
        "your_gemini_api_key_here",
        "your_langfuse_public_key_here",
        "your_langfuse_secret_key_here",
    }
)


def configure_utf8_output() -> None:
    """Configure stdout and stderr for UTF-8 so Arabic text renders cleanly."""
    if sys.platform == "win32":
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def validate_env_vars() -> list[str]:
    """Return any required environment variables that are missing, empty, or placeholders."""
    missing: list[str] = []
    for name in REQUIRED_ENV_VARS:
        value = os.getenv(name, "").strip()
        if not value or value in _PLACEHOLDER_VALUES:
            missing.append(name)
    return missing


@observe(as_type="generation", name="connection-test")
def call_gemini_test(
    client: genai.Client,
    langfuse: Langfuse,
) -> tuple[str, int, int, int]:
    """Send a minimal Arabic test prompt to Gemini and log usage to Langfuse."""
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=TEST_PROMPT,
    )

    reply = (response.text or "").strip()
    usage = response.usage_metadata
    prompt_tokens = (usage.prompt_token_count or 0) if usage else 0
    candidates_tokens = (usage.candidates_token_count or 0) if usage else 0
    total_tokens = (
        usage.total_token_count
        if usage and usage.total_token_count is not None
        else prompt_tokens + candidates_tokens
    )

    langfuse.update_current_generation(
        model=GEMINI_MODEL,
        input=TEST_PROMPT,
        output=reply,
        usage_details={
            "input": prompt_tokens,
            "output": candidates_tokens,
            "total": total_tokens,
        },
    )
    return reply, prompt_tokens, candidates_tokens, total_tokens


def run_connection_test() -> int:
    """Verify Vertex AI Express Mode Gemini API and Langfuse connectivity."""
    configure_utf8_output()
    load_dotenv()

    missing = validate_env_vars()
    if missing:
        print(
            f"[ERROR] Missing required environment variables: {', '.join(missing)}",
            file=sys.stderr,
        )
        print(
            "Copy .env.example to .env and set valid values before running this script.",
            file=sys.stderr,
        )
        return 1

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    langfuse: Langfuse = get_client()
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})

    try:
        if not langfuse.auth_check():
            print(
                "[ERROR] Langfuse authentication check failed. "
                "Verify LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, and LANGFUSE_BASE_URL.",
                file=sys.stderr,
            )
            return 1

        start_time = time.perf_counter()
        reply, input_tokens, output_tokens, total_tokens = call_gemini_test(
            client, langfuse
        )
        latency_ms = (time.perf_counter() - start_time) * 1000.0

        print("=== مركز الشفاء الطبي | Connection Test Summary ===")
        print(f"Reply         : {reply}")
        print(f"Input Tokens  : {input_tokens}")
        print(f"Output Tokens : {output_tokens}")
        print(f"Total Tokens  : {total_tokens}")
        print(f"Latency (ms)  : {latency_ms:.2f}")
        print("Langfuse Auth : OK (trace flushed)")
        return 0

    except errors.APIError as exc:
        print(
            f"[ERROR] Gemini API error (HTTP {exc.code}): {exc.message or exc}",
            file=sys.stderr,
        )
        return 1
    except (httpx.HTTPError, OSError) as exc:
        print(
            f"[ERROR] Connection error (HTTP N/A): {exc}",
            file=sys.stderr,
        )
        return 1
    finally:
        langfuse.flush()


if __name__ == "__main__":
    raise SystemExit(run_connection_test())
