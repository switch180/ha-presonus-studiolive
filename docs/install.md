# Installation

## Requirements

- Home Assistant 2026.10 or newer.
- A StudioLive Series III console on the same network, ideally with a reserved IP address.

## Add the custom repository

1. Open **Marketplace** (formerly HACS) → ⋮ → **Custom repositories**.
2. Repository: `https://github.com/switch180/ha-presonus-studiolive`. Type: **Integration**.
3. Find **A2 for StudioLive Series III**, choose **Download**, and restart Home Assistant.

## Add the console

Home Assistant finds StudioLive consoles on your network by itself, and a **Discovered** card appears under **Settings → Devices & services**. Select **Add**.

- Before any console is set up, Home Assistant notices a console by its network address (PreSonus's MAC prefix) when the console requests or renews its IP address, e.g. after it's switched on. That can take a while.
- Once a console is set up, the integration also listens for the consoles' own announcements and offers new ones within 15 minutes.
- You don't have to wait: **Add integration → A2 for StudioLive Series III** listens for a few seconds and lists the consoles it hears.

After the console is found, a last step asks **what to create**: input channels, FX buses and returns, subgroups, DCA groups, per-input sends, and signal/clip sensors. Main, the aux buses and the mute groups are always created. All of these can be changed later under **Configure**.

You can also go to **Settings → Devices & services → Add integration → A2 for StudioLive Series III**. It lists the consoles it finds; pick yours, or choose **Enter an address manually** and type its IP address (leave the port at 53000).

The console's serial number identifies it. If the console gets a new IP address, Home Assistant follows it automatically the next time it hears the console (within 15 minutes); **Reconfigure** also changes the address. Removing the integration and adding the console again brings back the same device and entity IDs, so dashboards and automations keep working.

## Options

| Option | Default | Effect |
|---|---|---|
| Volume up/down step | 1 dB | Step used by the media player's volume up/down |
| Max level at 100% | 0 dB | The fader level that a media player volume of 100% stands for. Volume up and fades on a media player stop there. Raise it (up to +10 dB) only if your speakers need the headroom. The mixer card and the dB `number` faders always reach +10 dB. |
| Turning a bus off mutes it | on | Bus media players support on/off: off = muted, on = unmuted (and back from −∞). They report *off* while muted or at −∞, else *playing*/*idle*; see [Bus media player state](entities.md#bus-media-player-state). Turn it off for the old always-*on* state. |
| Create scene entities | on | A scene entity for each scene of the project loaded on the console |
| Report a long outage in Repairs | off | Adds an issue under **Settings → Repairs** after 15 minutes without the console, with steps to check; it clears itself when the console is back. No notifications. |
| Input channels | off | Faders, mutes, solos, preamp gain, meters, and (disabled until you enable them) Fat Channel blocks, high-pass, routing and pan for the inputs, returns and talkback |
| FX buses and FX returns | off | Media players, faders and mutes for the FX buses, and the FX returns (with their Fat Channel, high-pass, routing and pan entities, disabled until you enable them) |
| Subgroups | off | Media players, faders and mutes for the subgroups |
| DCA groups | off | DCA faders (in dB) and mutes, named as on the console; DCAs without a name on the console are created disabled |
| Per-input send entities | off | Send level and send on/off for every input × aux mix (needs **Input channels**; disabled by default) |

| Signal and clip sensors | off | Signal and Clip binary sensors per output bus, with their thresholds and timings (see [Entities](entities.md#signal-and-clip-sensors)) |

Channel types and the signal/clip settings are in collapsible sections of the options form. Main, the aux buses and the mute groups always get entities. Turning a channel type off removes its entities from Home Assistant; the rest keep their entity IDs. Turning it back on brings them back with the same IDs.

## Remove the integration

1. **Settings → Devices & services → A2 for StudioLive Series III** → ⋮ → **Delete**. This removes the console's device and entities; nothing on the console changes.
2. To remove the files too: **Marketplace** → *A2 for StudioLive Series III* → ⋮ → **Remove**, then restart Home Assistant.
3. Remove any `studiolive-mixer-card` cards from your dashboards and the StudioLive lines from your `recorder:` excludes.

## Advanced YAML settings

One rarely changed setting lives in `configuration.yaml` and is not in the options form. Restart Home Assistant after changing it.

```yaml
presonus_studiolive:
  turn_on_default_db: -40   # dB, -84 to +10
```

| Setting | Default | Effect |
|---|---|---|
| `turn_on_default_db` (YAML only) | −40 dB | Level a bus goes to when it is turned on while its fader is at −∞ and Home Assistant doesn't know its previous level. Capped at **Max level at 100%**. |

The console itself is still set up in the UI; this block only holds settings.
