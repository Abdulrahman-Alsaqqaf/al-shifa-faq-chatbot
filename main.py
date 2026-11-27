"""Interactive Arabic Terminal CLI for Al-Shifa Medical Center FAQ Chatbot."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import re
import shutil
import sys
import textwrap
from collections.abc import Sequence
from typing import Final, TextIO

import arabic_reshaper
from bidi.algorithm import get_display
from google.genai import errors as genai_errors

from src.bot import BotResponse, ShifaChatbot

EXIT_COMMANDS: Final[frozenset[str]] = frozenset({"خروج", "exit", "quit"})


def format_rtl(text: str, align_right: bool = True) -> str:
    """Wrap and shape Arabic for terminals without native BiDi rendering."""
    width = max(1, shutil.get_terminal_size((80, 24)).columns)
    lines = []
    for line in text.split("\n"):
        # Wrap logical text first so connected Arabic glyphs match each new line.
        for wrapped in textwrap.wrap(line, width=width, break_on_hyphens=False) or [""]:
            # Keep phone numbers and times in LTR order inside Arabic sentences.
            wrapped = re.sub(
                r"\+?\d+(?:[-./:]\d+)*",
                lambda match: f"\u202a{match[0]}\u202c",
                wrapped,
            )
            visual = get_display(arabic_reshaper.reshape(wrapped))
            lines.append(visual.rjust(width) if align_right and visual else visual)
    return "\n".join(lines)


class RTLArgumentParser(argparse.ArgumentParser):
    """Apply the same terminal formatting to help and argument errors."""

    def _print_message(self, message: str, file: TextIO | None = None) -> None:
        if message:
            super()._print_message(format_rtl(message), file)


def configure_utf8_console() -> None:
    """Configure stdin, stdout, and stderr for UTF-8 (including Windows terminals)."""
    if sys.platform == "win32":
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)

    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = RTLArgumentParser(
        description="المساعد الذكي للأسئلة الشائعة — مركز الشفاء الطبي"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="عرض تفاصيل التتبع (استخدام النموذج، التوكنز، زمن الاستجابة، أعلى تطابق).",
    )
    return parser.parse_args(argv)


def print_welcome_banner(center_name: str, city: str, contact_phone: str) -> None:
    """Print the Arabic welcome header for the medical center."""
    print(format_rtl("=" * 60))
    print(format_rtl(f"  مرحبًا بكم في المساعد الذكي لـ {center_name} ({city})"))
    print(format_rtl(f"  للتواصل المباشر: {contact_phone}"))
    print(format_rtl("  اكتب سؤالك بالعربية، أو اكتب (خروج / exit / quit) للإنهاء."))
    print(format_rtl("=" * 60))


def format_debug_line(response: BotResponse) -> str:
    """Format diagnostic metrics shown under each answer in ``--debug`` mode."""
    llm_flag = "yes" if response.used_llm else "no"
    top_score = response.matched_faqs[0].score if response.matched_faqs else 0.0
    return (
        f"[LLM: {llm_flag} | "
        f"Tokens: {response.input_tokens}/{response.output_tokens} | "
        f"Latency: {response.latency_ms:.1f} ms | "
        f"Top Score: {top_score:.3f}]"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the interactive Arabic FAQ CLI."""
    configure_utf8_console()
    args = parse_args(argv)

    try:
        bot = ShifaChatbot()
    except (ValueError, OSError) as exc:
        print(format_rtl(f"[خطأ في التهيئة] {exc}"), file=sys.stderr)
        return 1

    meta = bot.retriever.metadata
    print_welcome_banner(meta.center_name, meta.city, meta.contact_phone)

    try:
        while True:
            try:
                # Leave room for typing instead of padding the prompt to the last column.
                user_input = input(format_rtl("\nأنت: ", align_right=False)).strip()
            except (EOFError, KeyboardInterrupt):
                print(format_rtl("\nشكرًا لتواصلكم مع مركز الشفاء الطبي. مع السلامة!"))
                break

            if not user_input:
                continue

            if user_input.lower() in EXIT_COMMANDS:
                print(format_rtl("شكرًا لتواصلكم مع مركز الشفاء الطبي. مع السلامة!"))
                break

            try:
                response = bot.ask(user_input)
            except genai_errors.APIError as exc:
                print(
                    format_rtl(
                        f"\n[خطأ من خدمة Gemini (HTTP {exc.code})] "
                        f"{exc.message or exc}"
                    ),
                    file=sys.stderr,
                )
                continue

            print(format_rtl(f"\nالمساعد: {response.answer}"))
            if args.debug:
                print(format_rtl(format_debug_line(response)))
    finally:
        bot.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
