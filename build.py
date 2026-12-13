"""Build the Delco Outdoor static site without network access."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree

from jinja2 import Environment, FileSystemLoader, select_autoescape

DEFAULT_SITE_URL = "http://localhost:8000"

# Editorial planning pages only. They stay noindex until real local work substantiates them.
COMBINATION_PAIRS = (
    ("swarthmore-pa", "hardscaping"),
    ("media-pa", "paver-patios"),
    ("swarthmore-pa", "landscape-design"),
    ("wallingford-pa", "yard-drainage"),
    ("springfield-pa", "french-drains"),
    ("media-pa", "retaining-walls"),
    ("glen-mills-pa", "hardscaping"),
    ("wayne-pa", "paver-patios"),
    ("villanova-pa", "outdoor-kitchens"),
    ("bryn-mawr-pa", "landscape-design"),
    ("newtown-square-pa", "hardscaping"),
    ("swarthmore-pa", "native-plants"),
    ("wayne-pa", "landscape-lighting"),
    ("garnet-valley-pa", "paver-patios"),
    ("havertown-pa", "yard-drainage"),
    ("aston-pa", "retaining-walls"),
    ("chadds-ford-pa", "landscape-design"),
    ("glen-mills-pa", "outdoor-kitchens"),
    ("west-chester-pa", "hardscaping"),
    ("newtown-square-pa", "privacy-landscaping"),
)


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, list):
        raise ValueError(f"Expected a JSON array in {path}")
    return value


def build_site(
    project_root: str | Path,
    output_dir: str | Path,
    site_url: str | None = None,
) -> dict[str, int]:
    """Render the site and return output counts."""
    root = Path(project_root).resolve()
    dist = Path(output_dir).resolve()
    inputs = [root / name for name in ("data", "templates", "assets")]
    if dist == root or dist in root.parents or any(
        dist == path or dist in path.parents or path in dist.parents for path in inputs
    ):
        raise ValueError("output_dir must not overlap the project root or input directories")
    raw_site_url = site_url or os.environ.get("SITE_URL") or DEFAULT_SITE_URL
    try:
        parts = urlsplit(raw_site_url)
        port = parts.port  # Validate the port, if supplied.
        valid_site_url = (
            parts.scheme in {"http", "https"}
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
            and not parts.query
            and not parts.fragment
            and not any(char.isspace() for char in raw_site_url)
            and (port is None or 0 < port < 65536)
        )
    except (TypeError, ValueError):
        valid_site_url = False
    if not valid_site_url:
        raise ValueError("SITE_URL must be an absolute HTTP(S) URL without credentials, query, or fragment")
    base_url = raw_site_url.rstrip("/") + "/"

    services = _load_json(root / "data" / "services.json")
    locations = _load_json(root / "data" / "locations.json")
    resources = _load_json(root / "data" / "resources.json")
    for entries, label in ((services, "services"), (locations, "locations"), (resources, "resources")):
        seen: set[str] = set()
        for entry in entries:
            slug = entry.get("slug") if isinstance(entry, dict) else None
            if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
                raise ValueError(f"Invalid slug in {label}: {slug!r}")
            if slug in seen:
                raise ValueError(f"Duplicate slug in {label}: {slug!r}")
            seen.add(slug)
            required = {"name", "summary", "intro", "sections", "faqs", "sources"}
            if label == "services":
                required.update({"category", "related"})
            if label == "locations":
                required.update({"state", "focus", "related"})
            missing = sorted(required - entry.keys())
            if missing:
                raise ValueError(f"Incomplete {label} entry {slug!r}; missing {', '.join(missing)}")
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir(parents=True)
    assets = root / "assets"
    if assets.is_dir():
        shutil.copytree(assets, dist / "assets")
    environment = Environment(
        loader=FileSystemLoader(root / "templates"),
        autoescape=select_autoescape(("html", "xml")),
    )

    indexable_urls: list[str] = []
    rendered_pages = 0
    nav = [
        {"label": "Home", "url": "/"},
        {"label": "Services", "url": "/services/"},
        {"label": "Service areas", "url": "/service-areas/"},
        {"label": "About", "url": "/about/"},
        {"label": "Request an estimate", "url": "/request-estimate/"},
    ]

    link_fragment = environment.from_string(
        '<nav class="related-guides shell" aria-label="{{ title }}">'
        '<h2>{{ title }}</h2><ul>{% for link in links %}'
        '<li><a href="{{ link.url }}">{{ link.label }}</a></li>'
        '{% endfor %}</ul></nav>'
    )

    def render(template_name: str, output_path: Path, **context: Any) -> None:
        nonlocal rendered_pages
        template = environment.get_template(template_name)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        html = template.render(**context)
        links = context.get("contextual_links", [])
        if links:
            fragment = link_fragment.render(title="Continue reading", links=links)
            # The standard inner template contains an article; fixture templates may not.
            end_tag = "</article>" if "</article>" in html else "</main>"
            html = html.replace(end_tag, fragment + end_tag, 1)
        output_path.write_text(html, encoding="utf-8")
        rendered_pages += 1
        if not context["noindex"]:
            indexable_urls.append(context["canonical"])

    render(
        "home.html",
        dist / "index.html",
        site_url=base_url,
        nav=nav,
        services=services,
        locations=locations,
        path="/",
        page_title="Delco Outdoor | Landscaping & Outdoor Living",
        description="Explore landscaping and outdoor living services in Delaware County, Pennsylvania.",
        canonical=base_url,
        noindex=False,
    )
    collections = (
        (services, "services", "service"),
        (locations, "service-areas", "location"),
        (resources, "resources", "resource"),
    )
    for entries, route_prefix, kind in collections:
        for entry in entries:
            path = f"/{route_prefix}/{entry['slug']}/"
            render(
                "inner.html",
                dist / path.lstrip("/") / "index.html",
                site_url=base_url,
                nav=nav,
                services=services,
                locations=locations,
                path=path,
                page_title=(f"Landscaping & Outdoor Living in {entry['name']}, {entry['state']}" if kind == "location" else entry["name"]),
                description=entry["summary"],
                canonical=base_url + path.lstrip("/"),
                noindex=False,
                entry=entry,
                kind=kind,
            )

    for path, title, description, directory_kind in (
        (
            "/services/",
            "Outdoor Services",
            "Explore practical guides to landscaping and outdoor living projects.",
            "services",
        ),
        (
            "/service-areas/",
            "Service Areas",
            "Explore local outdoor planning notes for Delaware County and nearby communities.",
            "locations",
        ),
    ):
        render(
            "directory.html",
            dist / path.lstrip("/") / "index.html",
            site_url=base_url,
            nav=nav,
            services=services,
            locations=locations,
            path=path,
            page_title=title,
            description=description,
            canonical=base_url + path.lstrip("/"),
            noindex=False,
            directory_kind=directory_kind,
        )

    about = {
        "slug": "about",
        "name": "About Delco Outdoor",
        "summary": "An independent editorial guide to outdoor living in Delaware County.",
        "intro": (
            "Delco Outdoor is an editorial concept for researching outdoor projects, "
            "not an operating landscaping contractor."
        ),
        "sections": [
            {
                "title": "Useful context, without invented proof",
                "body": (
                    "Guides focus on questions to ask and site conditions to consider. "
                    "Stock imagery is illustrative and is not presented as completed work."
                ),
            },
            {
                "title": "Project-specific advice",
                "body": (
                    "Property conditions, municipal requirements, utility locations, and "
                    "contractor qualifications must be verified independently before work."
                ),
            },
        ],
        "faqs": [],
        "related": [],
        "sources": [],
    }
    path = "/about/"
    render(
        "inner.html",
        dist / "about" / "index.html",
        site_url=base_url,
        nav=nav,
        services=services,
        locations=locations,
        path=path,
        page_title="About Delco Outdoor",
        description=about["summary"],
        canonical=base_url + path.lstrip("/"),
        noindex=False,
        entry=about,
        kind="page",
        contextual_links=[
            {"url": f"/resources/{item['slug']}/", "label": item["name"]}
            for item in resources
        ],
    )

    path = "/request-estimate/"
    render(
        "estimate.html",
        dist / "request-estimate" / "index.html",
        site_url=base_url,
        nav=nav,
        services=services,
        locations=locations,
        path=path,
        page_title="Request an Estimate",
        description="Use the local-only project planner demonstration; submissions are not delivered to a contractor.",
        canonical=base_url + path.lstrip("/"),
        noindex=False,
    )

    standalone_pages = (
        (
            "/privacy/",
            {
                "slug": "privacy",
                "name": "Privacy",
                "summary": "How the Delco Outdoor local-only project planner demonstration handles information.",
                "intro": (
                    "The project planner is a local-only demonstration. With the supplied demo "
                    "server, form details are stored in a local SQLite database on the computer "
                    "running the demonstration server and are not transmitted to a contractor."
                ),
                "sections": [
                    {
                        "title": "Local demonstration storage",
                        "body": (
                            "The local server is intended for a demonstration on your own computer, "
                            "not a public deployment. On a static-only host the form cannot save. "
                            "Do not enter sensitive information. The demonstration provides no "
                            "contractor delivery, business inbox, or production data-retention process."
                        ),
                    },
                    {
                        "title": "Demonstration notice",
                        "body": (
                            "This page describes only the supplied demonstration and is not "
                            "production legal advice. A real launch requires a reviewed privacy "
                            "policy that identifies the actual operator, vendors, data flows, "
                            "retention practices, and verified contact details."
                        ),
                    },
                ],
                "faqs": [],
                "related": [],
                "sources": [],
            },
            False,
        ),
        (
            "/terms/",
            {
                "slug": "terms",
                "name": "Terms of Use",
                "summary": "Terms for using the Delco Outdoor editorial demonstration.",
                "intro": (
                    "Content is general information, not design, engineering, legal, or "
                    "contracting advice, and using this site creates no contractor relationship."
                ),
                "sections": [
                    {
                        "title": "Verify project decisions",
                        "body": (
                            "Confirm site conditions, utilities, permits, product specifications, "
                            "provider qualifications, pricing, and availability with qualified "
                            "independent professionals before acting. No exact property result, "
                            "contractor service, or project outcome is promised."
                        ),
                    },
                    {
                        "title": "Demonstration scope",
                        "body": (
                            "The estimate form is a local-only demonstration and does not place "
                            "an order or send a request. These demonstration terms are not "
                            "production legal advice and require review before a real launch."
                        ),
                    },
                ],
                "faqs": [],
                "related": [],
                "sources": [],
            },
            False,
        ),
        (
            "/thank-you/",
            {
                "slug": "thank-you",
                "name": "Local project planner confirmation",
                "summary": "Confirmation information for the local-only project planner demonstration.",
                "intro": (
                    "A successful save remains on the local demonstration server and is not "
                    "delivered to a contractor. Visiting this page alone does not save or send anything."
                ),
                "sections": [
                    {
                        "title": "What happens next",
                        "body": (
                            "Return to the service guides or local notes to continue planning. "
                            "To obtain an actual estimate, contact a qualified provider directly "
                            "and independently verify their details."
                        ),
                    }
                ],
                "faqs": [],
                "related": [],
                "sources": [],
            },
            True,
        ),
    )
    for path, entry, noindex in standalone_pages:
        render(
            "inner.html",
            dist / path.lstrip("/") / "index.html",
            site_url=base_url,
            nav=nav,
            services=services,
            locations=locations,
            path=path,
            page_title=entry["name"],
            description=entry["summary"],
            canonical=base_url + path.lstrip("/"),
            noindex=noindex,
            entry=entry,
            kind="page",
        )

    not_found = {
        "slug": "404",
        "name": "Page not found",
        "summary": "The requested Delco Outdoor page could not be found.",
        "intro": "The address may be outdated. Use the navigation to return to the service guides or local notes.",
        "sections": [
            {
                "title": "Continue exploring",
                "body": "Visit the home page, outdoor services directory, or service areas directory for current links.",
            }
        ],
        "faqs": [],
        "related": [],
        "sources": [],
    }
    render(
        "inner.html",
        dist / "404.html",
        site_url=base_url,
        nav=nav,
        services=services,
        locations=locations,
        path="/404.html",
        page_title="Page not found",
        description=not_found["summary"],
        canonical=base_url + "404.html",
        noindex=True,
        entry=not_found,
        kind="page",
    )

    services_by_slug = {entry["slug"]: entry for entry in services}
    locations_by_slug = {entry["slug"]: entry for entry in locations}
    combination_count = 0
    for location_slug, service_slug in COMBINATION_PAIRS:
        if location_slug not in locations_by_slug or service_slug not in services_by_slug:
            # Small data fixtures and partial launches render only substantiated data pairs.
            continue
        location = locations_by_slug[location_slug]
        service = services_by_slug[service_slug]
        place = f"{location['name']}, {location.get('state', 'PA')}"
        entry = {
            "slug": f"{location_slug}/{service_slug}",
            "name": f"{service['name']} in {place}",
            "summary": (
                f"Planning considerations for {service['name'].lower()} projects in {place}; "
                "not a portfolio or claim of local contracting work."
            ),
            "intro": (
                f"Use this guide to connect general {service['name'].lower()} planning "
                f"questions with the conditions of an individual property in {place}. "
                "This editorial page is not evidence of completed local work or contractor availability."
            ),
            "sections": [
                {
                    "title": "Start with the property, not a template",
                    "body": (
                        "Access, grades, drainage, soil, utilities, intended use, and municipal "
                        "requirements vary by individual property. Arrange a qualified on-site "
                        "assessment and verify applicable permits before committing to a design."
                    ),
                },
                {
                    "title": "Local information and next steps",
                    "body": (
                        f"Read the general {service['name']} guide and the {location['name']} "
                        "local notes for additional context. Confirm any provider's licensing, "
                        "insurance, experience, references, and service availability independently."
                    ),
                },
            ],
            "faqs": [
                {
                    "q": "Does this page describe a completed Delco Outdoor project?",
                    "a": (
                        "No. It is general editorial planning information, not a case study, "
                        "testimonial, service guarantee, or evidence of completed local work."
                    ),
                }
            ],
            "related": [service_slug],
            "sources": service.get("sources", []) + location.get("sources", []),
            "service": service,
            "location": location,
            "service_slug": service_slug,
            "location_slug": location_slug,
            "parent_links": [
                {"url": f"/services/{service_slug}/", "label": service["name"]},
                {
                    "url": f"/service-areas/{location_slug}/",
                    "label": f"{location['name']} local notes",
                },
            ],
        }
        path = f"/service-areas/{location_slug}/{service_slug}/"
        render(
            "inner.html",
            dist / path.lstrip("/") / "index.html",
            site_url=base_url,
            nav=nav,
            services=services,
            locations=locations,
            path=path,
            page_title=entry["name"],
            description=entry["summary"],
            canonical=base_url + path.lstrip("/"),
            noindex=True,
            entry=entry,
            kind="combination",
            contextual_links=entry["parent_links"],
        )
        combination_count += 1

    sitemap_namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
    ElementTree.register_namespace("", sitemap_namespace)
    sitemap = ElementTree.Element(f"{{{sitemap_namespace}}}urlset")
    for url in indexable_urls:
        url_element = ElementTree.SubElement(sitemap, f"{{{sitemap_namespace}}}url")
        ElementTree.SubElement(url_element, f"{{{sitemap_namespace}}}loc").text = url
    tree = ElementTree.ElementTree(sitemap)
    ElementTree.indent(tree, space="  ")
    tree.write(dist / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    (dist / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {base_url}sitemap.xml\n",
        encoding="utf-8",
    )

    return {
        "html_pages": rendered_pages,
        "combination_pages": combination_count,
        "sitemap_urls": len(indexable_urls),
    }


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point for an offline build."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="directory containing data/, templates/, and optionally assets/",
    )
    parser.add_argument("--output", type=Path, help="output directory (default: PROJECT_ROOT/dist)")
    parser.add_argument(
        "--site-url",
        help="absolute public base URL; otherwise SITE_URL or http://localhost:8000",
    )
    args = parser.parse_args(argv)
    output = args.output or args.project_root / "dist"
    counts = build_site(args.project_root, output, site_url=args.site_url)
    print(
        f"Built {counts['html_pages']} HTML pages in {output} "
        f"({counts['sitemap_urls']} sitemap URLs; "
        f"{counts['combination_pages']} noindex combination pages)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
