# Entities

Names come from the channel names on the console. A bus's entities are named after its device, for example **Monitors** (the media player), **Monitors Aux 5 fader**, **Sub Fader**, **Sub Mute**; input channels keep the console's names, for example **StudioLive 24R Ch 3 Vocal fader**. Fader entity IDs end in `_fader`; up to v0.7.0 they ended in `_volume` (see [Upgrading to 0.7.1](#upgrading-to-071)).

## Upgrading to 0.7.1

**Breaking:** the dB fader numbers are now called **Fader** instead of **Volume**, and their entity IDs end in `_fader` instead of `_volume`, for example `number.studiolive_24r_aux_7_sub_volume` → `number.studiolive_24r_aux_7_sub_fader`. Existing IDs are renamed once when 0.7.1 first starts; IDs that no longer end in `_volume`, or whose new ID is already taken, are left alone (a warning in the log names them).

Home Assistant does not update references to the old IDs. **Update automations, scripts and dashboards that name `number.…_volume` by hand.** Media player IDs, which the mixer card and the blueprints use, don't change.

## Devices

The console is one device. Each output bus (Main, each aux bus, and FX buses and subgroups when they're turned on) is its own device under it, named as on the console: for example **Monitors** for a linked Aux 5/6 pair or **Sub** for Aux 7. A bus device holds that bus's media player, faders, mutes, solos and meters, so you can put it in an area, e.g. Monitors in the Living room. Input channels, mute groups, project/scene and the connection sensor stay on the console device.

Entity IDs don't depend on these devices: they stay the same, for example `media_player.studiolive_24r_aux_5_6_monitors`, also after removing and re-adding the integration. The one change was in v0.7.1, when fader IDs went from `…_volume` to `…_fader` (see [Upgrading to 0.7.1](#upgrading-to-071)).

By default you get Main, the aux buses, the mute groups and the console-wide entities. Inputs, FX, subgroups, DCAs and sends are options (**Settings → Devices & services → A2 for StudioLive Series III → Configure**); see [Options](install.md#options).

| Entity | Per | Notes |
|---|---|---|
| `media_player` | Main, each Aux, FX bus and Subgroup | Turning it **off mutes** the bus (both sides of a linked pair) and **on unmutes** it (option **Turning a bus off mutes it**, on by default); see [Bus state](#bus-media-player-state). Volume 100% = the **Max level at 100%** option (0 dB, unity, by default), so voice commands, tiles and Music Assistant can't push the bus into overdrive. Volume up/down steps in dB and stops at that level. Mute. A linked stereo pair is one entity (device "Monitors"). Attributes: `volume_db`, `max_db`, `is_volume_muted` (also while off), `fader_position` (raw fader 0–1 over the full −84…+10 dB range), `path`, `linked_with`. |
| `number` … fader | every channel and bus | Fader level in dB (−84 to +10). DCA faders are disabled by default. |
| `switch` … mute | every channel and bus | |
| `switch` … solo | inputs, returns, FX returns, aux buses, subgroups, DCAs | Disabled by default. Main and FX buses have no solo. |
| `binary_sensor` Solo active | console | On while anything on the console is soloed |
| `switch` mute groups 1–8 | console | Named as on the console ("Mute group 3" when unnamed). On = the group's mutes are engaged. |
| `number` … preamp gain | inputs | Analog preamp gain in dB. Disabled by default; unavailable when the input source is digital. |
| `number` / `switch` … send | input × aux | Only when the **Per-input send entities** option is on |
| `select` Project / Scene | console | Recalls a project, or a scene in the loaded project. The scene list follows the project loaded on the console; empty slots aren't listed. With no project loaded, Scene has no options and recalling one says so. |
| `sensor` Loaded project / scene | console | |
| `scene` (one per console scene) | scenes of the project loaded on the console | Activating one recalls that scene. Named like the scene, so it shows in the scene picker and works with Assist ("activate Show A"). They follow the console: scenes stored, renamed or deleted are picked up on every project change, reconnect and every 10 minutes. Only the loaded project's scenes exist: when another project is loaded, the old project's scene entities are removed (so a scene name used in several projects stays unambiguous for Assist), and any area, alias or voice setting you gave them is lost. Option **Create scene entities**, on by default. |
| `event` Recall | console | Fires `project_recalled` or `scene_recalled` (attributes `project`, `scene`) when a project or scene is recalled, at the console or from Home Assistant. Use it as an automation trigger. Recalling the scene that is already loaded fires no event. |
| `binary_sensor` Connection | console | Diagnostic. Attributes: `since` (when the link last came up or went down), `outages` (recent outage count), `last_error` (why the last outage happened: *Console not answering (network OK)*, *Unreachable*, *Connection refused*, *Connection closed by the console*), `reconnect_attempts`, `last_seen` (last message from the console). The last two aren't recorded in history. |
| `sensor` Offline since | console | Diagnostic timestamp: when the console went offline; unknown while connected. Always available, so a dashboard can show "offline since 19:24". |
| `binary_sensor` … Signal / Clip | each output bus | Only with the **Signal and clip sensors** option; see below |
| `switch` … gate / compressor / EQ / limiter | inputs, returns, talkback (with **Input channels**); FX returns (with **FX buses and FX returns**) | Fat Channel blocks on/off. Disabled by default. |
| `number` … high-pass | same channels as the Fat Channel switches | High-pass filter cutoff in Hz (24–1000); 0 switches it off. Disabled by default. |
| `switch` … to main / to subgroup A–D | inputs, returns, FX returns, talkback | Routing to the main mix and subgroups. Disabled by default. |
| `sensor` … pan | same channels as the Fat Channel switches | Read-only pan, −100 (left) to 100 (right). Disabled by default. |
| `sensor` … send pan | input × stereo aux pair (with sends) | Read-only. Disabled by default. |
| `number` / `switch` DCA | each DCA group (with **DCA groups**) | DCA fader in dB and mute, named as on the console. DCAs you've named on the console are enabled; the others are created disabled. |
| `binary_sensor` Talkback | console | On while the talkback button is pressed. Read-only. |
| `sensor` Monitor level | console | The monitor level knob, 0–100 %. Read-only, disabled by default. |
| `sensor` SD recorder | console | Recorder status; attributes `recording`, `warnings`, and `record_time` / `remaining_time` as of the last status change (they aren't updated every second, to keep history small). Read-only. |
| `sensor` Firmware | console | Diagnostic: firmware version, `date` attribute. |
| `sensor` Round trip | console | Diagnostic: request/response time in ms, measured once a minute; unknown after a failed measurement. Disabled by default. |
| `sensor` … meter | Main L and R, each aux bus, each input | Peak level of the last second in dB (0 = full scale). Diagnostic, disabled by default; see below. A channel the console doesn't meter stays unknown. |

## Meters and the recorder

Live level meters update about 20 times a second, so they are never stored as entity states. The mixer card receives them directly over Home Assistant's websocket connection, and they don't enter your history database.

The optional meter sensors:

- are disabled by default;
- update at most once a second, with the peak level of the last second;
- have no state class, so Home Assistant keeps no long-term statistics for them;
- record no attributes.

If you enable them, their states still go to the recorder unless you exclude them. Use your console's entity prefix (here `studiolive_24r`) so the glob doesn't catch other integrations' meter sensors:

```yaml
recorder:
  exclude:
    entity_globs:
      - sensor.studiolive_24r_*_meter*
      # optional: fader levels and bus volumes also change often while a fader moves
      - number.studiolive_24r_*
      - media_player.studiolive_24r_*
```

Excluding the media players also drops their on/off history; leave that line out if you want to see when the speakers were muted. The Connection, Signal and Clip binary sensors and **Offline since** change only on edges, so they're fine to keep in history.

## Bus media player state

With **Turning a bus off mutes it** on (the default):

| State | When |
|---|---|
| `off` | The bus is muted, or its fader is at −∞. For a linked pair, the odd (master) side counts. |
| `playing` | On, and the bus's signal detector hears audio. Also whenever it is on and **Signal and clip sensors** is off. |
| `idle` | On, and the signal detector hears silence (signal sensing on). |

Playing and idle come from the same detector as the bus's **Signal** sensor, with the same settings, so they always agree. Audio never turns the bus off: off only means muted or −∞.

- **Turn off:** mutes the bus (both sides of a linked pair).
- **Turn on:** unmutes it. If the fader is at −∞, it also goes back to the last level Home Assistant saw for that bus. If none is known, it goes to the YAML setting `turn_on_default_db` (−40 dB unless set; see [Advanced YAML settings](install.md#advanced-yaml-settings)), never above **Max level at 100%**. A fader above −∞ isn't touched.

With the option off, bus media players are always `on`, as before v0.5.

## Signal and clip sensors

Turn on **Signal and clip sensors** in the options (section *Signal and clip sensors*) to get two binary sensors on each output bus device:

- **Signal** (device class *sound*): on once the bus's peak level has stayed at or above the threshold (−50 dBFS by default, −90 to −10) for the on delay (1 s), off after the off hold (30 s) without audio.
- **Clip** (device class *problem*): on when the bus peaks at or above the clip threshold (−0.5 dBFS), and stays on for the clip hold (30 s) after the last clip.

They're computed from the live meters once a second inside Home Assistant and only change state on those edges, so they are fine to keep in history. A linked pair uses the louder side.

A blueprint mutes a bus (or turns off an amplifier plug) after silence; see [Automations](automations.md). Direct import: [mute after silence](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fswitch180%2Fha-presonus-studiolive%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpresonus_studiolive%2Fmute_after_silence.yaml).

## Action: `presonus_studiolive.fade`

Fades a bus media player or any fader (`number` … fader) to a level in dB over a time:

```yaml
action: presonus_studiolive.fade
target:
  entity_id: media_player.studiolive_24r_aux_7_sub
data:
  volume_db: -20
  duration: 3
```

- On a media player the target is limited to **Max level at 100%**; on a `number` fader it isn't.
- The fade runs in the background, so the automation goes on at once. Add `wait: true` to wait for it to finish.
- Moving the same channel's fader (slider, up/down, the `number`), muting it, or starting another fade on it stops a running fade. On a linked pair, either side counts.

## Action: `presonus_studiolive.recall_scene`

Recalls a project and/or a scene by title or file name (case doesn't matter):

```yaml
action: presonus_studiolive.recall_scene
data:
  project: Sunday service   # optional: without it, the loaded project
  scene: Band               # optional: without it, the project is recalled
```

With more than one console, add `config_entry_id`. An unknown project or scene gives a clear error in the automation trace.

## Layout changes

When you link or unlink a stereo pair, or the console's channel layout changes, the integration reloads itself a couple of seconds later, so the media players and devices match the console without a manual reload.

## Errors in automations

When an action can't reach the console, the automation trace and the phone toast say so, for example "The mixer is not connected." While the connection is down the entities are unavailable. The integration logs one line when the connection drops and one when it's back.

## Fader vs gain

- **Fader** is the channel's level in dB, as on the console. A bus media player's **volume** is the same fader, scaled so 100% is **Max level at 100%**.
- **Preamp gain** sets the input level going into the console.
- **Send level** is how much of an input goes into an aux mix.

Use the fader (or the media player) for "turn the speakers up or down".

## Voice (Assist)

With **Turning a bus off mutes it** on, these work once the bus media players are exposed to Assist:

- "Turn off the monitors" / "Turn on the sub" (mute / unmute);
- "Set the monitors to 30%" (100% = **Max level at 100%**);
- "Turn it down" / "Turn down the living room" (relative volume picks players that are playing, i.e. not muted). Put each bus device in its room's area for area commands.

Notes:

- Assist's relative commands without a name ("turn it down") only pick players that are **playing**. With **Signal and clip sensors** on, a silent bus is *idle*; name it instead ("turn down the monitors").
- Exposing only the speakers you use (Settings → Voice assistants → Expose) keeps Assist from matching other buses.
