"""Tests for the offline Delco Outdoor static site generator."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from build import build_site


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def make_project(tmp_path: Path) -> Path:
    """Create a small, self-contained project using the shared data contract."""
    project = tmp_path / "project"
    templates = project / "templates"
    templates.mkdir(parents=True)
    (templates / "base.html").write_text(
        "<!doctype html><html><head><title>{{ page_title }}</title>"
        "<meta name=\"description\" content=\"{{ description }}\">"
        "<link rel=\"canonical\" href=\"{{ canonical }}\">"
        "{% if noindex %}<meta name=\"robots\" content=\"noindex,follow\">{% endif %}"
        "</head><body><nav aria-label=\"Global\">{% for link in nav %}"
        "<a href=\"{{ link.url }}\">{{ link.label }}</a>{% endfor %}</nav>"
        "{% block content %}{% endblock %}</body></html>",
        encoding="utf-8",
    )
    (templates / "home.html").write_text(
        "{% extends 'base.html' %}{% block content %}<h1>Delco Outdoor</h1>"
        "{% for item in services %}<a href=\"/services/{{ item.slug }}/\">{{ item.name }}</a>{% endfor %}"
        "{% endblock %}",
        encoding="utf-8",
    )
    (templates / "directory.html").write_text(
        "{% extends 'base.html' %}{% block content %}<h1>{{ page_title }}</h1>"
        "{% if directory_kind == 'services' %}{% for item in services %}"
        "<a href=\"/services/{{ item.slug }}/\">{{ item.name }}</a>{% endfor %}"
        "{% else %}{% for item in locations %}"
        "<a href=\"/service-areas/{{ item.slug }}/\">{{ item.name }}</a>{% endfor %}{% endif %}"
        "{% endblock %}",
        encoding="utf-8",
    )
    (templates / "inner.html").write_text(
        "{% extends 'base.html' %}{% block content %}<main data-kind=\"{{ kind }}\">"
        "<h1>{{ entry.name }}</h1><p>{{ entry.intro }}</p>"
        "{% for section in entry.sections %}<h2>{{ section.title }}</h2><p>{{ section.body }}</p>{% endfor %}"
        "</main>{% endblock %}",
        encoding="utf-8",
    )
    (templates / "estimate.html").write_text(
        "{% extends 'base.html' %}{% block content %}<form action=\"/thank-you/\">"
        "<h1>{{ page_title }}</h1></form>{% endblock %}",
        encoding="utf-8",
    )

    service = {
        "slug": "hardscaping",
        "name": "Hardscaping",
        "category": "Outdoor living",
        "summary": "Hardscape planning and installation.",
        "intro": "Explore hardscape options for your property.",
        "sections": [{"title": "Planning", "body": "Start with site conditions and intended use."}],
        "faqs": [{"q": "Where do I start?", "a": "Start with an on-site assessment."}],
        "related": [],
        "sources": [],
    }
    location = {
        "slug": "media-pa",
        "name": "Media",
        "state": "PA",
        "focus": "Delaware County",
        "summary": "Outdoor project planning in Media.",
        "intro": "Review outdoor improvement options for Media properties.",
        "sections": [{"title": "Local planning", "body": "Recommendations depend on the individual site."}],
        "faqs": [],
        "related": ["hardscaping"],
        "sources": [],
    }
    resource = {
        "slug": "drainage-guide",
        "name": "Drainage Guide",
        "summary": "A practical drainage planning guide.",
        "intro": "Learn what to document before seeking a drainage assessment.",
        "sections": [{"title": "Observe", "body": "Note where water collects after rain."}],
        "faqs": [],
        "sources": [],
    }
    write_json(project / "data" / "services.json", [service])
    write_json(project / "data" / "locations.json", [location])
    write_json(project / "data" / "resources.json", [resource])
    return project


class BuildSiteTests(unittest.TestCase):
    def test_build_generates_home_with_configured_canonical(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tmp_path = Path(temp_dir)
            project = make_project(tmp_path)
            dist = tmp_path / "dist"

            result = build_site(project, dist, site_url="https://example.test/base/")

            home = (dist / "index.html").read_text(encoding="utf-8")
            self.assertIn("<h1>Delco Outdoor</h1>", home)
            self.assertIn(
                '<link rel="canonical" href="https://example.test/base/">', home
            )
            self.assertIn('<a href="/services/hardscaping/">', home)

    def test_build_generates_service_route_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            dist = Path(temp_dir) / "dist"

            result = build_site(project, dist, site_url="https://example.test")

            page = (dist / "services" / "hardscaping" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<main data-kind="service">', page)
            self.assertIn("<h1>Hardscaping</h1>", page)
            self.assertIn(
                '<link rel="canonical" href="https://example.test/services/hardscaping/">',
                page,
            )
            self.assertIn(
                '<meta name="description" content="Hardscape planning and installation.">',
                page,
            )

    def test_build_generates_location_and_resource_routes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            dist = Path(temp_dir) / "dist"

            build_site(project, dist, site_url="https://example.test")

            cases = {
                "service-areas/media-pa/index.html": ("location", "Media"),
                "resources/drainage-guide/index.html": ("resource", "Drainage Guide"),
            }
            for relative_path, (kind, heading) in cases.items():
                with self.subTest(relative_path=relative_path):
                    page = (dist / relative_path).read_text(encoding="utf-8")
                    self.assertIn(f'<main data-kind="{kind}">', page)
                    self.assertIn(f"<h1>{heading}</h1>", page)

    def test_build_generates_directory_and_primary_page_routes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            dist = Path(temp_dir) / "dist"

            build_site(project, dist)

            expected = (
                "services/index.html",
                "service-areas/index.html",
                "about/index.html",
                "request-estimate/index.html",
            )
            for relative_path in expected:
                with self.subTest(relative_path=relative_path):
                    self.assertTrue((dist / relative_path).is_file())
            services_page = (dist / "services" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<a href="/services/hardscaping/">Hardscaping</a>', services_page)
            areas_page = (dist / "service-areas" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<a href="/service-areas/media-pa/">Media</a>', areas_page)
            estimate_page = (dist / "request-estimate" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<form action="/thank-you/">', estimate_page)

    def test_combination_page_is_noindex_and_avoids_unverified_local_claims(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            services_path = project / "data" / "services.json"
            services = json.loads(services_path.read_text(encoding="utf-8"))
            services.append(
                {
                    **services[0],
                    "slug": "paver-patios",
                    "name": "Paver Patios",
                    "summary": "Plan a durable patio around your site and intended use.",
                }
            )
            write_json(services_path, services)
            dist = Path(temp_dir) / "dist"

            build_site(project, dist, site_url="https://example.test")

            output = dist / "service-areas" / "media-pa" / "paver-patios" / "index.html"
            page = output.read_text(encoding="utf-8")
            self.assertIn('<main data-kind="combination">', page)
            self.assertIn('<meta name="robots" content="noindex,follow">', page)
            self.assertIn(
                '<link rel="canonical" href="https://example.test/service-areas/media-pa/paver-patios/">',
                page,
            )
            self.assertIn("not evidence of completed local work", page)
            self.assertIn("individual property", page)

    def test_build_generates_legal_confirmation_and_404_pages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            dist = Path(temp_dir) / "dist"

            build_site(project, dist)

            privacy = (dist / "privacy" / "index.html").read_text(encoding="utf-8")
            self.assertIn("local-only demonstration", privacy)
            self.assertIn("computer running the demonstration server", privacy)
            self.assertIn("not transmitted to a contractor", privacy)
            self.assertNotIn("stored in your browser", privacy)
            self.assertIn("not production legal advice", privacy)
            self.assertTrue((dist / "terms" / "index.html").is_file())
            confirmation = (dist / "thank-you" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn("A successful save remains on the local demonstration server", confirmation)
            self.assertIn('<meta name="robots" content="noindex,follow">', confirmation)
            not_found = (dist / "404.html").read_text(encoding="utf-8")
            self.assertIn("Page not found", not_found)
            self.assertIn('<meta name="robots" content="noindex,follow">', not_found)

    def test_sitemap_and_robots_include_only_indexable_pages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            services_path = project / "data" / "services.json"
            services = json.loads(services_path.read_text(encoding="utf-8"))
            services.append({**services[0], "slug": "paver-patios", "name": "Paver Patios"})
            write_json(services_path, services)
            dist = Path(temp_dir) / "dist"

            build_site(project, dist, site_url="https://example.test/base/")

            sitemap = dist / "sitemap.xml"
            root = ET.parse(sitemap).getroot()
            namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            locations = [node.text for node in root.findall("sm:url/sm:loc", namespace)]
            self.assertIn("https://example.test/base/", locations)
            self.assertIn("https://example.test/base/services/hardscaping/", locations)
            self.assertIn("https://example.test/base/privacy/", locations)
            self.assertNotIn(
                "https://example.test/base/service-areas/media-pa/paver-patios/",
                locations,
            )
            self.assertFalse(any("thank-you" in url or "404" in url for url in locations))
            robots = (dist / "robots.txt").read_text(encoding="utf-8")
            self.assertIn("User-agent: *", robots)
            self.assertIn("Sitemap: https://example.test/base/sitemap.xml", robots)

    def test_build_copies_local_assets_and_removes_stale_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            asset = project / "assets" / "site.css"
            asset.parent.mkdir()
            asset.write_text("body { color: #234; }\n", encoding="utf-8")
            dist = Path(temp_dir) / "dist"
            stale = dist / "services" / "removed" / "index.html"
            stale.parent.mkdir(parents=True)
            stale.write_text("stale", encoding="utf-8")

            build_site(project, dist)

            self.assertEqual(
                (dist / "assets" / "site.css").read_text(encoding="utf-8"),
                "body { color: #234; }\n",
            )
            self.assertFalse(stale.exists())

    def test_contextual_links_expose_resources_and_combination_parent_pages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            services_path = project / "data" / "services.json"
            services = json.loads(services_path.read_text(encoding="utf-8"))
            services.append({**services[0], "slug": "paver-patios", "name": "Paver Patios"})
            write_json(services_path, services)
            dist = Path(temp_dir) / "dist"

            build_site(project, dist)

            about = (dist / "about/index.html").read_text(encoding="utf-8")
            self.assertIn('href="/resources/drainage-guide/"', about)
            combo = (dist / "service-areas/media-pa/paver-patios/index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('href="/service-areas/media-pa/"', combo)
            self.assertIn('href="/services/paver-patios/"', combo)

    def test_build_rejects_output_that_would_delete_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            service_file = project / "data" / "services.json"
            before = service_file.read_text(encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "output"):
                build_site(project, project / "data")

            self.assertEqual(service_file.read_text(encoding="utf-8"), before)

    def test_invalid_or_duplicate_slugs_fail_before_modifying_output(self) -> None:
        for invalid_slug in ("../outside", "../escape/route", "hardscaping"):
            with self.subTest(slug=invalid_slug), tempfile.TemporaryDirectory() as temp_dir:
                project = make_project(Path(temp_dir))
                service_file = project / "data" / "services.json"
                services = json.loads(service_file.read_text(encoding="utf-8"))
                services.append({**services[0], "slug": invalid_slug})
                write_json(service_file, services)
                dist = Path(temp_dir) / "dist"
                dist.mkdir()
                marker = dist / "keep.txt"
                marker.write_text("previous build", encoding="utf-8")

                with self.assertRaisesRegex(ValueError, "slug"):
                    build_site(project, dist)

                self.assertEqual(marker.read_text(encoding="utf-8"), "previous build")

    def test_incomplete_entry_fails_before_removing_previous_build(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            locations_file = project / "data" / "locations.json"
            locations = json.loads(locations_file.read_text(encoding="utf-8"))
            del locations[0]["summary"]
            write_json(locations_file, locations)
            dist = Path(temp_dir) / "dist"
            dist.mkdir()
            marker = dist / "keep.txt"
            marker.write_text("previous build", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "locations.*summary"):
                build_site(project, dist)

            self.assertEqual(marker.read_text(encoding="utf-8"), "previous build")

    def test_rejects_invalid_site_url_before_modifying_output(self) -> None:
        for bad_url in ("example.test", "javascript:alert(1)", "https://example.test/?q=1", "https://example.test/#fragment"):
            with self.subTest(site_url=bad_url), tempfile.TemporaryDirectory() as temp_dir:
                project = make_project(Path(temp_dir))
                dist = Path(temp_dir) / "dist"
                dist.mkdir()
                marker = dist / "keep.txt"
                marker.write_text("previous build", encoding="utf-8")

                with self.assertRaisesRegex(ValueError, "SITE_URL"):
                    build_site(project, dist, site_url=bad_url)

                self.assertEqual(marker.read_text(encoding="utf-8"), "previous build")

    def test_shared_navigation_links_primary_routes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            dist = Path(temp_dir) / "dist"
            build_site(project, dist)
            page = (dist / "services/hardscaping/index.html").read_text(encoding="utf-8")
            for route in ("/", "/about/", "/services/", "/service-areas/", "/request-estimate/"):
                self.assertIn(f'href="{route}"', page)

    def test_cli_uses_site_url_environment_and_returns_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = make_project(Path(temp_dir))
            dist = Path(temp_dir) / "public"
            from build import main

            with patch.dict("os.environ", {"SITE_URL": "https://env.example/"}, clear=True):
                status = main(
                    [
                        "--project-root",
                        str(project),
                        "--output",
                        str(dist),
                    ]
                )

            self.assertEqual(status, 0)
            home = (dist / "index.html").read_text(encoding="utf-8")
            self.assertIn(
                '<link rel="canonical" href="https://env.example/">', home
            )
            robots = (dist / "robots.txt").read_text(encoding="utf-8")
            self.assertIn("Sitemap: https://env.example/sitemap.xml", robots)


if __name__ == "__main__":
    unittest.main()
