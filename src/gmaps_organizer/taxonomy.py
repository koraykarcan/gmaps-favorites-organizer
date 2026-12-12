"""Data-driven taxonomy loader (global default, turkish-24 preset, or custom JSON)."""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from gmaps_organizer.text_norm import (
    CompiledKeyword,
    NormalizedText,
    compile_keyword,
    normalize_exact,
    normalize_fold,
)


def _compile_keywords(items: list[str]) -> tuple[CompiledKeyword, ...]:
    out: list[CompiledKeyword] = []
    seen: set[tuple[str, str]] = set()
    for raw in items:
        ckw = compile_keyword(raw)
        if ckw is None:
            continue
        key = (ckw.exact, ckw.fold)
        if key in seen:
            continue
        seen.add(key)
        out.append(ckw)
    return tuple(out)


@dataclass
class CategoryRule:
    id: str
    emoji: str
    default_name: str
    keywords: list[str] = field(default_factory=list)
    strong_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    google_categories: list[str] = field(default_factory=list)
    priority: int = 0
    is_food: bool = True
    compiled_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)
    compiled_strong_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)
    compiled_exclude_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)
    compiled_google_categories: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        self.compiled_keywords = _compile_keywords(self.keywords)
        self.compiled_strong_keywords = _compile_keywords(self.strong_keywords)
        self.compiled_exclude_keywords = _compile_keywords(self.exclude_keywords)
        self.compiled_google_categories = _compile_keywords(self.google_categories)


@dataclass
class CuisineRule:
    id: str
    continent: str
    default_name: str
    keywords: list[str] = field(default_factory=list)
    strong_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    compiled_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)
    compiled_strong_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)
    compiled_exclude_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        self.compiled_keywords = _compile_keywords(self.keywords)
        self.compiled_strong_keywords = _compile_keywords(self.strong_keywords)
        self.compiled_exclude_keywords = _compile_keywords(self.exclude_keywords)


@dataclass
class DietaryRule:
    id: str
    default_name: str
    keywords: list[str] = field(default_factory=list)
    negations: list[str] = field(default_factory=list)
    compiled_keywords: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)
    compiled_negations: tuple[CompiledKeyword, ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        self.compiled_keywords = _compile_keywords(self.keywords)
        self.compiled_negations = _compile_keywords(self.negations)


@dataclass(frozen=True)
class GoogleCategoryRule:
    id: str
    tier: str  # "specific", "cuisine", or "generic"
    global_category: str
    turkish_24_category: str
    cuisine_id: str | None
    names: dict[str, tuple[str, ...]]

    def localized_name(self, lang: str) -> str:
        vals = self.names.get(lang) or self.names.get("en") or ()
        return vals[0] if vals else self.id


@dataclass
class Taxonomy:
    preset_id: str
    name: str
    description: str
    categories: list[CategoryRule]
    cuisines: list[CuisineRule]
    dietary: list[DietaryRule]
    fallback_category_id: str = "other"
    google_categories: tuple[GoogleCategoryRule, ...] = field(default=(), repr=False)
    _category_map: dict[str, CategoryRule] = field(default_factory=dict, init=False, repr=False)
    _cuisine_map: dict[str, CuisineRule] = field(default_factory=dict, init=False, repr=False)
    _gcat_exact: dict[str, GoogleCategoryRule] = field(default_factory=dict, init=False, repr=False)
    _gcat_fold: dict[str, GoogleCategoryRule] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        self._category_map = {c.id: c for c in self.categories}
        self._cuisine_map = {c.id: c for c in self.cuisines}
        exact_idx: dict[str, GoogleCategoryRule] = {}
        fold_idx: dict[str, GoogleCategoryRule] = {}
        for grule in self.google_categories:
            for names in grule.names.values():
                for name in names:
                    ex = normalize_exact(name)
                    if ex and ex not in exact_idx:
                        exact_idx[ex] = grule
                    fl = normalize_fold(name)
                    if fl and fl not in fold_idx:
                        fold_idx[fl] = grule
        self._gcat_exact = exact_idx
        self._gcat_fold = fold_idx

    def category_map(self) -> dict[str, CategoryRule]:
        return self._category_map

    def cuisine_map(self) -> dict[str, CuisineRule]:
        return self._cuisine_map

    def lookup_google_category(self, norm: NormalizedText) -> GoogleCategoryRule | None:
        if not norm.exact:
            return None
        hit = self._gcat_exact.get(norm.exact)
        if hit is not None:
            return hit
        if norm.fold:
            return self._gcat_fold.get(norm.fold)
        return None

    def target_category_for_google_rule(self, grule: GoogleCategoryRule) -> str | None:
        target = grule.turkish_24_category if self.preset_id == "turkish-24" else grule.global_category
        return target if target in self._category_map else None


PRESETS: dict[str, str] = {
    "global": "default.json",
    "turkish-24": "turkish_24.json",
}


def _read_package_json(filename: str) -> dict[str, Any]:
    pkg_file = resources.files("gmaps_organizer.data.taxonomy").joinpath(filename)
    return json.loads(pkg_file.read_text(encoding="utf-8"))


def list_presets() -> list[dict[str, Any]]:
    """Return metadata for built-in taxonomy presets."""
    out: list[dict[str, Any]] = []
    for preset_id, filename in PRESETS.items():
        raw = _read_package_json(filename)
        out.append(
            {
                "id": preset_id,
                "name": raw.get("name", preset_id),
                "description": raw.get("description", ""),
                "category_count": len(raw.get("categories", [])),
            }
        )
    return out


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {value}")


def _require_str_list(item: dict[str, Any], key: str, context: str) -> list[str]:
    val = item.get(key, [])
    if not isinstance(val, list):
        raise ValueError(f"Malformed taxonomy {context}: '{key}' must be a list")
    return [str(k) for k in val]


def _require_id(item: Any, context: str) -> str:
    if not isinstance(item, dict):
        raise ValueError(f"Malformed taxonomy {context}: each entry must be a JSON object")
    raw_id = item.get("id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ValueError(f"Malformed taxonomy {context}: each entry must have a non-empty string 'id'")
    return raw_id


def _parse_categories(raw_list: Any) -> list[CategoryRule]:
    if not isinstance(raw_list, list):
        raise ValueError("Malformed taxonomy: 'categories' must be a list")
    rules: list[CategoryRule] = []
    for idx, item in enumerate(raw_list):
        ctx = f"category[{idx}]"
        cat_id = _require_id(item, ctx)
        raw_priority = item.get("priority", 0)
        if isinstance(raw_priority, bool):
            raise ValueError(f"Malformed taxonomy {ctx}: 'priority' must be an integer")
        try:
            priority = int(raw_priority)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Malformed taxonomy {ctx}: 'priority' must be an integer") from exc
        rules.append(
            CategoryRule(
                id=cat_id,
                emoji=str(item.get("emoji", "📍")),
                default_name=str(item.get("default_name", cat_id)),
                keywords=_require_str_list(item, "keywords", ctx),
                strong_keywords=_require_str_list(item, "strong_keywords", ctx),
                exclude_keywords=_require_str_list(item, "exclude_keywords", ctx),
                google_categories=_require_str_list(item, "google_categories", ctx),
                priority=priority,
                is_food=bool(item.get("is_food", True)),
            )
        )
    return rules


def _parse_cuisines(raw_list: Any) -> list[CuisineRule]:
    if not isinstance(raw_list, list):
        raise ValueError("Malformed taxonomy: 'cuisines' must be a list")
    rules: list[CuisineRule] = []
    for idx, item in enumerate(raw_list):
        ctx = f"cuisine[{idx}]"
        cid = _require_id(item, ctx)
        rules.append(
            CuisineRule(
                id=cid,
                continent=str(item.get("continent", "global")),
                default_name=str(item.get("default_name", cid)),
                keywords=_require_str_list(item, "keywords", ctx),
                strong_keywords=_require_str_list(item, "strong_keywords", ctx),
                exclude_keywords=_require_str_list(item, "exclude_keywords", ctx),
            )
        )
    return rules


def _parse_dietary(raw_list: Any) -> list[DietaryRule]:
    if not isinstance(raw_list, list):
        raise ValueError("Malformed taxonomy: 'dietary' must be a list")
    rules: list[DietaryRule] = []
    for idx, item in enumerate(raw_list):
        ctx = f"dietary[{idx}]"
        did = _require_id(item, ctx)
        rules.append(
            DietaryRule(
                id=did,
                default_name=str(item.get("default_name", did)),
                keywords=_require_str_list(item, "keywords", ctx),
                negations=_require_str_list(item, "negations", ctx),
            )
        )
    return rules


def _parse_google_categories(raw_list: list[dict[str, Any]]) -> tuple[GoogleCategoryRule, ...]:
    rules: list[GoogleCategoryRule] = []
    for item in raw_list:
        raw_names = item.get("names") or {}
        names: dict[str, tuple[str, ...]] = {
            str(lang): tuple(str(n) for n in vals)
            for lang, vals in raw_names.items()
            if isinstance(vals, list)
        }
        rules.append(
            GoogleCategoryRule(
                id=str(item["id"]),
                tier=str(item.get("tier", "specific")),
                global_category=str(item["global_category"]),
                turkish_24_category=str(item["turkish_24_category"]),
                cuisine_id=str(item["cuisine_id"]) if item.get("cuisine_id") else None,
                names=names,
            )
        )
    return tuple(rules)


@functools.lru_cache(maxsize=1)
def load_google_categories() -> tuple[GoogleCategoryRule, ...]:
    """Load the multilingual Google Maps place-category mapping table."""
    raw = _read_package_json("google_categories.json")
    return _parse_google_categories(raw.get("google_categories", []))


@functools.lru_cache(maxsize=8)
def _load_builtin_taxonomy(preset: str) -> Taxonomy:
    cuisines_raw = _read_package_json("cuisines.json")
    dietary_raw = _read_package_json("dietary.json")
    raw = _read_package_json(PRESETS[preset])
    return Taxonomy(
        preset_id=preset,
        name=str(raw.get("name", preset)),
        description=str(raw.get("description", "")),
        categories=_parse_categories(raw["categories"]),
        cuisines=_parse_cuisines(cuisines_raw["cuisines"]),
        dietary=_parse_dietary(dietary_raw["dietary"]),
        fallback_category_id=str(raw.get("fallback_category_id", "other")),
        google_categories=load_google_categories(),
    )


def load_taxonomy(
    preset: str = "global",
    custom_path: str | Path | None = None,
) -> Taxonomy:
    """Load a built-in taxonomy preset or a user-supplied custom taxonomy JSON file.

    A custom taxonomy JSON must define `categories` (list of category rules) and may
    optionally override `cuisines` and `dietary`. If omitted, the built-in global
    cuisines and dietary rules are inherited automatically.
    """
    if custom_path is not None:
        cuisines_raw = _read_package_json("cuisines.json")
        dietary_raw = _read_package_json("dietary.json")
        p = Path(custom_path)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
        except (json.JSONDecodeError, RecursionError, ValueError) as exc:
            raise ValueError(f"Malformed custom taxonomy JSON in {p}: {exc}") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("categories"), list):
            raise ValueError(f"Invalid custom taxonomy file: {p} (must contain a 'categories' list)")
        preset_id = str(raw.get("id", "custom"))
        cats = _parse_categories(raw["categories"])
        cuisines = _parse_cuisines(raw["cuisines"]) if "cuisines" in raw else _parse_cuisines(cuisines_raw["cuisines"])
        dietary = _parse_dietary(raw["dietary"]) if "dietary" in raw else _parse_dietary(dietary_raw["dietary"])
        fallback = str(raw.get("fallback_category_id", "other"))
        return Taxonomy(
            preset_id=preset_id,
            name=str(raw.get("name", "Custom Taxonomy")),
            description=str(raw.get("description", "")),
            categories=cats,
            cuisines=cuisines,
            dietary=dietary,
            fallback_category_id=fallback,
            google_categories=load_google_categories(),
        )

    if preset not in PRESETS:
        valid = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown taxonomy preset '{preset}'. Available presets: {valid}")

    return _load_builtin_taxonomy(preset)
