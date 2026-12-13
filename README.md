# Teltonika RUT SMS (Home Assistant)

Send SMS from Home Assistant through a Teltonika RutOS router (RUT240, RUT241,
RUT950, RUTX…) and trigger automations from **received** SMS. 100 % local, no
cloud, set up from the UI.

| What you get | |
|---|---|
| `notify.sms` (name configurable) | `target:` = one or more phone numbers |
| `notify.send_message` on entity *SMS* | sends to the default recipients |
| `rut240_sms.send_sms` action | same as notify, picks the router if you have several |
| event `rut240_sms_received` | `from`, `text`, `command` (lower-case, single spaces) |
| entity `event.…_sms_received` | same data, usable from the UI automation editor |
| **Router status** (optional, needs a RutOS API user) | see below |

### Router status (optional)

Enter a RutOS **API user** in the integration options to get:

* `sensor` **Active connection** (`wired` / `mobile` / `wifi` / `none`) and
  `binary_sensor` **Internet on backup (4G)** – know when the fibre is down
* `binary_sensor` Wired WAN / Mobile connection (connectivity)
* Mobile data today / this month, SIM state, mobile state & network type
* CPU load (same value as the WebUI), RAM & flash usage, last boot, WAN/mobile uptime & IP
* Digital input(s) as `binary_sensor`, digital output(s) as `switch` (disabled by default – enable them if something is wired to the I/O pins)
* `update` entity showing whether a newer firmware is available

Data is read every 30 s with a single `/api/bulk` request. If the API user is
wrong or the API is down, only these entities become unavailable – SMS keeps
working. The API user needs read access (default `user` group) and write
access to `services/io/general` if you want to switch the digital output.

## 1. Router setup (RutOS 7.x, WebUI in *Advanced* mode)

1. **Services → Mobile Utilities → SMS Gateway → Post/Get**
   Enable, *Access* = only `sms_send`, create a username/password.
2. **SMS Gateway → SMS Forwarding → SMS Forwarding To HTTP** (for incoming SMS)
   * Enable, Include sender's number **on**, Number value name `sender`
   * Method `Get`, Message value name `text`
   * URL = the webhook URL shown by the integration (step 2 of setup or
     *Configure*), e.g. `http://192.168.1.10:8123/api/webhook/…`
3. If Home Assistant reaches the router through its **WAN** port:
   **System → Administration → Access Control** → *Enable remote HTTPS access*,
   then restrict the `Enable_HTTPS_WAN` traffic rule to your LAN subnets
   (the WAN zone also contains the mobile interface).

## 2. Install

* HACS → ⋮ → *Custom repositories* → `https://github.com/simabogdan1519-sketch/ha-teltonika-sms` (type *Integration*), or
* copy `custom_components/rut240_sms` into `/config/custom_components/`.

Restart, then *Settings → Devices & services → Add integration →
Teltonika RUT SMS*. Credentials are checked without sending an SMS.

## 3. Use

```yaml
action: notify.sms
data:
  message: "Door opened at {{ now().strftime('%H:%M') }}"
  target:
    - "+40712345678"
    - "+40722345678"   # list, single number or "nr1, nr2"
```

Incoming SMS (only from *Allowed senders*):

```yaml
triggers:
  - trigger: event
    event_type: rut240_sms_received
    event_data:
      command: "lights on"
actions:
  - action: light.turn_on
    target: { entity_id: light.living }
  - action: notify.sms
    data:
      target: "{{ trigger.event.data.from }}"
      message: "OK"
```

## Troubleshooting

*Settings → Devices & services → Teltonika RUT SMS → ⋮ → Download diagnostics*
gives the parsed router status with passwords, numbers and IPs redacted.

Notes
* Numbers are normalised (`+40…`, `0040…`, `40…` → `+40…`; national `07…`
  is kept). Templates that turn `+40…` into an integer are handled.
* The webhook is LAN-only; senders not in the allow-list are ignored.
* Max 20 recipients per call.
