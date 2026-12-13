import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "locations.json"

SERVICE_SLUGS = {
    "hardscaping", "paver-patios", "flagstone-patios", "retaining-walls",
    "walkways", "paver-driveways", "outdoor-kitchens", "fire-pits",
    "pergolas", "landscape-lighting", "landscape-design",
    "landscape-installation", "garden-design", "native-plants",
    "privacy-landscaping", "tree-shrub-planting", "sod-installation",
    "artificial-turf", "yard-drainage", "french-drains", "grading",
    "erosion-control", "rain-gardens", "irrigation", "lawn-care",
    "mulching", "seasonal-cleanups", "shrub-trimming",
    "aeration-overseeding", "commercial-landscaping",
}

EXPECTED_MARKETS = [
    ("Swarthmore", "PA"), ("Media", "PA"), ("Wallingford", "PA"),
    ("Springfield", "PA"), ("Morton", "PA"), ("Rose Valley", "PA"),
    ("Rutledge", "PA"), ("Ridley Park", "PA"), ("Folsom", "PA"),
    ("Brookhaven", "PA"), ("Aston", "PA"), ("Broomall", "PA"),
    ("Drexel Hill", "PA"), ("Havertown", "PA"), ("Prospect Park", "PA"),
    ("Norwood", "PA"), ("Glenolden", "PA"), ("Secane", "PA"),
    ("Woodlyn", "PA"), ("Lansdowne", "PA"), ("Glen Mills", "PA"),
    ("Garnet Valley", "PA"), ("Chadds Ford", "PA"),
    ("Newtown Square", "PA"), ("Edgmont", "PA"), ("Chester Heights", "PA"),
    ("Thornton", "PA"), ("Boothwyn", "PA"), ("Wayne", "PA"),
    ("Radnor", "PA"), ("Villanova", "PA"), ("Bryn Mawr", "PA"),
    ("Haverford", "PA"), ("Ardmore", "PA"), ("Gladwyne", "PA"),
    ("Devon", "PA"), ("Berwyn", "PA"), ("Paoli", "PA"),
    ("Malvern", "PA"), ("West Chester", "PA"), ("Exton", "PA"),
    ("Kennett Square", "PA"), ("King of Prussia", "PA"),
    ("Conshohocken", "PA"), ("Narberth", "PA"), ("Greenville", "DE"),
    ("Hockessin", "DE"), ("North Wilmington", "DE"),
    ("Swedesboro", "NJ"), ("Mullica Hill", "NJ"),
]


def load_locations():
    with DATA_PATH.open(encoding="utf-8") as source:
        return json.load(source)


class LocationContentTests(unittest.TestCase):
    def test_dataset_is_a_json_array(self):
        self.assertIsInstance(load_locations(), list)

    def test_all_markets_appear_once_in_the_requested_order(self):
        locations = load_locations()
        actual = [(item["name"], item["state"]) for item in locations]
        self.assertEqual(EXPECTED_MARKETS, actual)
        self.assertEqual(50, len(locations))
        slugs = [item["slug"] for item in locations]
        self.assertEqual(len(slugs), len(set(slugs)))
        for (name, state), slug in zip(EXPECTED_MARKETS, slugs):
            expected_slug = f"{name.lower().replace(' ', '-')}-{state.lower()}"
            self.assertEqual(expected_slug, slug)

    def test_every_location_has_the_complete_content_contract(self):
        expected_keys = {
            "slug", "name", "state", "focus", "summary", "intro",
            "sections", "faqs", "related", "sources",
        }
        for item in load_locations():
            with self.subTest(location=item["slug"]):
                self.assertEqual(expected_keys, set(item))
                self.assertGreaterEqual(len(item["focus"]), 24)
                self.assertGreaterEqual(len(item["summary"]), 120)
                self.assertGreaterEqual(len(item["intro"]), 280)
                self.assertGreaterEqual(len(item["sections"]), 3)
                for section in item["sections"]:
                    self.assertEqual({"title", "body"}, set(section))
                    self.assertGreaterEqual(len(section["title"]), 8)
                    self.assertGreaterEqual(len(section["body"]), 320)
                self.assertGreaterEqual(len(item["faqs"]), 2)
                for faq in item["faqs"]:
                    self.assertEqual({"q", "a"}, set(faq))
                    self.assertTrue(faq["q"].endswith("?"))
                    self.assertGreaterEqual(len(faq["a"]), 160)
                self.assertEqual(3, len(item["related"]))
                self.assertEqual(3, len(set(item["related"])))
                self.assertTrue(set(item["related"]).issubset(SERVICE_SLUGS))
                self.assertGreaterEqual(len(item["sources"]), 1)
                for source in item["sources"]:
                    self.assertEqual({"name", "url"}, set(source))
                    self.assertGreaterEqual(len(source["name"]), 4)
                    parsed = urlparse(source["url"])
                    self.assertEqual("https", parsed.scheme)
                    self.assertTrue(parsed.netloc)

    def test_wayne_mailing_name_is_not_treated_as_a_single_municipality(self):
        wayne = next(item for item in load_locations() if item["slug"] == "wayne-pa")
        self.assertIn("confirm the parcel's municipality", wayne["intro"].lower())
        text = " ".join(section["body"] for section in wayne["sections"])
        self.assertNotIn("confirm grading and stormwater requirements with Radnor", text)

    def test_copy_is_distinct_and_avoids_placeholders_or_unsupported_sales_claims(self):
        locations = load_locations()
        prose_fields = []
        for item in locations:
            self.assertIn(item["name"], item["intro"])
            texts = [item["summary"], item["intro"]]
            texts += [section["body"] for section in item["sections"]]
            texts += [faq["a"] for faq in item["faqs"]]
            prose_fields.extend(texts)
            for text in texts:
                with self.subTest(location=item["slug"], text=text[:50]):
                    self.assertNotRegex(text, r"(?i)\b(lorem ipsum|todo|tbd|placeholder)\b")
                    self.assertNotRegex(text, r"(?i)\b(we serve|our team|our contractors|guaranteed|call us)\b")
                    self.assertNotRegex(text, r"\$\s?\d|\b\d{5}(?:-\d{4})?\b")
        normalized = [re.sub(r"\s+", " ", text.strip().lower()) for text in prose_fields]
        self.assertEqual(len(normalized), len(set(normalized)))
        self.assertEqual(50, len({item["intro"] for item in locations}))
        all_questions = [faq["q"] for item in locations for faq in item["faqs"]]
        self.assertEqual(len(all_questions), len(set(all_questions)))


if __name__ == "__main__":
    unittest.main()
