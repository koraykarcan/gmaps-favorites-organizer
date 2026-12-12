"""Deterministic, Unicode-safe weighted classifier, cuisine tagger, and note generator."""

from __future__ import annotations

from dataclasses import dataclass

from gmaps_organizer.i18n import LocaleBundle, load_locale
from gmaps_organizer.models import EvidenceItem, Place
from gmaps_organizer.taxonomy import (
    CategoryRule,
    CuisineRule,
    DietaryRule,
    GoogleCategoryRule,
    Taxonomy,
    load_taxonomy,
)
from gmaps_organizer.text_norm import CompiledKeyword, NormalizedText, sanitize_untrusted_text

FIELD_WEIGHTS: dict[str, float] = {
    "google_category": 4.0,
    "title": 2.5,
    "summary": 1.8,
    "existing_note": 1.5,
    "reviews": 1.0,
}

GOOGLE_TIER_SCORES: dict[str, float] = {
    "specific": 5.5,
    "cuisine": 3.1,
    "generic": 2.5,
}

GOOGLE_EXACT_BONUS = 5.5
GOOGLE_CUISINE_BONUS = 5.6
STRONG_KEYWORD_MULT = 1.4
REVIEW_SCORE_CAP = 2.0
REVIEW_CONFIRM_CAP = 0.5
TITLE_SPECIALTY_BONUS = 2.5

_FIELD_DIMINISHING_FACTOR = 0.20
_FIELD_MAX_MULTIPLIER: dict[str, float] = {
    "title": 1.25,
    "summary": 1.15,
    "existing_note": 1.15,
    "google_category": 1.15,
}


@dataclass(slots=True)
class _FieldText:
    name: str
    weight: float
    norm: NormalizedText
    canonical_gcat: GoogleCategoryRule | None = None
    canonical_target_cat: str | None = None


@dataclass(slots=True)
class _CategoryScore:
    rule: CategoryRule
    gcat_score: float
    title_score: float
    summary_score: float
    note_score: float
    review_score: float
    has_title_strong: bool
    has_title_match: bool
    evidence: list[EvidenceItem]

    @property
    def has_primary(self) -> bool:
        return self.gcat_score > 0 or self.title_score > 0

    @property
    def core_score(self) -> float:
        return self.gcat_score + self.title_score + self.summary_score + self.note_score


def _prepare_fields(place: Place, taxonomy: Taxonomy) -> list[_FieldText]:
    fields: list[_FieldText] = []
    if place.categories:
        for cat in place.categories:
            nt = NormalizedText(cat)
            if nt.exact:
                grule = taxonomy.lookup_google_category(nt)
                target_cat = taxonomy.target_category_for_google_rule(grule) if grule is not None else None
                fields.append(
                    _FieldText(
                        "google_category",
                        FIELD_WEIGHTS["google_category"],
                        nt,
                        canonical_gcat=grule,
                        canonical_target_cat=target_cat,
                    )
                )

    title_combined = place.title
    if place.fetched_name and place.fetched_name.strip().lower() != place.title.strip().lower():
        title_combined = f"{place.title} {place.fetched_name}"
    nt_title = NormalizedText(title_combined)
    if nt_title.exact:
        fields.append(_FieldText("title", FIELD_WEIGHTS["title"], nt_title))

    summaries = " ".join(s for s in (place.summary1, place.summary2) if s)
    if summaries:
        nt_sum = NormalizedText(summaries)
        if nt_sum.exact:
            fields.append(_FieldText("summary", FIELD_WEIGHTS["summary"], nt_sum))

    if place.existing_note:
        nt_note = NormalizedText(place.existing_note)
        if nt_note.exact:
            fields.append(_FieldText("existing_note", FIELD_WEIGHTS["existing_note"], nt_note))

    if place.reviews:
        for rev in place.reviews:
            nt_rev = NormalizedText(rev)
            if nt_rev.exact:
                fields.append(_FieldText("reviews", FIELD_WEIGHTS["reviews"], nt_rev))

    return fields


def _field_has_exclusion(field: _FieldText, exclude_keywords: tuple[CompiledKeyword, ...]) -> bool:
    norm = field.norm
    for ex in exclude_keywords:
        if norm.matches_compiled(ex):
            return True
    return False


def _combine_field_hits(field_name: str, hits: list[tuple[float, str]]) -> float:
    """Combine multiple keyword hits in one field with diminishing returns to avoid synonym stacking."""
    if not hits:
        return 0.0
    if len(hits) == 1:
        return hits[0][0]
    hits.sort(key=lambda item: -item[0])
    best = hits[0][0]
    extra = sum(score for score, _ in hits[1:]) * _FIELD_DIMINISHING_FACTOR
    cap = best * _FIELD_MAX_MULTIPLIER.get(field_name, 1.15)
    return min(best + extra, cap)


def _score_category(rule: CategoryRule, fields: list[_FieldText]) -> _CategoryScore:
    gcat_score = 0.0
    title_score = 0.0
    summary_score = 0.0
    note_score = 0.0
    review_score = 0.0
    has_title_strong = False
    has_title_match = False
    evidence: list[EvidenceItem] = []
    seen_hits: set[tuple[str, str]] = set()

    for fld in fields:
        excluded = bool(rule.compiled_exclude_keywords) and _field_has_exclusion(
            fld, rule.compiled_exclude_keywords
        )

        # 1. Google category field matching
        if fld.name == "google_category":
            if excluded:
                continue
            if fld.canonical_target_cat is not None:
                # Field matched a canonical entry in google_categories.json — only award
                # points to its canonical target category (prevents loose leaks like 'Tapas bar' -> Bar).
                if fld.canonical_target_cat == rule.id and fld.canonical_gcat is not None:
                    key = (fld.name, fld.norm.raw)
                    if key not in seen_hits:
                        seen_hits.add(key)
                        pts = GOOGLE_TIER_SCORES.get(fld.canonical_gcat.tier, GOOGLE_EXACT_BONUS)
                        gcat_score = max(gcat_score, pts)
                        evidence.append(EvidenceItem(fld.name, fld.norm.raw, round(pts, 2), rule.id))
                continue

            # Non-canonical google_category: fall back to rule.compiled_google_categories
            best_gcat: CompiledKeyword | None = None
            for gcat in rule.compiled_google_categories:
                if fld.norm.matches_compiled(gcat):
                    if best_gcat is None or len(gcat.raw) > len(best_gcat.raw):
                        best_gcat = gcat
            if best_gcat is not None:
                key = (fld.name, best_gcat.raw)
                if key not in seen_hits:
                    seen_hits.add(key)
                    pts = 3.8 if rule.priority <= 12 else GOOGLE_EXACT_BONUS
                    gcat_score = max(gcat_score, pts)
                    evidence.append(EvidenceItem(fld.name, best_gcat.raw, round(pts, 2), rule.id))
                continue

        if excluded:
            continue

        # 2 & 3. Strong and regular keywords
        norm = fld.norm
        field_hits: list[tuple[float, str]] = []

        for kw in rule.compiled_strong_keywords:
            if norm.matches_compiled(kw):
                key = (fld.name, kw.raw)
                if key in seen_hits:
                    continue
                seen_hits.add(key)
                pts = fld.weight * STRONG_KEYWORD_MULT
                if fld.name == "reviews":
                    if review_score >= REVIEW_SCORE_CAP:
                        continue
                    pts = min(pts, REVIEW_SCORE_CAP - review_score)
                    review_score += pts
                    evidence.append(EvidenceItem(fld.name, kw.raw, round(pts, 2), rule.id))
                else:
                    if fld.name == "title":
                        has_title_strong = True
                        has_title_match = True
                    field_hits.append((pts, kw.raw))
                    evidence.append(EvidenceItem(fld.name, kw.raw, round(pts, 2), rule.id))

        for kw in rule.compiled_keywords:
            if norm.matches_compiled(kw):
                key = (fld.name, kw.raw)
                if key in seen_hits:
                    continue
                seen_hits.add(key)
                pts = fld.weight
                if fld.name == "reviews":
                    if review_score >= REVIEW_SCORE_CAP:
                        continue
                    pts = min(pts, REVIEW_SCORE_CAP - review_score)
                    review_score += pts
                    evidence.append(EvidenceItem(fld.name, kw.raw, round(pts, 2), rule.id))
                else:
                    if fld.name == "title":
                        has_title_match = True
                    field_hits.append((pts, kw.raw))
                    evidence.append(EvidenceItem(fld.name, kw.raw, round(pts, 2), rule.id))

        if field_hits:
            combined = _combine_field_hits(fld.name, field_hits)
            if fld.name == "title":
                title_score += combined
            elif fld.name == "summary":
                summary_score += combined
            elif fld.name == "existing_note":
                note_score += combined
            elif fld.name == "google_category":
                gcat_score = max(gcat_score, combined)

    return _CategoryScore(
        rule=rule,
        gcat_score=gcat_score,
        title_score=title_score,
        summary_score=summary_score,
        note_score=note_score,
        review_score=review_score,
        has_title_strong=has_title_strong,
        has_title_match=has_title_match,
        evidence=evidence,
    )


def _score_cuisine(rule: CuisineRule, fields: list[_FieldText]) -> tuple[float, list[EvidenceItem]]:
    total = 0.0
    review_score = 0.0
    evidence: list[EvidenceItem] = []
    seen_hits: set[tuple[str, str]] = set()

    for fld in fields:
        if rule.compiled_exclude_keywords and _field_has_exclusion(fld, rule.compiled_exclude_keywords):
            continue

        # Canonical 15-language Google category -> cuisine match
        if (
            fld.name == "google_category"
            and fld.canonical_gcat is not None
            and fld.canonical_gcat.cuisine_id == rule.id
        ):
            key = (fld.name, fld.norm.raw)
            if key not in seen_hits:
                seen_hits.add(key)
                total += GOOGLE_CUISINE_BONUS
                evidence.append(
                    EvidenceItem(fld.name, fld.norm.raw, round(GOOGLE_CUISINE_BONUS, 2), f"cuisine:{rule.id}")
                )
            continue

        norm = fld.norm
        for kw in rule.compiled_strong_keywords:
            if norm.matches_compiled(kw):
                key = (fld.name, kw.raw)
                if key in seen_hits:
                    continue
                seen_hits.add(key)
                pts = fld.weight * STRONG_KEYWORD_MULT
                if fld.name == "reviews":
                    if review_score >= REVIEW_SCORE_CAP:
                        continue
                    pts = min(pts, REVIEW_SCORE_CAP - review_score)
                    review_score += pts
                total += pts
                evidence.append(EvidenceItem(fld.name, kw.raw, round(pts, 2), f"cuisine:{rule.id}"))

        for kw in rule.compiled_keywords:
            if norm.matches_compiled(kw):
                key = (fld.name, kw.raw)
                if key in seen_hits:
                    continue
                seen_hits.add(key)
                pts = fld.weight
                if fld.name == "reviews":
                    if review_score >= REVIEW_SCORE_CAP:
                        continue
                    pts = min(pts, REVIEW_SCORE_CAP - review_score)
                    review_score += pts
                total += pts
                evidence.append(EvidenceItem(fld.name, kw.raw, round(pts, 2), f"cuisine:{rule.id}"))

    return total, evidence


def _detect_dietary(rules: list[DietaryRule], fields: list[_FieldText]) -> tuple[list[str], list[EvidenceItem]]:
    """Detect dietary tags strictly from explicit text evidence (never inferred from cuisine)."""
    found: list[str] = []
    evidence: list[EvidenceItem] = []

    for rule in rules:
        matched_kw: tuple[str, str] | None = None
        for fld in fields:
            norm = fld.norm
            if rule.compiled_negations and any(norm.matches_compiled(neg) for neg in rule.compiled_negations):
                continue
            for kw in rule.compiled_keywords:
                if norm.matches_compiled(kw):
                    matched_kw = (fld.name, kw.raw)
                    break
            if matched_kw is not None:
                break
        if matched_kw is not None:
            found.append(rule.id)
            evidence.append(EvidenceItem(matched_kw[0], matched_kw[1], 1.0, f"dietary:{rule.id}"))

    return found, evidence


def _strip_leading_emoji(label: str) -> str:
    parts = label.strip().split(" ", 1)
    if len(parts) == 2 and not parts[0][0].isalnum():
        return parts[1].strip()
    return label.strip()


def _generate_note(
    place: Place,
    locale: LocaleBundle,
    category_rule: CategoryRule,
    cuisine_rule: CuisineRule | None,
    canonical_gcat: GoogleCategoryRule | None = None,
) -> str:
    """Build a concise 'Cuisine or place type | highlight' note in the target locale."""
    cat_name_clean = _strip_leading_emoji(
        locale.category_label(category_rule.id, category_rule.emoji, category_rule.default_name)
    )
    if cuisine_rule is not None and category_rule.is_food:
        head = locale.cuisine_label(cuisine_rule.id, cuisine_rule.default_name)
    else:
        head = cat_name_clean

    if place.needs_review and place.category_id == "other":
        highlight = locale.note_t("unclassified_highlight")
        return locale.note_t("format", head=head, highlight=highlight)

    # 1. Prefer Google's editorial summary directly (no redundant location prefix)
    summary_raw = place.summary1 or place.summary2
    if summary_raw:
        summary_clean = sanitize_untrusted_text(summary_raw, max_len=140)
        if summary_clean:
            return locale.note_t("format", head=head, highlight=summary_clean)

    # 2. Use location only when there is no Google summary
    if place.neighborhood:
        loc_clean = sanitize_untrusted_text(place.neighborhood, max_len=100)
        if loc_clean:
            return locale.note_t("format", head=head, highlight=loc_clean)

    # 3. Localized fallback — never leak raw English keywords into other languages
    if cuisine_rule is not None and category_rule.is_food and cat_name_clean.lower() != head.lower():
        return locale.note_t("format", head=head, highlight=cat_name_clean)

    if canonical_gcat is not None:
        gcat_localized = canonical_gcat.localized_name(locale.code)
        if gcat_localized and gcat_localized.lower() != head.lower():
            return locale.note_t("format", head=head, highlight=gcat_localized)

    highlight = locale.note_t("fallback_highlight", category=cat_name_clean)
    return locale.note_t("format", head=head, highlight=highlight)


def classify_place(
    place: Place,
    *,
    taxonomy: Taxonomy | None = None,
    locale: LocaleBundle | None = None,
    min_confidence: float = 0.35,
    min_score: float = 2.2,
) -> Place:
    """Classify one Place deterministically, returning the updated Place with evidence."""
    tax = taxonomy or load_taxonomy("global")
    loc = locale or load_locale("en")
    fields = _prepare_fields(place, tax)

    cat_map = tax.category_map()
    fallback_id = tax.fallback_category_id if tax.fallback_category_id in cat_map else "other"

    raw_scores: list[_CategoryScore] = []
    for rule in tax.categories:
        if rule.id == fallback_id:
            continue
        cs = _score_category(rule, fields)
        if cs.core_score > 0 or cs.review_score > 0:
            raw_scores.append(cs)

    any_primary = any(cs.has_primary for cs in raw_scores)

    # Identify top Google-category-only food match (no title match) for specificity comparison
    top_gcat_only_food_prio: int | None = None
    top_gcat_only_food_score = 0.0
    for cs in raw_scores:
        if cs.rule.is_food and cs.gcat_score > 0 and not cs.has_title_match:
            if cs.gcat_score > top_gcat_only_food_score:
                top_gcat_only_food_score = cs.gcat_score
                top_gcat_only_food_prio = cs.rule.priority

    scored_cats: list[tuple[float, int, CategoryRule, _CategoryScore]] = []
    for cs in raw_scores:
        # Review words alone must never override Google category or title evidence.
        if any_primary:
            effective_review = min(cs.review_score, REVIEW_CONFIRM_CAP) if cs.has_primary else 0.0
        else:
            effective_review = cs.review_score

        total = cs.core_score + effective_review

        # Specific food dish explicitly named in the title beats a broader Google food category
        # that does not appear in the title (e.g. "... Lahmacun" with Google category "Kebap restoranı",
        # or a Baklava / Kahvaltı title under a generic "Cafe" category).
        if (
            top_gcat_only_food_prio is not None
            and cs.rule.is_food
            and cs.has_title_strong
            and cs.rule.priority > top_gcat_only_food_prio
        ):
            total += TITLE_SPECIALTY_BONUS

        if total > 0:
            scored_cats.append((total, cs.rule.priority, cs.rule, cs))

    # Deterministic sort: highest score, then rule priority, then rule id
    scored_cats.sort(key=lambda item: (-item[0], -item[1], item[2].id))

    if scored_cats:
        top_score, _, top_rule, top_cs = scored_cats[0]
        top_ev = top_cs.evidence
        second_score = scored_cats[1][0] if len(scored_cats) > 1 else 0.0
        second_has_primary = scored_cats[1][3].has_primary if len(scored_cats) > 1 else False
        raw_conf = top_score / (top_score + 4.0)
        # Slightly dampen confidence when two similarly grounded categories are virtually tied
        if (
            second_score > 0
            and top_score - second_score < 0.75
            and (second_has_primary or not top_cs.has_primary)
        ):
            raw_conf *= 0.85
        confidence = round(min(1.0, raw_conf), 3)
    else:
        top_score = 0.0
        top_rule = cat_map.get(fallback_id) or CategoryRule("other", "📍", "Other / Needs Review", is_food=False)
        top_ev = []
        confidence = 0.0

    if top_score < min_score or confidence < min_confidence:
        chosen_rule = cat_map.get(fallback_id) or CategoryRule("other", "📍", "Other / Needs Review", is_food=False)
        chosen_ev = top_ev[:3]
        needs_review = True
        final_conf = round(confidence, 3) if top_score > 0 else 0.0
    else:
        chosen_rule = top_rule
        chosen_ev = top_ev
        needs_review = False
        final_conf = confidence

    # Cuisine axis (only meaningful for food/drink or when strongly evidenced)
    cuisine_rule: CuisineRule | None = None
    cuisine_ev: list[EvidenceItem] = []
    if chosen_rule.is_food or chosen_rule.id == fallback_id:
        scored_cuisines: list[tuple[float, CuisineRule, list[EvidenceItem]]] = []
        for crule in tax.cuisines:
            cscore, cev = _score_cuisine(crule, fields)
            if cscore >= min_score:
                scored_cuisines.append((cscore, crule, cev))
        scored_cuisines.sort(key=lambda item: (-item[0], item[1].id))
        if scored_cuisines:
            _, cuisine_rule, cuisine_ev = scored_cuisines[0]

    # Dietary tags (evidence-only, NEVER inferred from cuisine)
    dietary_tags, dietary_ev = _detect_dietary(tax.dietary, fields)

    place.category_id = chosen_rule.id
    place.category_label = loc.category_label(
        chosen_rule.id,
        fallback_emoji=chosen_rule.emoji,
        fallback_name=chosen_rule.default_name,
    )
    place.cuisine_id = cuisine_rule.id if cuisine_rule else None
    place.cuisine_label = (
        loc.cuisine_label(cuisine_rule.id, cuisine_rule.default_name) if cuisine_rule else ""
    )
    place.continent_id = cuisine_rule.continent if cuisine_rule else None
    place.continent_label = loc.continent_label(place.continent_id) if place.continent_id else ""
    place.dietary_tags = dietary_tags
    place.confidence = final_conf
    place.needs_review = needs_review
    place.evidence = chosen_ev + cuisine_ev + dietary_ev

    # User's own note is NEVER modified (preserved byte-for-byte)!
    if place.existing_note and place.existing_note.strip():
        place.final_note = place.existing_note
        place.note_preserved = True
    else:
        canonical_gcat = next(
            (fld.canonical_gcat for fld in fields if fld.canonical_gcat is not None),
            None,
        )
        place.final_note = _generate_note(
            place=place,
            locale=loc,
            category_rule=chosen_rule,
            cuisine_rule=cuisine_rule,
            canonical_gcat=canonical_gcat,
        )
        place.note_preserved = False

    return place


def classify_places(
    places: list[Place],
    *,
    preset: str = "global",
    custom_taxonomy: str | None = None,
    lang: str = "en",
    min_confidence: float = 0.35,
) -> list[Place]:
    """Classify all places in a list."""
    tax = load_taxonomy(preset=preset, custom_path=custom_taxonomy)
    loc = load_locale(lang)
    return [
        classify_place(p, taxonomy=tax, locale=loc, min_confidence=min_confidence)
        for p in places
    ]
