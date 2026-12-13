"""Contract and editorial checks for Delco Outdoor's JSON content."""
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parents[1]
SERVICE_SLUGS = [
    "hardscaping", "paver-patios", "flagstone-patios", "retaining-walls", "walkways",
    "paver-driveways", "outdoor-kitchens", "fire-pits", "pergolas", "landscape-lighting",
    "landscape-design", "landscape-installation", "garden-design", "native-plants",
    "privacy-landscaping", "tree-shrub-planting", "sod-installation", "artificial-turf",
    "yard-drainage", "french-drains", "grading", "erosion-control", "rain-gardens", "irrigation",
    "lawn-care", "mulching", "seasonal-cleanups", "shrub-trimming", "aeration-overseeding",
    "commercial-landscaping",
]
RESOURCE_SLUGS = [
    "landscaping-costs", "patio-costs", "yard-drainage-guide", "native-plant-guide",
    "landscaping-calendar",
]


def load(name):
    with (ROOT / "data" / name).open(encoding="utf-8") as stream:
        return json.load(stream)


@pytest.fixture(scope="module")
def services():
    return load("services.json")


@pytest.fixture(scope="module")
def resources():
    return load("resources.json")


def test_catalog_has_exact_requested_slugs(services, resources):
    assert [item["slug"] for item in services] == SERVICE_SLUGS
    assert [item["slug"] for item in resources] == RESOURCE_SLUGS


@pytest.mark.parametrize("kind,keys", [
    ("services", {"slug", "name", "category", "summary", "intro", "sections", "faqs", "related", "sources"}),
    ("resources", {"slug", "name", "summary", "intro", "sections", "faqs", "sources"}),
])
def test_items_have_exact_schema_and_substantive_original_copy(kind, keys):
    for item in load(kind + ".json"):
        assert set(item) == keys
        assert item["name"].strip() and item["summary"].strip()
        assert len(item["intro"].split()) >= 35
        assert len(item["sections"]) >= 2
        assert all(set(s) == {"title", "body"} for s in item["sections"])
        assert all(s["title"].strip() and len(s["body"].split()) >= 55 for s in item["sections"])
        assert len(item["faqs"]) >= 2
        assert all(set(f) == {"q", "a"} and f["q"].endswith("?") and len(f["a"].split()) >= 18 for f in item["faqs"])
        assert item["sources"]
        assert all(set(s) == {"name", "url"} and s["name"].strip() for s in item["sources"])
        assert all(urlparse(s["url"]).scheme == "https" and urlparse(s["url"]).netloc for s in item["sources"])
        if kind == "services":
            assert isinstance(item["category"], str) and item["category"].strip()
            assert item["related"] and len(item["related"]) == len(set(item["related"]))
            assert set(item["related"]) <= set(SERVICE_SLUGS) - {item["slug"]}


def test_titles_intros_and_faqs_are_not_reused(services, resources):
    items = services + resources
    for field in ("summary", "intro"):
        assert len({item[field].strip().casefold() for item in items}) == 35
    section_titles = [s["title"].strip().casefold() for item in items for s in item["sections"]]
    assert all(count <= 3 for count in Counter(section_titles).values())
    section_bodies = [s["body"].strip().casefold() for item in items for s in item["sections"]]
    assert len(section_bodies) == len(set(section_bodies))
    questions = [f["q"].strip().casefold() for item in items for f in item["faqs"]]
    assert len(questions) == len(set(questions))


def test_copy_has_no_invented_prices_or_contractor_claims(services, resources):
    text = json.dumps(services + resources)
    assert not re.search(r"\$\s?\d|\b\d[\d,]*\s?(?:dollars|USD)\b", text, re.I)
    assert not re.search(r"\b(?:licensed and insured|best in|#1|guaranteed|free estimates|award.winning|years of experience)\b", text, re.I)
