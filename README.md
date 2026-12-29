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

## Monitoring limits

Keep the direct CradleLink connection and alerts active. This version requires a connected CradleLink receiver for monitoring. Home Assistant receives no audio or video and cannot control the sender. Events missed during a network outage are not delivered later.
