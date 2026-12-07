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
3. In Home Assistant, enable prereleases for this repository once: **Settings → Devices & services → Marketplace** → the *PreSonus StudioLive* device → enable the **Pre-release** switch entity (it is disabled by default). The new version then appears as an update entity.
4. Install the update and restart Home Assistant.

Marketplace can only install tagged releases, not branches. Don't pin git or archive URLs in `manifest.json`: Home Assistant would reinstall them on every boot.

### When the library changes

1. Tag an [aiostudiolive](https://github.com/switch180/aiostudiolive) prerelease first, e.g. `v0.3.0a1`. It is published to PyPI as a prerelease.
2. Pin exactly that version in `manifest.json` and `requirements_test.txt` (and `pyproject.toml`), e.g. `aiostudiolive==0.3.0a1`, then tag the integration prerelease.
3. **Never merge an `aN`/`bN`/`rcN` pin to `main`.** Before the PR to `main`, cut a stable library release and pin it.

## Stable releases

Open a PR from `dev` to `main`. It needs green CI and Validate; Copilot reviews it automatically. Squash-merge it, then tag `vX.Y.Z` on `main`. After the release, reset `dev` to `main`.
