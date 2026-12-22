# Rideet for Home Assistant 0.3.0b5

This beta accepts both vehicle ID formats for trips and performance records.
If rides still appear only in the Rideet app, compare the received and matched
counts in Rideet's Home Assistant diagnostics. The panel shows which summary
data is available. The integration respects account restrictions.

- Configure your Rideet account in Home Assistant, including email verification
  when required. Renewable sessions avoid saving the account password.
- View each vehicle's last reported location, GPS history and timeline in the
  Rideet sidebar, with Home Assistant trackers and timestamp sensors.
- See battery voltage beside the location, with configurable red, yellow and
  green thresholds. Missing or stale readings use a neutral display.
- Read available cloud trip summaries and performance maxima. These depend on
  the device, account features and synced data; live validation remains
  outstanding for trips and performance.

Requires Home Assistant Core 2026.10.0 or newer. Install
`https://github.com/Mavrepis/rideet-home-assistant` as an **Integration** under
HACS **Custom repositories**, select **main** or **0.3.0b5**, and restart Home Assistant.
Then add **Rideet** under **Settings → Devices & services**.

Upgrading from a manual beta: HACS manages the same `custom_components/rideet`
folder. Keep the existing integration entry to preserve its saved login and
entity IDs. Restart Home Assistant and refresh its frontend after upgrading.

Login, location, map/history, friendly names and the battery display have been
confirmed on one live installation. Automated tests use simulated cloud
responses. The integration reads existing cloud records without waking the
tracker or requesting a new GPS fix. It uses an undocumented API that may change.

See `CHANGELOG.md` for the changes in each preceding beta.
