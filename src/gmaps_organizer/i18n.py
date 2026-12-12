"""Internationalization (i18n) loader with English fallback and RTL support."""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

SUPPORTED_LOCALES: tuple[str, ...] = (
    "en",
    "tr",
    "es",
    "pt",
    "fr",
    "de",
    "it",
    "ru",
    "ar",
    "hi",
    "id",
    "ja",
    "ko",
    "zh-Hans",
    "sw",
)

_LOCALE_ALIASES: dict[str, str] = {
    "zh": "zh-Hans",
    "zh-cn": "zh-Hans",
    "zh_cn": "zh-Hans",
    "zh-hans": "zh-Hans",
    "zh_hans": "zh-Hans",
}


def normalize_locale_code(code: str | None) -> str:
    """Normalize a locale tag (e.g. 'tr-TR' -> 'tr', 'zh-CN' -> 'zh-Hans')."""
    if not code:
        return "en"
    cleaned = code.strip().replace("_", "-")
    low = cleaned.lower()
    if low in _LOCALE_ALIASES:
        return _LOCALE_ALIASES[low]
    for loc in SUPPORTED_LOCALES:
        if loc.lower() == low:
            return loc
    base = low.split("-")[0]
    if base in _LOCALE_ALIASES:
        return _LOCALE_ALIASES[base]
    for loc in SUPPORTED_LOCALES:
        if loc.lower() == base:
            return loc
    return cleaned


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for k, v in base.items():
        if isinstance(v, dict) and isinstance(override.get(k), dict):
            merged[k] = _deep_merge(v, override[k])
        elif k in override and override[k] is not None:
            merged[k] = override[k]
        else:
            merged[k] = v
    for k, v in override.items():
        if k not in merged:
            merged[k] = v
    return merged


def _read_locale_raw(code: str) -> dict[str, Any]:
    pkg_file = resources.files("gmaps_organizer.data.locales").joinpath(f"{code}.json")
    return json.loads(pkg_file.read_text(encoding="utf-8"))


@dataclass
class LocaleBundle:
    code: str
    data: dict[str, Any]

    @property
    def direction(self) -> str:
        return str(self.data.get("meta", {}).get("dir", "ltr"))

    @property
    def name(self) -> str:
        return str(self.data.get("meta", {}).get("name", self.code))

    @property
    def native_name(self) -> str:
        return str(self.data.get("meta", {}).get("native_name", self.name))

    def get(self, section: str, key: str, default: str | None = None) -> str:
        sec = self.data.get(section)
        if isinstance(sec, dict) and key in sec:
            return str(sec[key])
        if default is not None:
            return default
        return key

    def t(self, key: str, **kwargs: Any) -> str:
        template = self.get("ui", key, default=key)
        if kwargs:
            return template.format(**kwargs)
        return template

    def note_t(self, key: str, **kwargs: Any) -> str:
        template = self.get("notes", key, default=key)
        if kwargs:
            return template.format(**kwargs)
        return template

    def category_label(self, category_id: str, fallback_emoji: str = "📍", fallback_name: str | None = None) -> str:
        cats = self.data.get("categories", {})
        if isinstance(cats, dict) and category_id in cats:
            return str(cats[category_id])
        label_name = fallback_name or category_id
        return f"{fallback_emoji} {label_name}".strip()

    def cuisine_label(self, cuisine_id: str | None, fallback: str = "") -> str:
        if not cuisine_id:
            return fallback
        return self.get("cuisines", cuisine_id, default=fallback or cuisine_id)

    def continent_label(self, continent_id: str | None, fallback: str = "") -> str:
        if not continent_id:
            return fallback
        return self.get("continents", continent_id, default=fallback or continent_id)

    def dietary_label(self, dietary_id: str) -> str:
        return self.get("dietary", dietary_id, default=dietary_id)


@functools.lru_cache(maxsize=32)
def _load_builtin_locale(norm: str) -> LocaleBundle:
    en_data = _read_locale_raw("en")
    if norm == "en" or norm not in SUPPORTED_LOCALES:
        return LocaleBundle(code="en", data=en_data)
    loc_data = _read_locale_raw(norm)
    merged = _deep_merge(en_data, loc_data)
    return LocaleBundle(code=norm, data=merged)


def load_locale(code: str = "en", custom_file: str | Path | None = None) -> LocaleBundle:
    """Load a locale JSON merged over English fallback."""
    if custom_file is not None:
        en_data = _read_locale_raw("en")
        custom_data = json.loads(Path(custom_file).read_text(encoding="utf-8"))
        merged = _deep_merge(en_data, custom_data)
        custom_code = str(merged.get("meta", {}).get("code", code))
        return LocaleBundle(code=custom_code, data=merged)

    norm = normalize_locale_code(code)
    return _load_builtin_locale(norm)


def list_locales() -> list[dict[str, str]]:
    """List all built-in locales with metadata."""
    out: list[dict[str, str]] = []
    for code in SUPPORTED_LOCALES:
        raw = _read_locale_raw(code)
        meta = raw.get("meta", {})
        out.append(
            {
                "code": str(meta.get("code", code)),
                "name": str(meta.get("name", code)),
                "native_name": str(meta.get("native_name", code)),
                "dir": str(meta.get("dir", "ltr")),
            }
        )
    return out


def load_all_locales() -> dict[str, dict[str, Any]]:
    """Load all 15 built-in locales (used for offline HTML dashboard language switcher)."""
    return {code: load_locale(code).data for code in SUPPORTED_LOCALES}
