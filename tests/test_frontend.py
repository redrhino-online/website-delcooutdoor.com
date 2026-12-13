"""Contract tests for the Delco Outdoor frontend.

Run with: python -m unittest tests.test_frontend -v
Only the Jinja templates and static assets are under test; the host application is
responsible for supplying the documented template context and /api/leads endpoint.
"""
from pathlib import Path
import re
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[1]


def fixture_context():
    services = [
        {
            "slug": f"service-{index}",
            "name": f"Garden service {index}",
            "category": ["Planting", "Surfaces", "Care"][index % 3],
            "summary": "An editorial service summary supplied by the host data.",
        }
        for index in range(1, 31)
    ]
    locations = [
        {
            "slug": f"location-{index}",
            "name": f"Community {index}",
            "state": "PA",
            "summary": "A locally specific introduction supplied by the host data.",
        }
        for index in range(1, 51)
    ]
    return {
        "site_url": "https://example.test",
        "nav": [],
        "services": services,
        "locations": locations,
        "path": "/",
        "page_title": "Outdoor rooms, rooted in Delco",
        "description": "An independent editorial guide to outdoor living.",
        "canonical": "https://example.test/",
        "noindex": False,
    }


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.environment = Environment(
            loader=FileSystemLoader(ROOT / "templates"),
            autoescape=select_autoescape(("html", "xml")),
        )

    def render(self, template, **updates):
        context = fixture_context()
        context.update(updates)
        return self.environment.get_template(template).render(**context)

    def test_base_has_metadata_accessibility_and_responsive_navigation(self):
        html = self.render("base.html")
        self.assertIn('<html lang="en"', html)
        self.assertIn('name="description"', html)
        self.assertIn('rel="canonical"', html)
        self.assertIn('property="og:title"', html)
        self.assertIn('property="og:description"', html)
        self.assertIn('href="#main-content"', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('aria-controls="site-navigation"', html)
        self.assertIn('id="main-content"', html)
        self.assertIn('/assets/site.css', html)
        self.assertIn('/assets/site.js', html)

    def test_home_is_data_driven_and_labels_illustrative_photography(self):
        html = self.render("home.html")
        self.assertIn('href="/services/service-1/"', html)
        self.assertIn('href="/service-areas/location-1/"', html)
        self.assertIn("Illustrative stock photography", html)
        self.assertIn("not our projects", html)
        self.assertIn("not yet an operating landscaping business", html)
        self.assertNotIn("testimonial", html.lower())

    def test_service_directory_renders_all_30_services(self):
        html = self.render("directory.html", directory_kind="services")
        self.assertEqual(len(re.findall(r'<a class="directory-entry(?:\s|\")', html)), 30)
        for index in range(1, 31):
            self.assertIn(f'href="/services/service-{index}/"', html)
        self.assertIn("30 ways to consider", html)

    def test_area_directory_renders_all_50_locations(self):
        html = self.render("directory.html", directory_kind="locations")
        self.assertEqual(len(re.findall(r'<a class="directory-entry(?:\s|\")', html)), 50)
        for index in range(1, 51):
            self.assertIn(f'href="/service-areas/location-{index}/"', html)
        self.assertIn("50 local notes", html)

    def test_inner_page_renders_editorial_content_faqs_related_links_and_sources(self):
        entry = {
            "name": "A garden with intention",
            "summary": "A concise reading summary.",
            "intro": "A generous introduction to the subject.",
            "sections": [{"title": "Read the land", "body": "Notice light and water."}],
            "faqs": [{"q": "Where do I begin?", "a": "Begin with observation."}],
            "related": ["service-2", "missing-service"],
            "sources": [{"name": "Extension office", "url": "https://extension.example.test/garden"}],
        }
        html = self.render("inner.html", entry=entry, kind="service")
        self.assertIn("<h1", html)
        self.assertIn("A garden with intention", html)
        self.assertIn("Read the land", html)
        self.assertIn('href="/services/service-2/"', html)
        self.assertNotIn("missing-service", html)
        self.assertIn("<details", html)
        self.assertIn("<summary", html)
        self.assertIn('href="https://extension.example.test/garden"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn('data-kind="service"', html)

    def test_estimate_form_has_the_exact_accessible_lead_contract(self):
        html = self.render("estimate.html")
        for field in ("name", "email", "phone", "description", "service", "budget", "zip", "timeline", "owner", "consent"):
            self.assertRegex(html, rf'name="{field}"')
        self.assertIn('action="/api/leads"', html)
        self.assertIn('method="post"', html)
        self.assertIn('type="email"', html)
        self.assertIn('type="tel"', html)
        self.assertIn('type="checkbox"', html)
        self.assertIn('required', html)
        self.assertIn('id="estimate-preview"', html)
        self.assertIn('id="form-outcome"', html)
        self.assertIn('role="status"', html)
        self.assertIn('Local preview: inquiries are stored on this computer, not sent to contractors.', html)
        self.assertIn('Indicative planning priority', html)
        self.assertIn('not a contractor quote or promise of service', html)
        self.assertNotIn('type="file"', html)
        self.assertNotIn('accept="image', html)

    def test_form_uses_requested_budget_ranges_and_only_supported_service_options(self):
        html = self.render("estimate.html")
        service = re.search(r'<select id="service".*?</select>', html, re.S).group()
        self.assertNotIn('value="not-sure"', service)
        for value in ('under-2500', '2500-10000', '10000-25000', '25000-50000', '50000-plus'):
            self.assertIn('value="' + value + '"', html)

    def test_frontend_javascript_posts_json_and_does_not_fake_unavailable_js_success(self):
        script = (ROOT / "assets" / "site.js").read_text(encoding="utf-8")
        html = self.render("estimate.html")
        self.assertIn("fetch('/api/leads'", script)
        self.assertIn("JSON.stringify(payload)", script)
        self.assertIn("'Content-Type': 'application/json'", script)
        self.assertIn("new FormData(form)", script)
        self.assertIn("form.reportValidity()", script)
        self.assertIn("response.ok", script)
        self.assertIn("not been sent to a contractor", script)
        self.assertIn("aria-busy", script)
        self.assertIn("<noscript>", html)
        self.assertRegex(html, r'<button[^>]+type="submit"[^>]+disabled')
        self.assertNotIn("Math.random", script)

    def test_responsive_styles_collapse_editorial_grids_and_preserve_touch_targets(self):
        css = (ROOT / "assets" / "site.css").read_text(encoding="utf-8")
        self.assertIn("@media (max-width: 840px)", css)
        self.assertIn("@media (max-width: 520px)", css)
        self.assertIn(".home-hero { grid-template-columns: 1fr; }", css)
        self.assertIn(".estimate-layout { grid-template-columns: 1fr; }", css)
        self.assertIn(".directory-layout { grid-template-columns: 1fr; }", css)
        self.assertIn("prefers-reduced-motion: reduce", css)

    def test_base_can_noindex_a_preview_page(self):
        html = self.render("base.html", noindex=True)
        self.assertRegex(html, r'<meta\s+name="robots"\s+content="noindex,\s*nofollow"')


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class BrowserInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Exception as exc:
            cls.playwright.stop()
            raise unittest.SkipTest(f"Chromium unavailable: {exc}")
        cls.environment = Environment(
            loader=FileSystemLoader(ROOT / "templates"),
            autoescape=select_autoescape(("html", "xml")),
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def make_page(self, template, javascript_enabled=True):
        context = self.browser.new_context(
            viewport={"width": 390, "height": 844}, java_script_enabled=javascript_enabled
        )
        self.addCleanup(context.close)
        page = context.new_page()
        html = self.environment.get_template(template).render(**fixture_context())

        def serve(route):
            url = route.request.url
            if url == "http://delco.test/":
                route.fulfill(status=200, content_type="text/html", body=html)
            elif url == "http://delco.test/assets/site.css":
                route.fulfill(status=200, content_type="text/css", body=(ROOT / "assets/site.css").read_text())
            elif url == "http://delco.test/assets/site.js":
                route.fulfill(status=200, content_type="application/javascript", body=(ROOT / "assets/site.js").read_text())
            else:
                route.abort()

        page.route("**/*", serve)
        page.goto("http://delco.test/", wait_until="load")
        return page

    def test_mobile_keyboard_menu_opens_and_escape_restores_focus(self):
        page = self.make_page("home.html")
        toggle = page.locator("[data-menu-toggle]")
        self.assertFalse(page.locator("[data-navigation]").is_visible())
        toggle.focus()
        page.keyboard.press("Enter")
        self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
        self.assertTrue(page.locator("[data-navigation]").is_visible())
        page.keyboard.press("Escape")
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        self.assertTrue(toggle.evaluate("el => el === document.activeElement"))
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_qualification_preview_uses_actual_owner_and_timeline(self):
        page = self.make_page("estimate.html")
        page.select_option("#service", "service-1")
        page.select_option("#budget", "10000-25000")
        page.select_option("#timeline", "1-3-months")
        page.check('input[name="owner"][value="yes"]')
        self.assertIn("Near-term planning", page.locator("#estimate-preview").inner_text())
        page.check('input[name="owner"][value="no"]')
        self.assertIn("Early exploration", page.locator("#estimate-preview").inner_text())
        page.select_option("#timeline", "3-6-months")
        page.check('input[name="owner"][value="yes"]')
        self.assertIn("Thoughtful preparation", page.locator("#estimate-preview").inner_text())

    def test_preview_displays_selected_project_details(self):
        page = self.make_page("estimate.html")
        page.select_option("#service", "service-1")
        page.select_option("#budget", "10000-25000")
        page.fill("#zip", "19081")
        page.select_option("#timeline", "1-3-months")
        page.check('input[name="owner"][value="yes"]')
        preview = page.locator("#estimate-preview").inner_text()
        for expected in ("Garden service 1", "$10,000–$25,000", "19081", "Within 1–3 months", "Yes", "Near-term planning"):
            self.assertIn(expected, preview)

    def test_no_javascript_shows_error_and_disables_submission(self):
        page = self.make_page("estimate.html", javascript_enabled=False)
        self.assertTrue(page.locator("#form-startup").is_visible())
        self.assertTrue(page.locator("[data-submit]").is_disabled())
        self.assertTrue(page.locator("[data-navigation]").is_visible())
