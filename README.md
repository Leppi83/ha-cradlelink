<img src="custom_components/cradlelink/brand/icon.png" alt="CradleLink" width="96" height="96">

# CradleLink for Home Assistant

[Deutsch](README.de.md)

Receive CradleLink alerts and track battery level, charging status, and the time of the last message in Home Assistant. Each sender appears as a separate device. Setup uses HTTPS webhooks and requires no YAML or Home Assistant access token.

**Requirements** — Home Assistant Core 2026.12.0 or later and an HTTPS address your sender can reach. Tested with Home Assistant Core 2026.12.4 and the webhook format used by CradleLink for iOS 0.1.22 (build 6).

## Install with HACS

1. Open HACS and select **Custom repositories** from the menu.
2. Add `https://github.com/Leppi83/ha-cradlelink` and select **Integration** as the type.
3. Search HACS for **CradleLink**, download it, and restart Home Assistant.

For manual installation, copy `custom_components/cradlelink` to `/config/custom_components/cradlelink`. Check that `manifest.json` is directly inside that folder, then restart Home Assistant.

## Connect a sender

1. In Home Assistant, go to **Settings → Devices & services → Add integration → CradleLink**. Give the sender a name such as *Nursery*. Keep **Only accept local requests** enabled whenever possible.
2. In the CradleLink iOS app, open **Sender → Settings → External alerts → Home Assistant**. Enter your Home Assistant HTTPS address, including the port if needed. Leave out the path.
3. Copy the secret webhook ID from Home Assistant into the second field in CradleLink. Home Assistant shows this ID only during setup.
4. Choose which alerts to forward. To receive crying alerts even when another receiver acknowledges them, turn off the fallback-only option. CradleLink forwards each alert type at most once every 30 seconds, except for test alerts. Enable battery updates if you want a reading every minute.
5. Save the settings in CradleLink and finish setup in Home Assistant. Send an external test alert from the app. On the Home Assistant device page, check for a new `test` event and its timestamp. A successful HTTP response alone does not confirm delivery.

Repeat these steps for each sender. If you previously used a YAML automation, use the new webhook ID and disable the old automation after the test succeeds.

## Set up notifications

Create a Home Assistant automation that triggers when the alert event entity’s timestamp changes. Check its `event_type` attribute in a condition, then choose a notification action and a destination phone. The integration does not send push notifications automatically.

| Event type | Meaning |
|---|---|
| `cry` | Crying detected |
| `cry_ended` | End of a forwarded crying alert |
| `test` | Test alert |
| `microphone` | Microphone failure |
| `analysis` | Cry detection failure |
| `lost` | CradleLink receiver disconnected |
| `restored` | CradleLink receiver reconnected |

**Last message** records when Home Assistant received a message. The receiver connection events describe the link between CradleLink devices. Neither confirms that the microphone is actively monitoring. Battery and charging sensors become unavailable after 150 seconds without a battery update.

## Webhook security and troubleshooting

Anyone who knows the webhook ID and can reach the endpoint can trigger events. Keep the ID out of screenshots and server logs, and protect your Home Assistant backups.

If a public HTTPS address fails with local requests enabled, check local DNS and make sure your reverse proxy forwards the actual client address. If remote access is necessary, recreate the entry and clear **Only accept local requests**.

To revoke access, remove the integration entry in Home Assistant and disable external forwarding in CradleLink. To rotate the webhook ID, set up the sender again.

## Pair live audio and video

Requires CradleLink for iOS 0.1.24 or later. The existing webhook continues to handle alerts independently. Updating the integration grants no media access.

1. In CradleLink on the iPad, select **Sender**, **Live**, and a **new Wi-Fi pairing**. Leave the pairing window open. The iPad and Home Assistant need Bonjour discovery and IPv4 connectivity. For a Proxmox VM, use a bridged network with multicast access.
2. In Home Assistant open **Settings → Devices & services → CradleLink**. In the menu for the existing sender, select **Reconfigure**. Leave the media option enabled and select the iPad's CL identifier.
3. Compare all six groups of the code. Only if they match, select **Home Assistant · Audio and video**, **Audio only**, or **Video only** on the iPad. Confirm on both devices within one minute. Full, standard, guest and the original sensors-only grant are rejected.
4. Keep this pairing active on the sender. Start the camera locally on the iPad for video. On subsequent sessions select the saved HA receiver or add it alongside your phone. The HA connection itself can serve as the receiver. Keep a direct phone alarm route until you have tested your setup.
5. Open the new camera entity in Home Assistant and start live playback. Enable audio in the player if needed. Audio-only WebRTC sessions carry no video track. When iOS stops the camera, including on screen lock, video goes black after any buffered frames. The microphone can continue while iOS permits capture. The receiver requests media on demand. Streaming can continue during HA's idle timeout or when stream preloading is enabled.

The receiver checks the paired device identity with mutual TLS 1.3. It cannot change the sender settings. Treat access to the camera entity and HA backups as sensitive. The entry contains the receiver identity. Anyone who can view the camera may see or hear the room, including through HA recording or casting features. To revoke access, remove the pairing on the sender and disable media via **Reconfigure**. The webhook remains separate.

## WebRTC dashboard

Starting with 0.4.0, the existing camera uses WebRTC for live dashboard playback. Update in HACS, restart HA and reload the dashboard. No new pairing, extra add-on or YAML change is needed. Use a live camera card and enable sound in the player. Browsers may require a tap. Each viewer receives only the tracks allowed by the sender. Up to four dashboard sessions per camera can run concurrently.

HA terminates the authenticated sender connection and encodes a separate encrypted WebRTC stream for each viewer. The integration uses no external signaling service or configured TURN relay. HA can supply its own browser ICE settings. The browser needs a working route to HA's WebRTC candidates, typically UDP on negotiated ports. HTTPS access alone may be insufficient across VLANs, VPNs and reverse proxies. No automatic HLS fallback is advertised for this dashboard. Test in the HA network first if playback stalls. Do not expose UDP ports to the internet for this setup.

The camera.play_stream action still uses HLS and can run alongside WebRTC. HLS buffering and the HA stream idle timeout still apply to Cast. Closing a dashboard session releases its own media demand without stopping other viewers. Test live playback and alarms separately.

## Video quality and pairing

With iOS 0.1.30 and integration 0.3.0, compatible senders offer only the three Home Assistant media roles for a recognized HA request. Compare the code before granting access. When the Bonjour hint is missing, choose the media role manually. Existing pairings work after updating both ends.

With video off, select Economy (320 × 240, up to 4 fps), Standard (640 × 480, up to 8 fps, default), or HD (1280 × 720, up to 10 fps). Start video before opening the dashboard. Older active viewers limit the shared source to 320 pixels. HA fixes its HLS output format when playback starts. After changing quality, stop all viewers and let the HA stream expire before reopening it. Camera availability, bandwidth and the 256 KiB JPEG limit can reduce quality or frame rate.

## Separate VLANs

Starting with CradleLink for iOS 0.1.27, pairing and signed connections work across VLANs automatically. No network setting is needed. Select **Home Assistant · Audio and video** for a Nest Hub. Existing signed pairings keep their permissions. If you have 0.1.26, update the iPad or enable **Home Assistant on another local network** before pairing.

Both endpoints need private IPv4 addresses (RFC 1918). Forward Bonjour for `_cradlepair._tcp` and `_cradlelive._tcp`. Allow HA to connect to the iPad's advertised TCP ports and allow return traffic. Ports can change. Limit firewall rules to these hosts. Discovery alone does not establish TCP reachability. No internet port forwarding is required. Pairing warnings identify the step (`resolve`, `tcp_connect`, `exchange`, `confirm`) and exception type without the error text or keys.

The dashboard and Nest Hub share the same sender connection. Use a live camera card and the same camera entity in the action below. The Hub must also be able to reach HA's media URL.

## Play on Google Nest

### Recommended for Nest Hub – cast a WebRTC dashboard view

A first-generation Nest Hub played video and sound with HA Core 2026.12.3, CradleLink 0.4.0 and Advanced Camera Card 8.3.0. The video appeared nearly live. Audio delay was not measured. The standard card stayed muted in that test.

1. Configure Google Cast and a HA HTTPS URL reachable from the Hub. Install Advanced Camera Card through HACS. Select Live, enable microphone and camera on the sender and grant Home Assistant audio and video access.
2. Create a dedicated view containing only this camera, for example `/dashboard-cradlelink/live`. Paste this into the manual card YAML editor and replace the camera entity ID. Audio starts automatically when selected and visible. Use this view only on trusted displays.

```yaml
type: custom:advanced-camera-card
cameras:
  - camera_entity: camera.cradlelink
    live_provider: ha
view:
  default: live
live:
  auto_unmute: [selected, visible]
  auto_mute: []
```

3. Create a script under Settings → Automations & scenes → Scripts. Paste this into the YAML editor and replace both player IDs and both path components. The script interrupts current playback. The three-second startup delay is separate from ongoing playback latency.

```yaml
alias: CradleLink Nest Hub
mode: restart
sequence:
  - action: media_player.turn_off
    target:
      entity_id: media_player.nest_hub
  - delay: "00:00:03"
  - action: cast.show_lovelace_view
    data:
      entity_id: media_player.nest_hub
      dashboard_path: dashboard-cradlelink
      view_path: live
```

To stop, call `media_player.turn_off` on the Hub. A dashboard button can run the same script. For missing sound, check the following readings.

### Connection, sound and alert end

Starting with integration 0.5.0, open the paired device under Settings → Devices & services. Existing media pairings are supported.

| Entity | Meaning |
|---|---|
| Sender connection | Authenticated media session with a received heartbeat, including alarm-only mode. Webhooks alone do not provide this state. |
| Microphone input | A level or audio packet arrived from the sender within two seconds in live mode. This indicates observed input, not the physical iOS switch. |
| Audio received | Recent audio packets, including explicit silence. Level-only reports and HA silence padding do not count. |
| Audio level | Digital RMS level in dBFS, from a floor of −96 to full scale at 0. This is not a room sound pressure reading. |
| Received resolution | Pixel dimensions of a fresh sender JPEG before dashboard encoding. Unavailable without fresh frames. |

The iPad sends audio only in Live mode with active capture, audio permission and a player requesting sound. Otherwise it can send level reports alone. Audio indicators require an audio grant. If audio is arriving at a nonzero level, check player mute, volume and card settings. Exclude the level sensor from Recorder if you do not want a long-term history of sound levels.

With iOS 0.1.32 or later, after HA accepts a `cry` webhook, the sender sends `cry_ended` after 1.5 seconds of continuous non-cry classifications. Analysis failure, interruption and test alerts do not count as quiet. Trigger automations on the alert entity timestamp and filter by `event_type`. Disable fallback-only forwarding to receive alerts even when another device acknowledges them. Set a maximum playback time in case the end event never arrives.

### Slower HLS fallback

Starting with 0.4.1, the usual `camera.play_stream` action targets one-second HLS segments for CradleLink only. With low-latency HLS enabled, the playlist also contains half-second parts. The Nest Hub decides how much to buffer. The WebRTC dashboard remains independent. After the update, restart HA and start a fresh Cast session. No global stream settings or new pairing are needed.

To measure the actual delay, point the camera at a clock showing seconds and compare it with the original after 30 seconds of playback. Measure startup time separately. If the delay increases over time, compare Standard and HD and check the HA VM load.

Configure Google Cast in HA and replace both example entity IDs in **Developer tools → Actions**. The Nest device must be able to resolve and reach your HA URL. Use a valid HTTPS certificate. No additional public port or direct iPad URL is needed.

If casting a dashboard view fails, try the built-in camera action.

```yaml
action: camera.play_stream
target:
  entity_id: camera.nursery_live_stream
data:
  media_player: media_player.nest_hub
  format: hls
```

For a Nest speaker or audio-only playback, use the administrator action below. It asks HA to send a single-use HTTPS link to the selected player. The link expires after 45 seconds if unused. The player must support a live MP3 response. Keep signed URLs out of logs and automation traces.

```yaml
action: cradlelink.play_audio
target:
  entity_id: camera.nursery_live_stream
data:
  player: media_player.nest_mini
```

Use `media_player.media_stop` on the selected player to stop playback. Casting may replace music or a kiosk session. It does not automatically restore the previous content. No automatic casting is enabled. Try a manual test before adding an automation.

## Monitoring limits

HLS buffers media and can lag behind direct alerts. Never rely on a cast as the only alarm path. The HA receiver needs working LAN connectivity and has no Bluetooth fallback. Webhook events missed during a network outage are not delivered later. Media compatibility has been checked with simulated sources and HA Core, not with every Cast device.
