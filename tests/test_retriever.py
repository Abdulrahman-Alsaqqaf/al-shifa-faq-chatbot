"""Unit tests for the Arabic FAQ knowledge base and TF-IDF retriever."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.retriever import (
    DEFAULT_FAQ_PATH,
    ArabicFAQRetriever,
    normalize_arabic,
)


def test_faq_json_schema_is_valid() -> None:
    """Verify data/faq.json matches the expected UTF-8 schema and fields."""
    payload = json.loads(Path(DEFAULT_FAQ_PATH).read_text(encoding="utf-8"))

    assert payload["center_name"] == "مركز الشفاء الطبي"
    assert payload["city"] == "صنعاء"
    assert payload["contact_phone"] == "01-456789 / 777123456"
    assert isinstance(payload["fallback_message"], str) and payload["fallback_message"]

    faqs = payload["faqs"]
    assert isinstance(faqs, list) and len(faqs) >= 10

    seen_ids: set[int] = set()
    for item in faqs:
        assert isinstance(item["id"], int)
        assert item["id"] not in seen_ids
        seen_ids.add(item["id"])
        assert isinstance(item["category"], str) and item["category"].strip()
        assert isinstance(item["question"], str) and item["question"].strip()
        assert isinstance(item["answer"], str) and item["answer"].strip()
        assert isinstance(item["keywords"], list) and len(item["keywords"]) >= 1


def test_normalize_arabic_handles_diacritics_and_variants() -> None:
    """Verify Arabic diacritics, tatweel, letter variants, and digits normalize."""
    raw = "مَرْكَزُ الشِّفَـــاءِ الطِّبِّيّ أإآةى ١٢٣!"
    assert normalize_arabic(raw) == "مركز الشفاء الطبي اااهي 123"


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("متي يفتح المركز وما هي ساعات العمل؟", 1),
        ("اين موقعكم في صنعاء؟", 2),
        ("كيف احجز موعد بالهاتف أو واتساب؟", 3),
        ("ما هي العيادات والتخصصات الموجودة لديكم؟", 4),
        ("هل يوجد قسم طوارئ؟", 5),
        ("هل يشترط الصيام قبل تحليل الدهون؟", 7),
        ("هل توجد صيدلية داخل المركز؟", 9),
        ("هل تقبلون بطاقات التامين الصحي؟", 11),
        ("السلام عليكم", 19),
        ("مرحباً بكم", 20),
        ("كيف الحال؟", 21),
        ("بكم السعر", 10),
        ("كم حق المعاينة", 10),
        ("بكام الكشف", 10),
        ("وين مكانكم", 2),
        ("ابي احجز", 3),
    ],
)
def test_retriever_matches_expected_faq(query: str, expected_id: int) -> None:
    """Verify representative Arabic queries retrieve the expected FAQ as top hit."""
    retriever = ArabicFAQRetriever()
    best = retriever.retrieve_best(query)

    assert best is not None
    assert best.faq.id == expected_id
    assert best.score >= 0.15


def test_retriever_rejects_empty_and_out_of_scope_queries() -> None:
    """Verify empty and unrelated queries return no results above threshold."""
    retriever = ArabicFAQRetriever()

    assert retriever.search("") == []
    assert retriever.search("   \n\t  ") == []
    assert retriever.retrieve_best("ما هي عاصمة فرنسا؟") is None


def test_retriever_validates_arguments() -> None:
    """Verify invalid threshold or top_k arguments raise ValueError."""
    with pytest.raises(ValueError):
        ArabicFAQRetriever(min_score=1.5)

    retriever = ArabicFAQRetriever()
    with pytest.raises(ValueError):
        retriever.search("طوارئ", top_k=0)
