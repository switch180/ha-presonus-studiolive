# Contributing

## Checks

Before you push, `ruff check .`, `ruff format --check .` and `node --check custom_components/presonus_studiolive/frontend/studiolive-mixer-card.js` must pass. The tests use pytest-homeassistant-custom-component, which runs on Linux only. On Windows or macOS run them in Docker:

```sh
docker run --rm -v "$PWD:/w" -w /w python:3.14 sh -c "pip install -q -r requirements_test.txt && pytest -q --cov=custom_components/presonus_studiolive --cov-fail-under=95"
```

## Fast test loop (prereleases)

`main` only gets stable releases. Day-to-day work happens on the `dev` branch (or a feature branch with a draft PR); CI and Validate run on every push to `dev`.

To try a build on a real Home Assistant before it is released:

1. Push the change to `dev` and wait for CI to pass.
2. Tag a prerelease above the current stable version, e.g. `v0.4.0b1`, then `v0.4.0b2`, and push the tag. The release workflow builds the zip and publishes a GitHub **prerelease**. The public docs are not updated for prereleases.
3. In Home Assistant, enable prereleases for this repository once: **Settings → Devices & services → Marketplace** → the *A2 for StudioLive Series III* device → enable the **Pre-release** switch entity (it is disabled by default). The new version then appears as an update entity.
4. Install the update and restart Home Assistant.

Marketplace can only install tagged releases, not branches. Don't pin git or archive URLs in `manifest.json`: Home Assistant would reinstall them on every boot.

### When the library changes

1. Tag an [aiostudiolive](https://github.com/switch180/aiostudiolive) prerelease first, e.g. `v0.3.0a1`. It is published to PyPI as a prerelease.
2. Pin exactly that version in `manifest.json` and `requirements_test.txt` (and `pyproject.toml`), e.g. `aiostudiolive==0.3.0a1`, then tag the integration prerelease.
3. **Never merge an `aN`/`bN`/`rcN` pin to `main`.** Before the PR to `main`, cut a stable library release and pin it.

### If GitHub Actions is down

Releases and their assets can be made without Actions. Build the zip exactly as `release.yml` does (set `version` in `manifest.json` to the tag without the `v`, zip the contents of `custom_components/presonus_studiolive` without `__pycache__` as `presonus_studiolive.zip`), push a new prerelease tag and run `gh release create vX.Y.ZbN presonus_studiolive.zip --prerelease --verify-tag --notes "manual build"`. When Actions is back, the queued Release run uploads the same zip again (`--clobber`).

## Stable releases

Open a PR from `dev` to `main`. It needs green CI and Validate; Copilot reviews it automatically. Squash-merge it, then tag `vX.Y.Z` on `main`. Put a short "Upgrade notes" section with behaviour changes at the top of the GitHub release (Marketplace shows it). After the release, reset `dev` to `main`.

## Docs

The docs site is published by the release workflow for stable tags only. A docs-only change goes to `main` through a PR and reaches the site with the next stable (patch) release.
