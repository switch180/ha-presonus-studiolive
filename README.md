# A2 for StudioLive Series III

[![CI](https://github.com/switch180/ha-presonus-studiolive/actions/workflows/ci.yml/badge.svg)](https://github.com/switch180/ha-presonus-studiolive/actions/workflows/ci.yml)
[![Validate](https://github.com/switch180/ha-presonus-studiolive/actions/workflows/validate.yml/badge.svg)](https://github.com/switch180/ha-presonus-studiolive/actions/workflows/validate.yml)
[![Docs](https://img.shields.io/badge/docs-github.io-blue)](https://switch180.github.io/ha-presonus-studiolive/)

Control **PreSonus StudioLive Series III** mixers (16R, 24R, 32R, 16, 24, 32, 32S, 32SC, 32SX, 64S) from Home Assistant over your local network. Changes from the console, Universal Control or UC Surface show up in Home Assistant immediately (local push).

> Not affiliated with or endorsed by PreSonus Audio Electronics or Fender.

## Upgrading to 0.7.1

**Breaking:** the dB fader numbers are renamed from *Volume* to *Fader*, and their entity IDs from `number.…_volume` to `number.…_fader` (renamed automatically on upgrade). **Update automations, scripts and dashboards that name `number.…_volume` by hand.** Media player IDs don't change. See [Upgrading to 0.7.1](https://switch180.github.io/ha-presonus-studiolive/entities/#upgrading-to-071).

## Features

- **Discovered automatically**, and identified by serial number, so a new IP address is followed and removing/re-adding keeps entity IDs.
- **A device and a media player for each output bus** (Main, Aux, FX, Subgroups), named as on the console ("Monitors", "Sub"), so you can put speakers in areas. Volume (100% = unity by default), volume up/down in 1 dB steps (configurable), mute, and on/off: off = muted or fader at −∞, otherwise playing (or idle when signal sensing hears silence). "Turn off the monitors" works with Assist. A linked stereo pair such as Aux 5/6 is one device.
- **Choose what you get**, at setup and later under Configure: Main, the aux buses and mute groups always; inputs, FX, subgroups, DCAs, sends and signal/clip sensors are checkboxes.
- **Fader level in dB** (number) for every input, return, bus and DCA. **Mute** (switch) for every channel and bus. **Solo** for inputs, returns, aux buses, subgroups and DCAs (disabled by default), plus a **Solo active** sensor.
- **Mute groups 1-8** (switches), named as on the console.
- **Signal and clip sensors** per bus (an option): "audio present" and "clipped" binary sensors for automations, plus a blueprint that mutes a bus or switches off an amp after silence.
- **Fat Channel** gate/compressor/EQ/limiter on/off, **high-pass** filter and **routing** to main and subgroups for inputs; read-only **pan**, send pan, **talkback**, **monitor level** and **SD recorder** status; firmware and round-trip diagnostics.
- **Preamp gain** for analog inputs (disabled by default; unavailable when the input source is digital).
- **Per-input send levels and send on/off** to each aux mix (an option, off by default).
- **Scenes:** a Home Assistant scene for each console scene (works with Assist and the scene picker), project/scene selects, a `recall_scene` action, and a **Recall** event when a project or scene is recalled at the console.
- **Follows the console:** reloads itself when a stereo link or the channel layout changes.
- **Connection status without notifications:** a Connection sensor with `since`, an **Offline since** timestamp sensor, clear log lines, and optionally a Repairs issue after a long outage.
- **`presonus_studiolive.fade`** action: fade a bus or fader to a level in dB over a time, in the background. A manual change stops it.
- **StudioLive mixer card**: vertical faders with dB readout (the full range up to +10 dB, whatever the volume cap), live level meters, mute buttons and linked-pair labels. It is bundled and registered automatically.
- **Live meters stay out of your database.** The card gets them over Home Assistant's websocket, not as entity states. Optional once-a-second meter sensors are disabled by default.

## Installation (Marketplace / HACS custom repository)

1. In Home Assistant open **Marketplace** (formerly HACS) → ⋮ → **Custom repositories**.
2. Add `https://github.com/switch180/ha-presonus-studiolive`, type **Integration**.
3. Install **A2 for StudioLive Series III**, then restart Home Assistant.
4. The console is discovered automatically: **Settings → Devices & services** shows it; select **Add**. Or **Add integration → A2 for StudioLive Series III** and pick it from the list, or enter its IP address. If its address changes, Home Assistant follows it.

## Options

Under **Settings → Devices & services → A2 for StudioLive Series III → Configure**: volume step, **Max level at 100%** (0 dB), **Turning a bus off mutes it** (on), which channel types get entities, signal/clip sensors with their thresholds, and **Report a long outage in Repairs** (off). One setting is **YAML-only**: `turn_on_default_db` (−40 dB), the level a bus at −∞ is turned on to when its previous level is unknown. See [Installation](https://switch180.github.io/ha-presonus-studiolive/install/#options).

## Removal

Delete the integration under **Settings → Devices & services**, then remove it in Marketplace and restart. See [Installation](https://switch180.github.io/ha-presonus-studiolive/install/#remove-the-integration).

## Automations

Three blueprints (quiet-hours fade, mute after silence, mute when away) and card recipes: see [Automations](https://switch180.github.io/ha-presonus-studiolive/automations/).

## Mixer card

```yaml
type: custom:studiolive-mixer-card
title: Speakers
entities:
  - media_player.studiolive_24r_aux_5_6_monitors
  - media_player.studiolive_24r_aux_7_sub
```

## Documentation

[Installation and options](https://switch180.github.io/ha-presonus-studiolive/install/) · [Entities, states and Assist](https://switch180.github.io/ha-presonus-studiolive/entities/) · [Mixer card](https://switch180.github.io/ha-presonus-studiolive/card/) · [Automations](https://switch180.github.io/ha-presonus-studiolive/automations/) · [Troubleshooting](https://switch180.github.io/ha-presonus-studiolive/troubleshooting/)

## Terminology

**Fader** is the channel's level in dB; a bus media player's **volume** is the same fader, scaled so 100% = the cap. **Preamp gain** is input gain staging. **Send level** is how much of an input goes into an aux mix. They are separate entities.

## Library

The protocol work is done by [aiostudiolive](https://github.com/switch180/aiostudiolive), built on the reverse-engineering of [featherbear/presonus-studiolive-api](https://github.com/featherbear/presonus-studiolive-api).

## License

MIT
