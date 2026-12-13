# GitHub Pages publishing

## Goal

Publish the generated Delco Outdoor static site to GitHub Pages from GitHub Actions, using the existing Python build and test interfaces.

## User-visible behavior

- A push to `main` runs the test suite, builds the static site, and deploys the result to GitHub Pages.
- A workflow dispatch can run the same deployment manually.
- The generated site uses `https://delcooutdoor.com` as its canonical origin and contains the custom-domain `CNAME` file required by Pages.
- Deployments are serialized so an older run cannot race a newer run.

## Non-goals

- Changing site URL/link generation, content, or the form backend.
- Configuring DNS, domain registration, or the repository's Pages settings.
- Deploying pull-request previews or publishing from branches other than `main`.

## Acceptance criteria

1. **Build and test before deploy** — Given a push to `main` or a manual dispatch, when the workflow executes, then it installs Python 3.10 and Jinja2, runs `python -m unittest tests.test_build -v`, and builds into `dist/` with `https://delcooutdoor.com` as the site URL.
2. **Publish the generated artifact** — Given successful tests and build, when the artifact is prepared, then it includes the contents of `dist/` and a root `CNAME` containing `delcooutdoor.com`, and is deployed using GitHub Pages artifact deployment.
3. **Least privilege** — Given the workflow runs, then repository contents are read-only and the deploy job has only `pages: write` and `id-token: write` permissions required for deployment.
4. **Safe concurrent runs** — Given multiple deployment runs overlap, then concurrency controls prevent competing deployments and do not cancel an in-progress deployment.
5. **No build output committed** — Generated output remains under ignored `dist/`; the workflow deploys the artifact without committing generated files.

## Constraints

- The project site is an offline Python 3.10+ generator requiring Jinja2 (`README.md`).
- Build output is `dist/`; `build.py` supports `--site-url`.
- Root-relative links are compatible with the selected custom domain at the origin root, but not with the repository subpath URL.
- GitHub Pages must be configured in repository settings to use GitHub Actions, and DNS for `delcooutdoor.com` must point to GitHub Pages separately.
- The static deployment does not provide the local-only `/api/leads` form endpoint; preserve the documented demonstration limitation.

## Assumptions

- ASSUMPTION: `main` is the deployment branch; the local checkout is on `main`, but the GitHub default branch was not verified.
- ASSUMPTION: The intended public origin is `https://delcooutdoor.com`, as selected by the repository owner.
- ASSUMPTION: The repository owner will configure GitHub Pages to use Actions and configure DNS independently.

## Plan

1. Add `.github/workflows/pages.yml`: trigger on `push` to `main` and `workflow_dispatch`; test/build; write `dist/CNAME`; upload and deploy with the official Pages actions and least-privilege job permissions.
2. Verify workflow YAML structure and run the same test/build commands locally; confirm `dist/CNAME` content and generated canonical URLs.

## Rollback

Disable or remove `.github/workflows/pages.yml` to stop future deployments. The workflow does not modify tracked source content or commit generated artifacts; restore the previous Pages deployment through GitHub Pages if required.
