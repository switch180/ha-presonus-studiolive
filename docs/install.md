# Installation

## Requirements

- Home Assistant 2026.10 or newer.
- A StudioLive Series III console on the same network, ideally with a reserved IP address.

## Add the custom repository

1. Open **Marketplace** (formerly HACS) → ⋮ → **Custom repositories**.
2. Repository: `https://github.com/switch180/ha-presonus-studiolive`. Type: **Integration**.
3. Find **PreSonus StudioLive**, choose **Download**, and restart Home Assistant.

## Add the console

**Settings → Devices & services → Add integration → PreSonus StudioLive**. Enter the console's IP address. Leave the port at 53000.

The console's serial number identifies it, so an address change can be fixed with **Reconfigure** without losing entities.

## Options

| Option | Default | Effect |
|---|---|---|
| Volume up/down step | 1 dB | Step used by the media player's volume up/down |
| Max level at 100% | 0 dB | The fader level that a media player volume of 100% stands for. Volume up and fades on a media player stop there. Raise it (up to +10 dB) only if your speakers need the headroom. The mixer card and the dB `number` faders always reach +10 dB. |
| Per-input send entities | off | Creates send level and send on/off entities for every input × aux mix (disabled by default) |

## Remove the integration

1. **Settings → Devices & services → PreSonus StudioLive** → ⋮ → **Delete**. This removes the console's device and entities; nothing on the console changes.
2. To remove the files too: **Marketplace** → *PreSonus StudioLive* → ⋮ → **Remove**, then restart Home Assistant.
3. Remove any `studiolive-mixer-card` cards from your dashboards and the StudioLive lines from your `recorder:` excludes.
