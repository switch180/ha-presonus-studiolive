# Copilot instructions: ha-presonus-studiolive

This is a Home Assistant custom integration (Marketplace / HACS) for PreSonus StudioLive Series III mixers, domain `presonus_studiolive`. All protocol work belongs in the `aiostudiolive` library (switch180/aiostudiolive). This repo only maps library state to HA entities and ships the Lovelace card.

## Before you finish any change
- `ruff check .` and `ruff format --check .` pass, `pytest` passes (pytest-homeassistant-custom-component runs on Linux only), and `node --check` passes on the card.
- Tests use `aiostudiolive.testing.FakeMixer`, never real hardware.
- **When `aiostudiolive` is bumped** (Dependabot changes `requirements_test.txt`), bump `requirements` in `custom_components/presonus_studiolive/manifest.json` to the same version in the same PR.
- hassfest and the HACS action must pass. Keep `manifest.json` keys sorted (domain, name, then alphabetical) and keep `strings.json` and `translations/en.json` identical.

## Invariants (flag any change that weakens these)
- **Never expose the console access code.** Diagnostics redact `permissions/access_code`, the serial and the host. Never log state dumps.
- **Card safety:** the card writes every Home Assistant value with `textContent` or attributes, never `innerHTML`, and has no third-party imports.
- **Terminology:** "volume" is the fader level (number entity in dB, media_player volume_level = fader position). Preamp gain and send level are separate entities with distinct names.
- **Meters stay out of the recorder.** Live meter levels (about 20 Hz from the console) must never be written as entity states. Stream them to the card through the integration's own websocket subscription, coalesced to 10-20 Hz. Any meter *sensor* entity must be:
  - disabled by default;
  - throttled to 1 Hz or less;
  - without `state_class`, so HA keeps no long-term statistics;
  - set with `_unrecorded_attributes = frozenset({MATCH_ALL})`.

  The docs must give the `recorder: exclude: entity_globs:` snippet for these sensors. Never add a high-rate attribute to an existing entity.
- **Entities:** unique ids are `<serial>_<kind>_<n>_<suffix>`; never change existing ones. Linked aux pairs get one media_player on the odd channel.
- **Workflows:** actions pinned to full commit SHAs, `permissions: {}` with least privilege per job, `persist-credentials: false`. Never check out or run PR code in `workflow_run` / `pull_request_target` jobs. Versions come from tags: the release zip gets its manifest version from the tag, and nothing is committed to main by workflows.
