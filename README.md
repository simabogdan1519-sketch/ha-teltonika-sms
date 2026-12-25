# Teltonika RUT SMS for Home Assistant

[![Validate](https://github.com/simabogdan1519-sketch/ha-teltonika-sms/actions/workflows/validate.yml/badge.svg)](https://github.com/simabogdan1519-sketch/ha-teltonika-sms/actions/workflows/validate.yml)
[![Tests](https://github.com/simabogdan1519-sketch/ha-teltonika-sms/actions/workflows/tests.yml/badge.svg)](https://github.com/simabogdan1519-sketch/ha-teltonika-sms/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/simabogdan1519-sketch/ha-teltonika-sms)](https://github.com/simabogdan1519-sketch/ha-teltonika-sms/releases)

Send SMS from Home Assistant through a Teltonika RutOS router, trigger
automations from **received** SMS, and (optionally) monitor the router:
active connection (fibre vs 4G backup), mobile data, CPU/RAM, firmware.
100 % local, no cloud, configured from the UI.

**Requirements:** Home Assistant 2025.2 or newer, a Teltonika router with
RutOS 7.x and a SIM card. Developed and tested on a RUT240 (RUT2_R_00.07.06);
other RutOS 7 routers with SMS (RUT241, RUT950, RUT955, RUTX…) use the same
API and should work – feedback welcome.

### How is this different from the built-in Teltonika integration?

Home Assistant's core [Teltonika integration](https://www.home-assistant.io/integrations/teltonika/)
monitors the router (signal, modem temperature, connectivity) but does **not**
send or receive SMS. This integration turns the router into an **SMS gateway**
for Home Assistant – SMS notifications, SMS commands that trigger automations,
and 4G-backup / failover detection. Both can be installed side by side.

Keywords: Teltonika SMS Home Assistant, RUT240 SMS notify, RutOS SMS gateway,
send SMS from Home Assistant without cloud, GSM SMS alarm notification.

## Features

| | |
|---|---|
| `rut240_sms.send_sms` action | send to one or more numbers with `target:` (or to the default recipients); choose the router with `config_entry_id` if you have several |
| `rut240_sms.call` action | ring one or more numbers and speak a message when answered (needs the API user from 1.3) |
| `notify.send_message` on the *SMS* entity | send to the default recipients |
| event `rut240_sms_received` | fired for every allowed incoming SMS |
| *SMS received* event entity | the same, usable in the UI automation editor |
| Router status sensors | optional, see [Router status](#router-status-optional) |

## 1. Router setup

RutOS WebUI, switch to **Advanced** mode (top right).

### 1.1 Sending – SMS Gateway Post/Get (required)

*Services → Mobile Utilities → SMS Gateway → Post/Get*

* Enable, create a username and password
* *Access*: allow only **sms_send** (least privilege)

### 1.2 Receiving – SMS Forwarding To HTTP (optional)

*Services → Mobile Utilities → SMS Gateway → SMS Forwarding → SMS Forwarding To HTTP*

| Field | Value |
|---|---|
| Enable | on |
| Method | `Get` |
| URL | the webhook URL shown by the integration (setup step 2 or *Configure*), e.g. `http://192.168.1.10:8123/api/webhook/…` |
| Message value name | `text` |
| Include sender's number | on |
| Number value name | `sender` |

The router must reach Home Assistant on the local network (the webhook is
LAN-only). Use Home Assistant's IP address, not a cloud/Nabu Casa URL.

### 1.3 Router status – API user (optional)

*System → Administration → User Settings → System Users → Add*

* Username without underscores (RutOS rejects them), e.g. `ha-api`
* Group: **user** (read-only by default is enough)
* Only if you want to switch the digital output: edit the group and add
  **write** access to `services/io/general`

* Only for `rut240_sms.call`: add **write** access to `status/network/mobile`.
  This lets the API user run any AT command on the modem.

### 1.4 Router reachable only through its WAN port?

If Home Assistant is on the network *in front of* the router (router WAN
plugged into your LAN): *System → Administration → Access Control* →
enable **remote HTTPS access**, then in *Network → Firewall → Traffic rules*
restrict `Enable_HTTPS_WAN` to your LAN subnet(s) – the WAN zone also
contains the mobile interface, so don't leave it open to everyone.

## 2. Install

*Settings → Marketplace* → search for **Teltonika RUT SMS** → *Install*, or use
the button:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=simabogdan1519-sketch&repository=ha-teltonika-sms&category=integration)

If the search finds nothing yet: *Marketplace → Add from link* →
`https://github.com/simabogdan1519-sketch/ha-teltonika-sms`.

Without the Marketplace (Home Assistant before 2026.11): copy
`custom_components/rut240_sms` to `/config/custom_components/`.

Restart Home Assistant, then *Settings → Devices & services → Add integration →
Teltonika RUT SMS*.

## 3. Configuration

**Step 1 – router**

| Option | |
|---|---|
| Router address | IP or URL, e.g. `192.168.1.1`; HTTPS is used when no scheme is given |
| Post/Get username / password | from 1.1 – checked **without** sending an SMS |
| Verify SSL | leave off for the router's self-signed certificate |

**Step 2 – options** (can be changed later with *Configure*)

| Option | |
|---|---|
| Default recipients | one per field, with an optional name: `Mama: +40712345678`. Used when no `target` is given and by the notify entity |
| Allowed senders | one per field, optional name; incoming SMS from other numbers are ignored; empty = accept all (not recommended) |

Names make automations readable: `target: [Mama, Bogdan]` sends to the
numbers behind those names, and incoming SMS carry the sender's name in
`from_name`.
| RutOS API username / password | from 1.3; empty = SMS only. Leave the password empty to keep the stored one |

Host and credentials can be changed with *Reconfigure*; a wrong Post/Get
password triggers a re-authentication prompt.

## 4. Usage

### Send

```yaml
action: rut240_sms.send_sms
data:
  title: "Alarm"            # optional, becomes the first line
  message: "Door opened at {{ now().strftime('%H:%M') }}"
  target:                   # numbers or contact names; omit = default recipients
    - Mama
    - "+40722345678"
```

Only with more than one router: add `config_entry_id: <id of the router entry>`.
To send to the default recipients you can also use `notify.send_message` with
the *SMS* notify entity.

### Call

Rings the numbers one after the other and, once answered, speaks the message.
Leave `message` out to only ring. An SMS is still the most reliable alert, so
send it first and call afterwards.

```yaml
action: rut240_sms.call
data:
  target: Mama               # omit = default recipients
  message: "Alarm. Boiler temperature is {{ states('sensor.boiler') }} degrees."
  repeat: 2                  # optional, default 2
  ring_seconds: 35           # optional, includes ~10 s before the phone rings
response_variable: result    # optional: result.calls[0].result
```

`result` is `answered`, `no_answer` or `ended` (busy, rejected, unreachable).
If a call cannot be made at all, the action fails with an error.

### Receive

Event data: `from` (normalised number), `from_name` (contact name or empty), `text` (as received),
`command` (lower-case, single spaces – easy to match), `entry_id`.

```yaml
triggers:
  - trigger: event
    event_type: rut240_sms_received
    event_data:
      command: "lights on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room
  - action: rut240_sms.send_sms
    data:
      target: "{{ trigger.event.data.from }}"
      message: "Lights are on"
```

## Router status (optional)

Needs the API user from 1.3. One `/api/bulk` request every 30 s. If the API is
unreachable or the password is wrong, only these entities become
unavailable – SMS keeps working.

| Entity | |
|---|---|
| Active connection | `wired` / `mobile` / `wifi` / `other` / `none` (lowest-metric default route) |
| Internet on backup (4G) | on when traffic goes over the mobile connection |
| Wired WAN, Mobile connection | connectivity |
| CPU load, RAM usage | % (CPU = the value shown in the WebUI) |
| Signal bars | 0–4 like on a phone (from RSRP on 4G, RSSI otherwise) |
| Signal RSSI / RSRP (RSRQ / SINR disabled by default) | dBm / dB, diagnostic |
| Mobile data today / this month | from the router's data-usage counters |
| Mobile state, Mobile network type, SIM state | diagnostic |
| Last boot, Flash usage | diagnostic |
| WAN IP, Mobile IP, WAN/Mobile uptime, Load (1 min) | diagnostic, disabled by default |
| Digital input / output | disabled by default; enable if something is wired to the I/O pins |
| Firmware | update entity, shows when a newer firmware exists (install it from the router) |

Example – notify when the router falls back to 4G:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.teltonika_sms_192_168_1_1_internet_on_backup_4g
    to: "on"
    for: "00:01:00"
actions:
  - action: rut240_sms.send_sms
    data:
      message: "Fibre is down, running on 4G"
```

## Upgrading from 1.1 to 1.2

1.2 removed the legacy `notify.sms` action (keeping it clean required
private Home Assistant internals). Replace `notify.sms` with
`rut240_sms.send_sms` in your automations and scripts – `message`, `target` and
`title` stay the same. A repair in *Settings → Repairs* reminds you after the
update.

## Notes and limitations

* Phone numbers are normalised: `+40…`, `0040…` and `40…` become `+40…`,
  national numbers (`07…`) are kept. Templates that turn `+40…` into an
  integer are handled.
* Max 20 recipients per call; each recipient is a separate SMS.
* The text is passed to the router as-is (diacritics included); how long
  messages are split is up to RutOS.
* Calls use AT commands of the Quectel modem (tested on a RUT240 with EC25-EC).
  Other modems may ring but not speak. The voice is English only; diacritics
  are removed. Voicemail counts as answered. Without VoLTE the modem drops to
  2G during a call, so mobile data slows down or pauses.
* The Post/Get credentials travel in the URL query over HTTPS to the router –
  give that user access to `sms_send` only.

## Troubleshooting

* *Cannot reach the router* – check the address, that Post/Get is enabled, and
  (WAN access) the remote HTTPS rule from 1.4.
* *No event on incoming SMS* – check the forwarding URL/field names from 1.2
  and that the sender is in *Allowed senders*. Enable debug logging:
  ```yaml
  logger:
    logs:
      custom_components.rut240_sms: debug
  ```
* *Status entities unavailable* – wrong API user/password, or the user's group
  denies read access.
* *Settings → Devices & services → Teltonika RUT SMS → ⋮ → Download diagnostics*
  gives the parsed router status with passwords, numbers and IPs redacted –
  attach it to issues.

## Removal

Delete the integration in *Settings → Devices & services*, then remove it from
the Marketplace (or delete `custom_components/rut240_sms`) and restart. On
the router, disable Post/Get and SMS Forwarding To HTTP and delete the API user.

## License

MIT
