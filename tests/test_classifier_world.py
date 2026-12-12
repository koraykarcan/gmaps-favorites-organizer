"""World-food table tests across every inhabited continent, multiple scripts, negatives, dietary, and presets."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from gmaps_organizer import text_norm
from gmaps_organizer.classifier import classify_place
from gmaps_organizer.i18n import SUPPORTED_LOCALES, load_locale
from gmaps_organizer.models import Place
from gmaps_organizer.taxonomy import load_google_categories, load_taxonomy

# (title, google_categories, summary, expected_category, expected_cuisine, expected_continent)
WORLD_FOOD_CASES = [
    # West Africa
    ("Mama Adaeze Jollof & Egusi Kitchen", ["West African restaurant"], "Smoky party jollof rice and pounded yam", "rice_braises", "west_african", "africa"),
    ("Abuja Suya Spot", ["Barbecue restaurant"], "Charcoal-grilled beef suya skewers", "kebab_doner", "west_african", "africa"),
    ("Chez Fatou Thieboudienne", ["Senegalese restaurant"], "Classic Senegalese yassa and thieboudienne", "rice_braises", "west_african", "africa"),
    # East Africa
    ("Addis Injera & Doro Wat", ["Ethiopian restaurant"], "Traditional injera platter with kitfo and shiro", "rice_braises", "east_african", "africa"),
    ("Kilimanjaro Nyama Choma Yard", ["Barbecue restaurant"], "Wood-grilled nyama choma and ugali", "grill_bbq", "east_african", "africa"),
    ("Zanzibar Mishkaki & Urojo Stall", ["Street food"], "Spiced mishkaki skewers and mandazi", "street_food", "east_african", "africa"),
    # North Africa
    ("Riad Atlas Tagine & Couscous", ["Moroccan restaurant"], "Slow-cooked lamb tagine and harira", "rice_braises", "north_african", "africa"),
    ("مطعم كشري النيل", ["Egyptian restaurant"], "كشري مصري وطعمية وفول", "local_comfort", "north_african", "africa"),
    # Southern Africa
    ("Durban Spice Bunny Chow", ["South African restaurant"], "Hollowed loaf filled with Durban curry bunny chow", "curry_spice", "southern_african", "africa"),
    ("Soweto Shisa Nyama Braai", ["Barbecue restaurant"], "Open-fire braai with boerewors and chakalaka", "grill_bbq", "southern_african", "africa"),
    # North America
    ("Hill Country Brisket Smokehouse", ["Barbecue restaurant"], "Oak-smoked Texas BBQ brisket and pulled pork", "grill_bbq", "north_american", "north_america"),
    ("Bayou Gumbo & Jambalaya Kitchen", ["Cajun restaurant"], "Creole gumbo and spicy jambalaya stew", "soups_stews", "north_american", "north_america"),
    ("French Quarter Shrimp Po'Boy", ["Sandwich shop"], "Crispy Louisiana shrimp po'boy sandwich", "burgers_sandwiches", "north_american", "north_america"),
    ("Rue Saint-Denis Poutine Diner", ["Canadian restaurant"], "Quebecois poutine and Montreal smoked meat", "local_comfort", "north_american", "north_america"),
    # Mexico
    ("Taquería El Volcán Al Pastor", ["Taco restaurant"], "Tacos al pastor and birria quesabirria", "tacos_latin", "mexican", "north_america"),
    ("Comedor Oaxaqueño Mole & Tamales", ["Mexican restaurant"], "Handmade tamales and black mole", "tacos_latin", "mexican", "north_america"),
    # Central America & Caribbean
    ("Pupusería Flor de Izote", ["Salvadoran restaurant"], "Fresh cheese and loroco pupusas", "tacos_latin", "central_american_caribbean", "north_america"),
    ("Kingston Pit Jerk Chicken", ["Jamaican restaurant"], "Pimento-wood jerk chicken and oxtail", "grill_bbq", "central_american_caribbean", "north_america"),
    ("Port of Spain Doubles Stand", ["Street food"], "Trini doubles and roti", "street_food", "central_american_caribbean", "north_america"),
    # Andean & Northern South America
    ("La Ola Cevichería Limeña", ["Seafood restaurant"], "Peruvian ceviche and tiradito", "seafood", "andean_south_american", "south_america"),
    ("Arepería Caracas Dorada", ["Venezuelan restaurant"], "Crisp arepas and tequeños", "tacos_latin", "andean_south_american", "south_america"),
    # Southern Cone & Brazil
    ("Parrilla Don Mateo Asado", ["Argentinian restaurant"], "Wood-fired asado, choripán, and chimichurri", "grill_bbq", "southern_cone_brazilian", "south_america"),
    ("Churrascaria Fogo Sul", ["Churrascaria"], "Brazilian rodizio churrasco and picanha", "grill_bbq", "southern_cone_brazilian", "south_america"),
    # Turkey
    ("Gaziantep Taş Fırın Lahmacun", ["Lahmacun restaurant"], "İnce çıtır Antep lahmacunu", "pizza_flatbread", "turkish", "asia"),
    ("Boğaz Yaprak Dönerci", ["Doner kebab restaurant"], "Odun ateşinde İskender ve yaprak döner", "kebab_doner", "turkish", "asia"),
    ("Tarihi Beyran & Kelle Paça Çorbacısı", ["Soup restaurant"], "Geleneksel beyran ve işkembe çorbası", "soups_stews", "turkish", "asia"),
    # Middle East (Latin + Arabic script)
    ("مطعم شاورما الشام", ["Shawarma restaurant"], "شاورما وفلافل وحمص", "kebab_doner", "middle_eastern", "asia"),
    ("Cedar Tree Manakish Oven", ["Bakery"], "Zaatar manakish and cheese flatbread baked in stone oven", "pizza_flatbread", "middle_eastern", "asia"),
    ("Hadramout Mandi House", ["Yemeni restaurant"], "Slow-roasted lamb mandi and kabsa", "rice_braises", "middle_eastern", "asia"),
    # South Asia (Latin + Devanagari script)
    ("Madras Masala Dosa & Idli", ["South Indian restaurant"], "Crispy masala dosa with sambar and filter coffee", "curry_spice", "south_asian", "asia"),
    ("बीकानेर बिरयानी हाउस", ["Biryani restaurant"], "हैदराबादी बिरयानी और तंदूरी", "curry_spice", "south_asian", "asia"),
    ("Colombo Kottu Roti & Hoppers", ["Sri Lankan restaurant"], "Spicy kottu roti and egg hoppers", "curry_spice", "south_asian", "asia"),
    ("Himalayan Momo Corner", ["Nepalese restaurant"], "Steamed buff and veg momos with achar", "dumplings_dimsum", "south_asian", "asia"),
    # East Asia — Chinese, Japanese, Korean (native scripts + transliteration)
    ("老上海小笼包点心", ["Dim sum restaurant"], "鲜肉小笼包与早茶点心", "dumplings_dimsum", "east_asian_chinese", "asia"),
    ("成都四川火锅馆", ["Hot pot restaurant"], "麻辣四川火锅", "soups_stews", "east_asian_chinese", "asia"),
    ("渋谷豚骨ラーメン横丁", ["Ramen restaurant"], "濃厚とんこつラーメンと餃子", "noodles_ramen", "japanese", "asia"),
    ("銀座おまかせ寿司", ["Sushi restaurant"], "季節の鮨おまかせコース", "sushi_japanese", "japanese", "asia"),
    ("종로 삼겹살 숯불갈비", ["Korean barbecue restaurant"], "숙성 삼겹살과 김치찌개", "grill_bbq", "korean", "asia"),
    ("명동 떡볶이 분식", ["Street food"], "매콤한 떡볶이와 김밥", "street_food", "korean", "asia"),
    # Southeast Asia (Thai, Vietnamese, Indonesian, Malaysian)
    ("ร้านผัดไทยประตูผี", ["Thai restaurant"], "ผัดไทยกุ้งสดและต้มยำ", "noodles_ramen", "southeast_asian", "asia"),
    ("Phở Gia Truyền Hà Nội", ["Pho restaurant"], "Traditional Hanoi beef phở noodle soup", "noodles_ramen", "southeast_asian", "asia"),
    ("Bánh Mì Sài Gòn", ["Sandwich shop"], "Crispy Vietnamese bánh mì baguette sandwich", "burgers_sandwiches", "southeast_asian", "asia"),
    ("Warung Rendang Padang", ["Indonesian restaurant"], "Beef rendang and nasi padang", "rice_braises", "southeast_asian", "asia"),
    # Central Asia & Caucasus (Cyrillic + Latin)
    ("Ташкентский Плов Центр", ["Uzbek restaurant"], "Узбекский плов и самса", "rice_braises", "central_asian_caucasian", "asia"),
    ("Тбилиси Хинкали Дом", ["Georgian restaurant"], "Сочные хинкали с мясом", "dumplings_dimsum", "central_asian_caucasian", "asia"),
    # Europe
    ("Pizzeria Napoletana Da Ciro", ["Neapolitan pizza restaurant"], "Wood-fired sourdough pizza napoletana", "pizza_flatbread", "italian", "europe"),
    ("Boulangerie Croissant d'Or", ["Boulangerie"], "Flaky butter croissants and pain au chocolat", "bakery_pastry", "french", "europe"),
    ("Churrería San Ginés", ["Dessert shop"], "Hot churros con chocolate", "desserts_sweets", "iberian", "europe"),
    ("Ταβέρνα Σουβλάκι Αιγαίο", ["Greek restaurant"], "Traditional souvlaki and gyros", "kebab_doner", "greek_balkan", "europe"),
    ("Kraków Pierogi Bar", ["Polish restaurant"], "Handmade pierogi ruskie", "dumplings_dimsum", "central_european", "europe"),
    ("The Crown Fish & Chips", ["Fish and chips restaurant"], "Crispy cod fish and chips", "seafood", "british_irish_benelux", "europe"),
    ("København Smørrebrød & Bakery", ["Sandwich shop"], "Danish open-faced smørrebrød", "burgers_sandwiches", "nordic", "europe"),
    ("Київський Борщ", ["Ukrainian restaurant"], "Традиційний борщ з пампушками", "soups_stews", "eastern_european", "europe"),
    # Oceania & Pacific
    ("Aotearoa Hāngī Pit", ["Barbecue restaurant"], "Traditional Maori hāngī earth-oven feast", "grill_bbq", "oceanian_pacific", "oceania"),
    ("Honolulu Fresh Poke Bar", ["Seafood restaurant"], "Ahi tuna poke bowl", "seafood", "oceanian_pacific", "oceania"),
    ("Melbourne Meat Pie Bakery", ["Pie shop"], "Aussie meat pie and sausage roll", "bakery_pastry", "oceanian_pacific", "oceania"),
    ("Suva Kava Nakamal", ["Tea house"], "Traditional Pacific kava bar", "coffee_tea", "oceanian_pacific", "oceania"),
]


@pytest.mark.parametrize(
    "title,gcats,summary,exp_cat,exp_cuisine,exp_continent",
    WORLD_FOOD_CASES,
)
def test_world_food_classification(
    title: str,
    gcats: list[str],
    summary: str,
    exp_cat: str,
    exp_cuisine: str,
    exp_continent: str,
) -> None:
    tax = load_taxonomy("global")
    loc = load_locale("en")
    place = Place(index=1, title=title, categories=gcats, summary1=summary)
    res = classify_place(place, taxonomy=tax, locale=loc)
    assert res.category_id == exp_cat, f"{title}: got {res.category_id}, expected {exp_cat} (ev={res.evidence})"
    assert res.cuisine_id == exp_cuisine, f"{title}: got cuisine {res.cuisine_id}, expected {exp_cuisine}"
    assert res.continent_id == exp_continent, f"{title}: got continent {res.continent_id}, expected {exp_continent}"
    assert not res.needs_review
    assert res.confidence >= 0.35
    assert "|" in res.final_note


@pytest.mark.parametrize(
    "title,gcats,expected_cat",
    [
        ("National Museum of Modern Art", ["Art museum"], "museums_culture"),
        ("Turquoise Cove Beach", ["Beach"], "nature_beaches"),
        ("Old Citadel Castle Viewpoint", ["Historical landmark"], "sights_landmarks"),
        ("Grand Harbor Boutique Hotel", ["Boutique hotel"], "hotels_stays"),
        ("Central Station", ["Subway station"], "transport_practical"),
        ("Sakura Hot Spring Onsen", ["Hot spring"], "wellness_sport"),
        ("Indie Vinyl Record Store", ["Record store"], "shopping"),
        ("Artisan Cheese Fromagerie", ["Cheese shop"], "markets_deli"),
    ],
)
def test_non_food_and_market_categories(title: str, gcats: list[str], expected_cat: str) -> None:
    place = Place(index=1, title=title, categories=gcats)
    res = classify_place(place)
    assert res.category_id == expected_cat
    assert not res.needs_review


def test_negative_word_boundary_cases() -> None:
    # 'bar' must NOT match 'barber'
    barber = classify_place(Place(index=1, title="Gentleman's Barber Shop", categories=["Barber shop"]))
    assert barber.category_id == "wellness_sport"
    assert barber.category_id != "bars_nightlife"

    # 'sub' must NOT match 'subway station'
    subway = classify_place(Place(index=2, title="Union Subway Station", categories=["Subway station"]))
    assert subway.category_id == "transport_practical"
    assert subway.category_id != "burgers_sandwiches"

    # 'deli' must NOT match 'Delhi'
    delhi = classify_place(Place(index=3, title="New Delhi Curry House", categories=["Indian restaurant"]))
    assert delhi.category_id == "curry_spice"
    assert delhi.category_id != "markets_deli"


def test_google_category_outweighs_noisy_reviews() -> None:
    place = Place(
        index=1,
        title="Harbor Place",
        categories=["Sushi restaurant"],
        reviews=[
            "We grabbed coffee nearby after dinner and walked past a pizza place.",
            "Nice coffee spot next door.",
        ],
    )
    res = classify_place(place)
    assert res.category_id == "sushi_japanese"
    assert any(ev.field == "google_category" for ev in res.evidence)


def test_low_confidence_routes_to_other_review() -> None:
    vague = classify_place(Place(index=1, title="Aurora 42", categories=[], reviews=[]))
    assert vague.category_id == "other"
    assert vague.needs_review is True
    assert vague.confidence == 0.0


def test_user_note_is_never_modified(tmp_path: Path) -> None:
    original = "  Sit on the terrace\nOrder  the chef's special! 🌶️ — akşam 20:00  "
    place = Place(
        index=1,
        title="Napoli Pizzeria",
        categories=["Pizza restaurant"],
        summary1="Wood-fired Neapolitan pizza",
        neighborhood="Centro Storico",
        existing_note=original,
    )
    res = classify_place(place)
    assert res.final_note.encode("utf-8") == original.encode("utf-8")
    assert res.note_preserved is True

    # Also verify byte-for-byte preservation through CSV import -> classify
    from gmaps_organizer.importer import import_csv

    csv_file = tmp_path / "notes.csv"
    csv_file.write_text(
        'Title,Note,URL\n'
        f'"Napoli Pizzeria","{original}",https://www.google.com/maps/place/Napoli/data=!1s0x1:0x2\n',
        encoding="utf-8",
    )
    imported = import_csv(csv_file)
    classified = classify_place(imported[0], locale=load_locale("tr"))
    assert classified.final_note.encode("utf-8") == original.encode("utf-8")
    assert classified.note_preserved is True


def test_generated_note_concise_and_no_english_leakage() -> None:
    # 1. With Google summary: highlight is Google's summary directly (no clumsy "in <neighborhood> — ...")
    burj = classify_place(
        Place(
            index=1,
            title="Burj Khalifa",
            categories=["Historical landmark"],
            neighborhood="Burj Khalifa - Downtown Dubai",
            summary1="160-story skyscraper & observation deck",
        ),
        locale=load_locale("en"),
    )
    assert burj.final_note == "Sights & Landmarks | 160-story skyscraper & observation deck"
    assert "in Burj Khalifa" not in burj.final_note

    # 2. Without summary: location is used cleanly
    no_summary = classify_place(
        Place(
            index=2,
            title="Burj Khalifa",
            categories=["Historical landmark"],
            neighborhood="Downtown Dubai",
        ),
        locale=load_locale("en"),
    )
    assert no_summary.final_note == "Sights & Landmarks | Downtown Dubai"

    # 3. Non-English locales without summary: zero hardcoded English words or taxonomy keywords
    for lang in ("tr", "ja", "ar", "ru", "ko", "zh-Hans", "hi"):
        loc = load_locale(lang)
        p = classify_place(
            Place(
                index=3,
                title="Sample Venue",
                categories=["Pizza restaurant"],
            ),
            locale=loc,
        )
        assert "|" in p.final_note
        low = p.final_note.lower()
        assert "pizza restaurant" not in low, f"[{lang}] leaked English category into note: {p.final_note}"
        assert "known for" not in low, f"[{lang}] leaked English phrase into note: {p.final_note}"
        assert "saved " not in low, f"[{lang}] leaked English phrase into note: {p.final_note}"
        assert " in " not in low, f"[{lang}] leaked English preposition into note: {p.final_note}"


def test_dietary_tags_strictly_evidence_only() -> None:
    # Turkish kebab / Yemeni mandi MUST NOT infer halal without explicit text evidence!
    kebab = classify_place(Place(index=1, title="Anatolian Kebap House", categories=["Turkish restaurant"]))
    assert "halal" not in kebab.dietary_tags

    mandi = classify_place(Place(index=2, title="Sanaa Mandi Kitchen", categories=["Yemeni restaurant"]))
    assert "halal" not in mandi.dietary_tags

    # Indian restaurant MUST NOT infer vegetarian without explicit text evidence!
    indian = classify_place(Place(index=3, title="Bombay Spice", categories=["Indian restaurant"]))
    assert "vegetarian" not in indian.dietary_tags

    # Explicit evidence DOES tag dietary
    halal_vegan = classify_place(
        Place(
            index=4,
            title="Green Crescent Kitchen",
            categories=["Middle Eastern restaurant"],
            summary1="100% vegan and halal certified kitchen with gluten-free flatbreads",
        )
    )
    assert set(halal_vegan.dietary_tags) == {"vegan", "halal", "gluten_free"}

    # Negation prevents tagging
    negated = classify_place(
        Place(
            index=5,
            title="City Bistro",
            categories=["Bistro"],
            reviews=["Note: this spot is not halal and has no vegan mains."],
        )
    )
    assert "halal" not in negated.dietary_tags
    assert "vegan" not in negated.dietary_tags


def test_turkish_24_preset_matches_original_detailed_lists() -> None:
    tax = load_taxonomy("turkish-24")
    loc = load_locale("tr")
    lahmacun = classify_place(Place(index=1, title="Antep Taş Fırın Lahmacuncu"), taxonomy=tax, locale=loc)
    assert lahmacun.category_id == "tr_lahmacun"
    assert lahmacun.category_label == "🫓 Lahmacun"

    kofte = classify_place(Place(index=2, title="Tarihi İnegöl Köftecisi"), taxonomy=tax, locale=loc)
    assert kofte.category_id == "tr_kofte"
    assert kofte.category_label == "🧆 Köfte"

    borek = classify_place(Place(index=3, title="Boşnak Börekçisi"), taxonomy=tax, locale=loc)
    assert borek.category_id == "tr_borek"
    assert borek.category_label == "🥧 Börek, Simit & Katmer"


def test_custom_taxonomy_file(tmp_path: Path) -> None:
    custom = {
        "id": "coffee-only",
        "name": "My Coffee Lists",
        "fallback_category_id": "other",
        "categories": [
            {
                "id": "roaster",
                "emoji": "🫘",
                "default_name": "Roasters",
                "strong_keywords": ["roastery", "roasters"],
                "is_food": True,
            },
            {
                "id": "other",
                "emoji": "📍",
                "default_name": "Other",
                "is_food": False,
            },
        ],
    }
    p = tmp_path / "custom.json"
    p.write_text(json.dumps(custom), encoding="utf-8")
    tax = load_taxonomy(custom_path=p)
    res = classify_place(Place(index=1, title="Nordic Coffee Roasters"), taxonomy=tax)
    assert res.category_id == "roaster"
    assert res.category_label == "🫘 Roasters"


def test_global_preset_size_and_turkish_24_exact_names() -> None:
    global_tax = load_taxonomy("global")
    assert 25 <= len(global_tax.categories) <= 35

    tr_tax = load_taxonomy("turkish-24")
    loc_tr = load_locale("tr")
    expected_tr24 = {
        "tr_lahmacun": "🫓 Lahmacun",
        "tr_steak": "🥩 Et & Steakhouse",
        "tr_kofte": "🧆 Köfte",
        "tr_kebap": "🍢 Kebap & Ocakbaşı",
        "tr_pide": "🥨 Pide & Etli Ekmek",
        "tr_doner": "🥙 Döner",
        "tr_corba": "🍲 Çorba & Paça",
        "tr_esnaf": "🥘 Esnaf Lokantası, Mantı & Ev Yemekleri",
        "tr_burger": "🍔 Burger",
        "tr_pizza": "🍕 Pizza",
        "tr_sandvic": "🥪 Sandviç & Tost",
        "tr_sokak": "🌭 Sokak Lezzetleri",
        "tr_sik_restoran": "🍽️ Şık Restoran & Dünya Mutfağı",
        "tr_kahvalti": "🍳 Kahvaltı & Brunch",
        "tr_firin": "🥐 Fırın & Kruvasan",
        "tr_borek": "🥧 Börek, Simit & Katmer",
        "tr_tatli": "🍰 Tatlı & Pastane",
        "tr_dondurma": "🍦 Dondurma & Gelato",
        "tr_gezi": "🏛️ Gezilecek Yerler & Noktalar",
        "tr_sarkuteri": "🧀 Şarküteri & Gurme Market",
        "tr_balik": "🐟 Balık, Meyhane & Deniz Ürünleri",
        "tr_asya": "🥢 Asya Mutfağı & Sushi",
        "tr_kahve": "☕ Kahve & Kafe",
        "tr_bar": "🍸 Bar, Pub & Gece",
    }
    tr_ids = [c.id for c in tr_tax.categories if c.id != "other"]
    assert len(tr_ids) == 24
    for cid, exact_label in expected_tr24.items():
        assert loc_tr.category_label(cid) == exact_label


FAILING_GOOGLE_CATEGORY_REGRESSIONS = [
    ("Restoran", "world_restaurants", "tr_sik_restoran", None),
    ("Restaurant", "world_restaurants", "tr_sik_restoran", None),
    ("Türk restoranı", "world_restaurants", "tr_esnaf", "turkish"),
    ("İtalyan restoranı", "world_restaurants", "tr_sik_restoran", "italian"),
    ("Deniz mahsülleri restoranı", "seafood", "tr_balik", None),
    ("Yunan restoranı", "world_restaurants", "tr_sik_restoran", "greek_balkan"),
    ("Fast food lokantası", "street_food", "tr_sokak", None),
    ("Tayland restoranı", "world_restaurants", "tr_asya", "southeast_asian"),
    ("Japon restoranı", "world_restaurants", "tr_asya", "japanese"),
    ("İspanyol restoranı", "world_restaurants", "tr_sik_restoran", "iberian"),
    ("Fransız restoranı", "world_restaurants", "tr_sik_restoran", "french"),
    ("Akdeniz mutfağı restoranı", "world_restaurants", "tr_sik_restoran", None),
    ("Asya Füzyon Restoranı", "world_restaurants", "tr_asya", None),
    ("Doğu Avrupa Restoranı", "world_restaurants", "tr_sik_restoran", "eastern_european"),
    ("Kaliteli yemek restoranı", "fine_dining", "tr_sik_restoran", None),
    ("Et Yemekleri Restoranı", "steak_meat", "tr_steak", None),
    ("Tavuk restoranı", "world_restaurants", "tr_esnaf", None),
    ("Sakatat Barbekü Restoranı", "grill_bbq", "tr_steak", None),
    ("Küçük Porsiyon Restoranı", "world_restaurants", "tr_sik_restoran", None),
    ("Aile restoranı", "local_comfort", "tr_esnaf", None),
    ("Yeme İçme Bölümü", "street_food", "tr_sokak", None),
    ("Tatlı Dükkanı", "desserts_sweets", "tr_tatli", None),
    ("Kek dükkanı", "desserts_sweets", "tr_tatli", None),
    ("Balık ve Patates Cipsi Restoranı", "seafood", "tr_balik", "british_irish_benelux"),
    ("Pazar", "markets_deli", "tr_sarkuteri", None),
    ("Süt Ürünleri Satış Mağazası", "markets_deli", "tr_sarkuteri", None),
    ("Doğal Gıda Satış Yeri", "markets_deli", "tr_sarkuteri", None),
    ("Otopark", "transport_practical", "tr_gezi", None),
    ("Çiçekçi", "shopping", "tr_gezi", None),
]


@pytest.mark.parametrize(
    "gcat,exp_global,exp_tr24,exp_cuisine",
    FAILING_GOOGLE_CATEGORY_REGRESSIONS,
)
def test_previously_failing_google_categories(
    gcat: str,
    exp_global: str,
    exp_tr24: str,
    exp_cuisine: str | None,
) -> None:
    tax_g = load_taxonomy("global")
    tax_t = load_taxonomy("turkish-24")

    res_g = classify_place(Place(index=1, title="Sample Venue", categories=[gcat]), taxonomy=tax_g)
    assert res_g.category_id == exp_global
    assert not res_g.needs_review
    if exp_cuisine is not None:
        assert res_g.cuisine_id == exp_cuisine

    res_t = classify_place(
        Place(index=1, title="Örnek Mekan", categories=[gcat]),
        taxonomy=tax_t,
        locale=load_locale("tr"),
    )
    assert res_t.category_id == exp_tr24
    assert not res_t.needs_review


@pytest.mark.parametrize("lang", SUPPORTED_LOCALES)
def test_google_place_types_all_15_languages(lang: str) -> None:
    """Every Google place-type mapping works across all 15 languages in both presets."""
    tax_g = load_taxonomy("global")
    tax_t = load_taxonomy("turkish-24")
    loc = load_locale(lang)
    rules = load_google_categories()
    assert len(rules) >= 70

    for grule in rules:
        names = grule.names.get(lang)
        assert names, f"{grule.id} missing names for {lang}"
        sample_name = names[0]

        res_g = classify_place(
            Place(index=1, title="Neutral Venue Name", categories=[sample_name]),
            taxonomy=tax_g,
            locale=loc,
        )
        assert res_g.category_id == grule.global_category, (
            f"[{lang}] {grule.id} ({sample_name!r}) -> {res_g.category_id}, expected {grule.global_category}"
        )
        assert not res_g.needs_review
        if grule.cuisine_id is not None:
            assert res_g.cuisine_id == grule.cuisine_id, (
                f"[{lang}] {grule.id} ({sample_name!r}) cuisine -> {res_g.cuisine_id}, expected {grule.cuisine_id}"
            )

        res_t = classify_place(
            Place(index=1, title="Neutral Venue Name", categories=[sample_name]),
            taxonomy=tax_t,
            locale=loc,
        )
        assert res_t.category_id == grule.turkish_24_category, (
            f"[{lang}] tr24 {grule.id} ({sample_name!r}) -> {res_t.category_id}, expected {grule.turkish_24_category}"
        )
        assert not res_t.needs_review


def test_specificity_and_review_isolation_confusions() -> None:
    tax_g = load_taxonomy("global")
    tax_t = load_taxonomy("turkish-24")

    # 1. turkish-24: "... Lahmacun" in title must beat Kebap, Pide, and review text
    for gcat, revs in [
        ("Kebap restoranı", ["Adana kebap güzel, pide de harika"]),
        ("Pideci", ["Kıymalı pide ve kuşbaşılı pide çok iyi"]),
        ("Türk restoranı", ["Kebap ve pide harika"]),
    ]:
        res = classify_place(
            Place(index=1, title="Halil Usta Lahmacun", categories=[gcat], reviews=revs),
            taxonomy=tax_t,
            locale=load_locale("tr"),
        )
        assert res.category_id == "tr_lahmacun", f"Failed for gcat={gcat}: got {res.category_id}"

    # 2. Fine-dining and cuisine restaurants mentioning a bar or steak/pizza in summary/reviews
    fine_g = classify_place(
        Place(
            index=2,
            title="Atelier Horizon",
            categories=["Kaliteli yemek restoranı"],
            summary1="Seasonal tasting menu with a rooftop bar",
            reviews=["Loved the cocktail bar and ribeye steak", "Great pizza next door"],
        ),
        taxonomy=tax_g,
    )
    assert fine_g.category_id == "fine_dining"

    fine_t = classify_place(
        Place(
            index=2,
            title="Atelier Horizon",
            categories=["Kaliteli yemek restoranı"],
            summary1="Seasonal tasting menu with a rooftop bar",
            reviews=["Loved the cocktail bar and ribeye steak"],
        ),
        taxonomy=tax_t,
    )
    assert fine_t.category_id == "tr_sik_restoran"

    italian_g = classify_place(
        Place(
            index=3,
            title="Trattoria Verde",
            categories=["İtalyan restoranı"],
            summary1="Cozy Italian kitchen with a small bar",
            reviews=["Best steak, wood-fired pizza, and cocktails at the bar"],
        ),
        taxonomy=tax_g,
    )
    assert italian_g.category_id == "world_restaurants"
    assert italian_g.cuisine_id == "italian"

    # 3. Breakfast and dessert places must NOT go to Coffee
    breakfast_t = classify_place(
        Place(
            index=4,
            title="Van Kahvaltı Evi",
            categories=["Kahvaltı restoranı"],
            summary1="Serpme kahvaltı with unlimited tea and coffee",
            reviews=["Great Turkish coffee, espresso, latte and tea"],
        ),
        taxonomy=tax_t,
    )
    assert breakfast_t.category_id == "tr_kahvalti"

    dessert_t = classify_place(
        Place(
            index=5,
            title="Tatlı Köşesi",
            categories=["Tatlı Dükkanı"],
            summary1="Baklava, cheesecake, coffee and espresso",
            reviews=["Loved the coffee and latte with dessert"],
        ),
        taxonomy=tax_t,
    )
    assert dessert_t.category_id == "tr_tatli"

    baklava_in_cafe = classify_place(
        Place(
            index=6,
            title="Karaköy Baklavacısı",
            categories=["Kafe"],
            reviews=["Kahve ve çay çok güzel"],
        ),
        taxonomy=tax_t,
    )
    assert baklava_in_cafe.category_id == "tr_tatli"

    # 4. Specific dish beats cuisine-restaurant fallback
    ramen = classify_place(
        Place(index=7, title="Sapporo Ramen House", categories=["Japon restoranı"]),
        taxonomy=tax_g,
    )
    assert ramen.category_id == "noodles_ramen"
    assert ramen.cuisine_id == "japanese"

    # 5. Review words alone must NOT override Google category or title
    plain_rest = classify_place(
        Place(
            index=8,
            title="Corner Table",
            categories=["Restoran"],
            reviews=[
                "Best burger and smash burger in town",
                "Try the neapolitan pizza and ribeye steak",
                "Great cocktail bar and specialty coffee",
            ],
        ),
        taxonomy=tax_g,
    )
    assert plain_rest.category_id == "world_restaurants"


def test_classifier_does_not_renormalize_taxonomy_keywords(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-flaky speed regression test: taxonomy keywords are pre-compiled once, not per place/field."""
    tax = load_taxonomy("global")
    loc = load_locale("en")

    exact_calls = 0
    fold_calls = 0
    orig_exact = text_norm.normalize_exact
    orig_fold = text_norm.normalize_fold

    def counting_exact(s: str) -> str:
        nonlocal exact_calls
        exact_calls += 1
        return orig_exact(s)

    def counting_fold(s: str) -> str:
        nonlocal fold_calls
        fold_calls += 1
        return orig_fold(s)

    monkeypatch.setattr(text_norm, "normalize_exact", counting_exact)
    monkeypatch.setattr(text_norm, "normalize_fold", counting_fold)

    num_places = 25
    reviews = [
        "Great dinner spot with friendly staff and fresh ingredients.",
        "Warm atmosphere, reasonable prices, easy walk from the station.",
        "Ordered two mains and a starter to share, everything arrived hot.",
        "Nice drinks menu and calm patio seating in the evening.",
        "Harika bir deneyimdi, tekrar gelmek isteriz.",
    ]
    for i in range(num_places):
        p = Place(
            index=i + 1,
            title=f"Sample Bistro #{i + 1}",
            categories=["İtalyan restoranı"],
            summary1="Seasonal handmade pasta and regional plates",
            reviews=reviews,
        )
        classify_place(p, taxonomy=tax, locale=loc)

    # Each place has 8 fields (1 category + 1 title + 1 summary + 5 reviews).
    # Zero taxonomy keywords should be normalized during classification.
    assert exact_calls == num_places * 8
    assert fold_calls == 0


def test_classifier_1000_enriched_places_under_10s() -> None:
    tax = load_taxonomy("global")
    loc = load_locale("en")
    reviews = [
        "Lively atmosphere on Friday evening with quick and friendly service.",
        "Main course arrived piping hot with fresh herbs and generous portions.",
        "Loved the house sauce and warm bread; worth booking ahead on weekends.",
        "Clean interior, easy walk from the central transit stop nearby.",
        "Harika bir deneyimdi, lezzetler çok dengeli ve taze.",
    ]
    places = [
        Place(
            index=i + 1,
            title=f"Trattoria Sample #{i + 1}",
            categories=["İtalyan restoranı"],
            summary1="Handmade pasta and seasonal Italian dishes",
            reviews=reviews,
        )
        for i in range(1000)
    ]
    t0 = time.perf_counter()
    for p in places:
        classify_place(p, taxonomy=tax, locale=loc)
    elapsed = time.perf_counter() - t0
    assert elapsed < 10.0, f"Classifying 1000 enriched places took {elapsed:.2f}s (target < 10s)"
