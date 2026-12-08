# Troubleshooting

- **Cannot connect:** check that the console is reachable on TCP 53000 from the Home Assistant host. Universal Control and UC Surface can stay connected at the same time.
- **Entities go unavailable:** the integration reconnects by itself, with a backoff of 2 s rising to 30 s. The **Connection** sensor shows the link state and since when; **Offline since** shows when it dropped. The log gets one warning when the link drops, with the reason, and one line when it's back, with how long it was down and how many attempts it took. The Connection sensor's `last_error` gives the same reason: *Console not answering (network OK)* usually means the console's control service hung (switch it off and on); *Unreachable* means no network path; *Connection refused* means the console is up but not accepting control connections. Diagnostics list the recent outages. With the **Report a long outage in Repairs** option, an outage over 15 minutes shows under Settings → Repairs.
- **Connected but nothing updates, or it never finishes connecting:** if the console accepts the connection but sends no state, its control service has hung. Switch the console off and on.
- **The card's meters stay empty:** the console sends meters to the Home Assistant host over UDP. A firewall or a container network that blocks incoming UDP from the console stops them; faders and mutes still work.
- **Signal and Clip sensors are unavailable, or players never show idle:** they come from the meters, so the same UDP path is needed. Without meters, bus players report *playing* while unmuted.
- **A Repairs issue "… has been offline":** only with the **Report a long outage in Repairs** option. It follows the steps it lists and clears itself when the console reconnects.
- **The mixer card shows "Configuration error":** reload the page. If it stays, check that **Settings → Dashboards → ⋮ → Resources** lists `/presonus_studiolive/studiolive-mixer-card.js` (the integration adds it; with YAML-managed resources add it yourself as a `module`).
- **Preamp gain is unavailable:** that input's source is digital (network or USB), so the analog preamp isn't used.
- **Diagnostics:** Settings → Devices & services → A2 for StudioLive Series III → ⋮ → Download diagnostics. The access code, serial and host are redacted.
- **Debug logging:**

  ```yaml
  logger:
    logs:
      custom_components.presonus_studiolive: debug
      aiostudiolive: debug
  ```

## Discovery finds no mixer

StudioLive consoles announce themselves with a UDP broadcast from port 53000 to 255.255.255.255, port 47809, about every 2.5 seconds. Broadcasts are never routed, so Home Assistant must be on the same VLAN/subnet as the mixer; no firewall rule can carry discovery across VLANs. (In a UniFi zone-based firewall, traffic within one network isn't filtered by zone policies, so there is nothing to allow there.)

- Until a console is set up, use **Add integration → A2 for StudioLive Series III**: it listens for a few seconds and lists the consoles it hears. The background **Discovered** card relies on the console's DHCP requests and can take a while.
- If Home Assistant is on a different VLAN, give it a network interface on the mixer's network, or add the mixer by IP address. For manual setup across VLANs (e.g. UniFi **Settings → Policy Engine (Zones)**), allow TCP 53000 from Home Assistant to the mixer, and UDP from the mixer to Home Assistant for the meters (the mixer sends them to the port the integration registers).
- If Home Assistant runs as a virtual machine, check that its network interface is on the mixer's VLAN and that no hypervisor firewall drops inbound traffic on it (for example Proxmox `firewall=1` with an inbound DROP policy). On the host, `tcpdump -ni <vm tap> udp port 47809` should show the announcements.

## Known limitations

- Series III consoles only (StudioLive 16R/24R/32R, 16/24/32, 32S/32SC/32SX, 64S).
- Channel names update live, but changes to the console layout (linking or unlinking a pair, a different number of channels) need **Reload** of the integration.
- Scene recall needs a project loaded on the console.
- Meters and the signal/clip sensors need UDP from the console to Home Assistant.
- No routing, EQ, dynamics or effects control.
