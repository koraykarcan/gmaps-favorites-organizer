"""Core data models for gmaps-favorites-organizer."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any


def is_valid_lat(val: float) -> bool:
    return math.isfinite(val) and -90.0 <= val <= 90.0


def is_valid_lng(val: float) -> bool:
    return math.isfinite(val) and -180.0 <= val <= 180.0


def _opt_finite_float(val: Any) -> float | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _opt_lat(val: Any) -> float | None:
    num = _opt_finite_float(val)
    return num if (num is not None and is_valid_lat(num)) else None


def _opt_lng(val: Any) -> float | None:
    num = _opt_finite_float(val)
    return num if (num is not None and is_valid_lng(num)) else None


def _opt_int(val: Any) -> int | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return int(num)


def _finite_float_or_zero(val: Any) -> float:
    num = _opt_finite_float(val)
    return num if num is not None else 0.0


@dataclass
class EvidenceItem:
    """Single rule match contributing to a classification decision."""

    field: str
    keyword: str
    score: float
    target: str

    def __post_init__(self) -> None:
        self.score = _finite_float_or_zero(self.score)

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "keyword": self.keyword,
            "score": _finite_float_or_zero(self.score),
            "target": self.target,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvidenceItem:
        return cls(
            field=str(data.get("field", "")),
            keyword=str(data.get("keyword", "")),
            score=_finite_float_or_zero(data.get("score", 0.0)),
            target=str(data.get("target", "")),
        )


@dataclass
class Place:
    """Normalized representation of a saved Google Maps place."""

    index: int
    title: str
    url: str = ""
    ftid: str = ""
    existing_note: str = ""
    source_list: str = ""
    fetched_name: str = ""
    categories: list[str] = field(default_factory=list)
    neighborhood: str | None = None
    address: str | None = None
    country_code: str | None = None
    lat: float | None = None
    lng: float | None = None
    rating: float | None = None
    review_count: int | None = None
    price: str | None = None
    summary1: str | None = None
    summary2: str | None = None
    reviews: list[str] = field(default_factory=list)
    enrich_status: str = "not_enriched"

    # Classification outputs
    category_id: str = "other"
    category_label: str = ""
    cuisine_id: str | None = None
    cuisine_label: str = ""
    continent_id: str | None = None
    continent_label: str = ""
    dietary_tags: list[str] = field(default_factory=list)
    confidence: float = 0.0
    needs_review: bool = True
    evidence: list[EvidenceItem] = field(default_factory=list)
    final_note: str = ""
    note_preserved: bool = False

    def __post_init__(self) -> None:
        self.lat = _opt_lat(self.lat)
        self.lng = _opt_lng(self.lng)
        if self.lat is None or self.lng is None:
            self.lat = None
            self.lng = None
        self.rating = _opt_finite_float(self.rating)
        self.review_count = _opt_int(self.review_count)
        self.confidence = _finite_float_or_zero(self.confidence)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        lat = _opt_lat(self.lat)
        lng = _opt_lng(self.lng)
        if lat is None or lng is None:
            lat, lng = None, None
        data["lat"] = lat
        data["lng"] = lng
        data["rating"] = _opt_finite_float(self.rating)
        data["review_count"] = _opt_int(self.review_count)
        data["confidence"] = _finite_float_or_zero(self.confidence)
        data["evidence"] = [e.to_dict() for e in self.evidence]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Place:
        evidence_raw = data.get("evidence") or []
        if not isinstance(evidence_raw, list):
            evidence_raw = []
        evidence = [
            e if isinstance(e, EvidenceItem) else EvidenceItem.from_dict(e)
            for e in evidence_raw
            if isinstance(e, (dict, EvidenceItem))
        ]
        raw_cats = data.get("categories")
        cats = [str(c) for c in raw_cats] if isinstance(raw_cats, list) else []
        raw_reviews = data.get("reviews")
        revs = [str(r) for r in raw_reviews] if isinstance(raw_reviews, list) else []
        raw_dietary = data.get("dietary_tags")
        dietary = [str(t) for t in raw_dietary] if isinstance(raw_dietary, list) else []
        return cls(
            index=_opt_int(data.get("index", 0)) or 0,
            title=str(data.get("title", "")),
            url=str(data.get("url", "")),
            ftid=str(data.get("ftid", "")),
            existing_note=str(data.get("existing_note", "")),
            source_list=str(data.get("source_list", "")),
            fetched_name=str(data.get("fetched_name", "")),
            categories=cats,
            neighborhood=str(data["neighborhood"]) if data.get("neighborhood") is not None else None,
            address=str(data["address"]) if data.get("address") is not None else None,
            country_code=str(data["country_code"]) if data.get("country_code") is not None else None,
            lat=_opt_lat(data.get("lat")),
            lng=_opt_lng(data.get("lng")),
            rating=_opt_finite_float(data.get("rating")),
            review_count=_opt_int(data.get("review_count")),
            price=str(data["price"]) if data.get("price") is not None else None,
            summary1=str(data["summary1"]) if data.get("summary1") is not None else None,
            summary2=str(data["summary2"]) if data.get("summary2") is not None else None,
            reviews=revs,
            enrich_status=str(data.get("enrich_status", "not_enriched")),
            category_id=str(data.get("category_id", "other")),
            category_label=str(data.get("category_label", "")),
            cuisine_id=str(data["cuisine_id"]) if data.get("cuisine_id") is not None else None,
            cuisine_label=str(data.get("cuisine_label", "")),
            continent_id=str(data["continent_id"]) if data.get("continent_id") is not None else None,
            continent_label=str(data.get("continent_label", "")),
            dietary_tags=dietary,
            confidence=_finite_float_or_zero(data.get("confidence", 0.0)),
            needs_review=bool(data.get("needs_review", True)),
            evidence=evidence,
            final_note=str(data.get("final_note", "")),
            note_preserved=bool(data.get("note_preserved", False)),
        )
