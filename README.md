# Delco Outdoor

Delco Outdoor is an editorial outdoor-living site and local project-planner demonstration, not an operating landscaping contractor.

The build uses Python 3.10+, Jinja2, and the checked-in data/templates; it makes no network requests. Install the dependency with `python -m pip install Jinja2` if needed. The form server is local-only and must not be exposed publicly.

## Build

From this directory:

```sh
python build.py
```

The generated site is written to `dist/`. Existing output is removed first so deleted routes and assets cannot remain stale. To choose another output directory or public URL:

```sh
python build.py --output dist --site-url http://localhost:8000
```

`SITE_URL` is the environment-variable alternative to `--site-url`; the explicit option takes precedence:

```sh
SITE_URL=http://localhost:8000 python build.py
```

The default is `http://localhost:8000`, deliberately not a fabricated production domain. Set the real public origin at deployment time. Canonical URLs, Open Graph URLs through `canonical`, `sitemap.xml`, and the sitemap declaration in `robots.txt` all use this value. Site links are root-relative, so production hosting at the origin root is recommended.

Preview the static files with:

```sh
python -m http.server 8000 --directory dist
```

Then open <http://localhost:8000>. This static preview does not provide the form's `/api/leads` endpoint, so it cannot save inquiries. To run the separately supplied local-only demo endpoint instead, stop the static preview and run:

```sh
python server.py
```

The database is `data/leads.sqlite3`. To inspect test inquiries locally, use a SQLite viewer or run:

```sh
python -c "import sqlite3; db=sqlite3.connect('data/leads.sqlite3'); [print(row) for row in db.execute('SELECT id, created_at, service, budget, zip, status FROM leads ORDER BY id DESC')]"
```

The demo server stores submissions in its local SQLite database; it does not deliver them to contractors and is not a production lead service. Do not expose it publicly. Static hosts also need to be configured to serve `404.html` with an HTTP 404 status for missing URLs; the basic `http.server` preview uses its own error page.

## Inputs and Python interface

The build reads:

- `data/services.json`: service objects with `slug`, `name`, `category`, `summary`, `intro`, `sections`, `faqs`, `related`, and `sources`.
- `data/locations.json`: location objects with those editorial fields plus `state` and `focus`.
- `data/resources.json`: resource objects with the shared editorial fields.
- `templates/base.html`, `home.html`, `directory.html`, `inner.html`, and `estimate.html`.
- `assets/`: copied verbatim to `dist/assets/` when present.

The reusable interface is:

```python
from build import build_site

counts = build_site(project_root, output_dir, site_url=None)
```

`site_url=None` uses `SITE_URL`, then the localhost default. The returned dictionary contains `html_pages`, `combination_pages`, and `sitemap_urls`. `main(argv=None)` provides the CLI and returns a process status code.

Every rendered page receives the shared Jinja globals `site_url`, `nav`, `services`, `locations`, `path`, `page_title`, `description`, `canonical`, and `noindex`. Inner pages additionally receive `entry` and `kind`; directories receive `directory_kind`.

## Routes and launch counts

| Route | Content |
| --- | --- |
| `/` | Home |
| `/services/` and `/services/{service-slug}/` | Services index and 30 service guides |
| `/service-areas/` and `/service-areas/{location-slug}/` | Areas index and 50 local guides |
| `/resources/{resource-slug}/` | Five resource guides |
| `/service-areas/{location-slug}/{service-slug}/` | 20 specified location/service planning guides |
| `/about/`, `/request-estimate/` | Editorial information and project planner |
| `/privacy/`, `/terms/`, `/thank-you/` | Demonstration disclosures and confirmation |
| `/404.html` | Static-host 404 document |

With the complete launch catalogs this produces **114 HTML documents**: the original 90 pages, 20 combination pages, privacy, terms, confirmation, and the 404 document. The sitemap has **92 URLs**: the original 90 plus privacy and terms.

All 20 combination pages are always `noindex` and excluded from the sitemap. They explicitly disclaim completed local work and contractor availability, link back to the related service guide, and require property-specific verification. Do not make them indexable until genuine local evidence and useful, non-doorway content substantiate each page. The confirmation and 404 pages are also `noindex` and excluded. Combination routes whose slugs are absent from a partial fixture are skipped; the complete launch data renders all 20.

## Tests

The generator tests use isolated temporary data and templates, not the launch catalogs or the shared `dist/`:

```sh
python -m unittest tests.test_build -v
```

They cover collection routes, metadata and canonicals, primary/legal/404 pages, noindex combinations, sitemap and robots rules, asset copying, stale-output cleanup, and CLI environment configuration.

## Demonstration limits

- Editorial content, local notes, stock imagery, and planning combinations are not project portfolios, testimonials, exact property assessments, or proof of contractor work.
- Site conditions, permits, utilities, provider qualifications, availability, and pricing require independent verification.
- Static hosting alone cannot save the estimate form. The optional local-only demo endpoint stores data on the machine running that server and never delivers it to a contractor; it is not suitable for public production capture.
- Privacy and terms copy describes this demonstration only. It is not production legal advice and intentionally invents no operator contact or company details.
- The build itself is offline. Remote stock images, fonts, and external reference links may require network access when a visitor views the rendered site.
