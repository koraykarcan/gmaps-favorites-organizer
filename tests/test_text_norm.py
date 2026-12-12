"""Tests for Unicode normalization, Turkish i/İ/ı/I, scripts, and word boundaries."""

from __future__ import annotations

from gmaps_organizer.text_norm import NormalizedText, normalize_exact, normalize_fold


def test_turkish_dotted_and_dotless_i() -> None:
    nt = NormalizedText("İSKENDER DÖNER & ISPANAKLI BÖREK")
    assert nt.matches_keyword("iskender")
    assert nt.matches_keyword("doner")
    assert nt.matches_keyword("döner")
    assert nt.matches_keyword("borek")
    assert nt.matches_keyword("börek")
    assert "iskender" in normalize_exact("İSKENDER")
    assert "ispanakli" in normalize_fold("Ispanaklı")


def test_diacritics_and_fullwidth_characters() -> None:
    nt_fw = NormalizedText("ＢＵＲＧＥＲ　ＣＡＦÉ — Crêperie & Phở")
    assert nt_fw.matches_keyword("burger")
    assert nt_fw.matches_keyword("cafe")
    assert nt_fw.matches_keyword("creperie")
    assert nt_fw.matches_keyword("pho")


def test_word_boundaries_prevent_false_positives() -> None:
    assert not NormalizedText("Classic Barber Shop").matches_keyword("bar")
    assert not NormalizedText("Central Subway Station").matches_keyword("sub")
    assert not NormalizedText("New Delhi Spice Palace").matches_keyword("deli")
    assert not NormalizedText("City Public Library").matches_keyword("pub")
    assert not NormalizedText("Prime Steakhouse").matches_keyword("tea")

    # Positive word-boundary matches still work with punctuation around them
    assert NormalizedText("The Corner Bar & Grill").matches_keyword("bar")
    assert NormalizedText("Artisan Deli (Downtown)").matches_keyword("deli")
    assert NormalizedText("Italian Sub & Panini").matches_keyword("sub")


def test_spaceless_scripts_japanese_chinese_korean_thai() -> None:
    assert NormalizedText("新宿ラーメン横丁").matches_keyword("ラーメン")
    assert NormalizedText("上海小笼包专门店").matches_keyword("小笼包")
    assert NormalizedText("ร้านผัดไทยประตูผี").matches_keyword("ผัดไทย")
    assert NormalizedText("종로삼겹살집").matches_keyword("삼겹살")


def test_arabic_and_devanagari_matching() -> None:
    assert NormalizedText("مَطْعَم شَاوَرْمَا دِمَشْق").matches_keyword("شاورما")
    assert NormalizedText("बीकानेर बिरयानी हाउस").matches_keyword("बिरयानी")
    assert not NormalizedText("बीकानेर बिरयानी हाउस").matches_keyword("बिरया")
