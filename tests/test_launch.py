"""Integration checks for the real launch catalog and templates."""
from pathlib import Path
import tempfile
import unittest

from build import build_site

ROOT = Path(__file__).resolve().parents[1]


class LaunchContentTests(unittest.TestCase):
    def test_location_page_identifies_local_landscaping_intent_in_heading_and_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_site(ROOT, Path(tmp) / 'dist', 'https://example.test')
            page = (Path(tmp) / 'dist/service-areas/swarthmore-pa/index.html').read_text()
            self.assertIn('<title>Landscaping &amp; Outdoor Living in Swarthmore, PA', page)
            self.assertIn('Landscaping &amp; Outdoor Living in Swarthmore, PA</h1>', page)

    def test_hero_includes_prominent_estimate_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_site(ROOT, Path(tmp) / 'dist', 'https://example.test')
            page = (Path(tmp) / 'dist/index.html').read_text()
            self.assertIn('class="button" href="/request-estimate/">Request a project estimate', page)


if __name__ == '__main__':
    unittest.main()
