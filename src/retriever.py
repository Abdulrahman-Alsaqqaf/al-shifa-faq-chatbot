"""Local Arabic TF-IDF retriever for Al-Shifa Medical Center FAQs."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import FeatureUnion

DEFAULT_FAQ_PATH: Final[Path] = Path(__file__).resolve().parent.parent / "data" / "faq.json"

_ARABIC_DIACRITICS_RE: Final[re.Pattern[str]] = re.compile(
    r"[\u064B-\u065F\u0670\u06D6-\u06ED]"
)
_NON_WORD_RE: Final[re.Pattern[str]] = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WHITESPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s+")

_CHAR_TRANSLATION: Final[dict[int, str]] = str.maketrans(
    {
        "\u0640": "",  # Tatweel / Kashida
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ة": "ه",
        "ى": "ي",
        "ؤ": "و",
        "ئ": "ي",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
    }
)


@dataclass(frozen=True)
class FAQItem:
    """Single FAQ entry loaded from the knowledge base."""

    id: int
    category: str
    question: str
    answer: str
    keywords: tuple[str, ...]


@dataclass(frozen=True)
class KnowledgeBaseMetadata:
    """Center-level metadata and fallback response from the FAQ file."""

    center_name: str
    city: str
    contact_phone: str
    fallback_message: str


@dataclass(frozen=True)
class RetrievalResult:
    """Matched FAQ item paired with its cosine similarity score."""

    faq: FAQItem
    score: float


def normalize_arabic(text: str) -> str:
    """Normalize Arabic text for consistent TF-IDF matching."""
    cleaned = _ARABIC_DIACRITICS_RE.sub("", text)
    cleaned = cleaned.translate(_CHAR_TRANSLATION).lower()
    cleaned = _NON_WORD_RE.sub(" ", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _build_document_text(faq: FAQItem) -> str:
    """Weight question and keywords higher than answer body for indexing."""
    keywords_text = " ".join(faq.keywords)
    sections = (
        faq.question,
        faq.question,
        keywords_text,
        keywords_text,
        faq.category,
        faq.answer,
    )
    return normalize_search_text(" ".join(sections))


# Apply the same vocabulary to the whole corpus and incoming queries. These are
# language aliases, not FAQ IDs; new entries participate in the same ranking.
_SEARCH_ALIASES: Final[dict[str, str]] = {
    "بكم": "سعر", "بكام": "سعر", "السعر": "سعر",
    "اسعار": "سعر", "الاسعار": "سعر", "الرسوم": "سعر",
    "رسوم": "سعر", "التكلفه": "سعر", "تكلفه": "سعر",
    "وين": "اين", "فين": "اين", "مكانكم": "الموقع",
    "موقعكم": "الموقع", "عنوانكم": "العنوان",
    "احجز": "حجز", "نحجز": "حجز", "الحجز": "حجز",
    "دكتور": "طبيب", "دكتوره": "طبيبه",
}


def normalize_search_text(text: str) -> str:
    """Normalize common dialect terms without changing the original FAQ text."""
    normalized = normalize_arabic(text)
    normalized = re.sub(r"\bكم حق\b", "سعر", normalized)
    return " ".join(_SEARCH_ALIASES.get(word, word) for word in normalized.split())


def _parse_faq_payload(raw: dict[str, Any]) -> tuple[KnowledgeBaseMetadata, tuple[FAQItem, ...]]:
    """Validate and convert raw JSON payload into typed metadata and FAQ items."""
    required_top = ("center_name", "city", "contact_phone", "fallback_message", "faqs")
    for field in required_top:
        if field not in raw:
            raise ValueError(f"FAQ JSON is missing required field: '{field}'")

    raw_faqs = raw["faqs"]
    if not isinstance(raw_faqs, list) or not raw_faqs:
        raise ValueError("FAQ JSON 'faqs' must be a non-empty list.")

    metadata = KnowledgeBaseMetadata(
        center_name=str(raw["center_name"]),
        city=str(raw["city"]),
        contact_phone=str(raw["contact_phone"]),
        fallback_message=str(raw["fallback_message"]),
    )

    items: list[FAQItem] = []
    for entry in raw_faqs:
        keywords_raw = entry.get("keywords", [])
        items.append(
            FAQItem(
                id=int(entry["id"]),
                category=str(entry["category"]),
                question=str(entry["question"]),
                answer=str(entry["answer"]),
                keywords=tuple(str(kw) for kw in keywords_raw),
            )
        )

    return metadata, tuple(items)


class ArabicFAQRetriever:
    """Lightweight TF-IDF cosine-similarity retriever over Arabic FAQs."""

    def __init__(
        self,
        faq_path: str | Path = DEFAULT_FAQ_PATH,
        min_score: float = 0.15,
    ) -> None:
        if not 0.0 <= min_score <= 1.0:
            raise ValueError("min_score must be between 0.0 and 1.0.")

        path = Path(faq_path)
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)

        self._metadata, self._faqs = _parse_faq_payload(payload)
        self._min_score = min_score

        self._vectorizer = FeatureUnion(
            transformer_list=[
                (
                    "word",
                    TfidfVectorizer(
                        analyzer="word",
                        ngram_range=(1, 2),
                        sublinear_tf=True,
                    ),
                ),
                (
                    "char",
                    TfidfVectorizer(
                        analyzer="char_wb",
                        ngram_range=(3, 5),
                        sublinear_tf=True,
                    ),
                ),
            ],
            transformer_weights={"word": 0.65, "char": 0.35},
        )
        corpus = [_build_document_text(faq) for faq in self._faqs]
        self._doc_matrix = self._vectorizer.fit_transform(corpus)

    @property
    def metadata(self) -> KnowledgeBaseMetadata:
        """Return center metadata and fallback message."""
        return self._metadata

    @property
    def faqs(self) -> tuple[FAQItem, ...]:
        """Return all loaded FAQ items."""
        return self._faqs

    @classmethod
    def from_file(
        cls,
        faq_path: str | Path,
        min_score: float = 0.15,
    ) -> ArabicFAQRetriever:
        """Construct a retriever from an explicit FAQ JSON file path."""
        return cls(faq_path=faq_path, min_score=min_score)

    def search(
        self,
        query: str,
        top_k: int = 3,
        min_score: float | None = None,
    ) -> list[RetrievalResult]:
        """Return up to ``top_k`` FAQ matches scoring at least ``min_score``."""
        if top_k <= 0:
            raise ValueError("top_k must be a positive integer.")

        threshold = self._min_score if min_score is None else min_score
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_score must be between 0.0 and 1.0.")

        normalized_query = normalize_search_text(query)
        if not normalized_query:
            return []

        query_vector = self._vectorizer.transform([normalized_query])
        scores = cosine_similarity(query_vector, self._doc_matrix).ravel()

        ranked_indices = scores.argsort()[::-1]
        results: list[RetrievalResult] = []
        for idx in ranked_indices:
            score = float(scores[idx])
            if score < threshold:
                break
            results.append(RetrievalResult(faq=self._faqs[int(idx)], score=score))
            if len(results) >= top_k:
                break

        return results

    def retrieve_best(
        self,
        query: str,
        min_score: float | None = None,
    ) -> RetrievalResult | None:
        """Return the highest-scoring FAQ match above threshold, or ``None``."""
        matches = self.search(query=query, top_k=1, min_score=min_score)
        return matches[0] if matches else None
