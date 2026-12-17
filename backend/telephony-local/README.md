# Local Asterisk / AudioSocket test

By default this is a local transport smoke test. It sends a beep, detects speech,
and echoes the caller's audio. It does not connect to ARS or Cisco Unified
Communications Manager (CUCM), and it does not exercise the ARS agent, STT, or
TTS.
The harness uses the community-published `andrius/asterisk:23.5.0_debian-forky-fc8d313`
image for local testing only.

The local RTP range is `10000-10199/UDP`; it is only a development choice, not
an ARS firewall requirement. SIP and RTP are published on loopback only. The
AudioSocket listener is reachable only from the private Compose network.

## Start

From `backend/telephony-local`:

```powershell
docker compose up --build
```

In a SIP softphone on the same computer, create a UDP account:

- User / extension: `arsdemo`
- Password: `only-for-local-testing`
- SIP server: `127.0.0.1`
- Port: `5060`
- Codec: G.711 A-law (PCMA)
- DTMF: RFC 4733 / RTP-NTE

Call extension `1001`. You should hear a short beep, speak after it, then hear
your audio echoed back. Hang up to end the test.

To confirm Asterisk loaded the application:

```powershell
docker compose exec asterisk asterisk -rx "core show application AudioSocket"
```

Stop with `docker compose down`.

The real agent handler is available when launching `python -m app.telephony.run`
with `TELEPHONY_MODE=agent` set in the process environment from a fully
configured backend runtime. That runtime needs the backend dependencies,
database, Redis, Whisper model, and provider configuration. The lightweight
Compose service deliberately stays in `echo` mode and does not receive those
credentials or services.

To route the local Asterisk container to a backend running on the host, enable
`TELEPHONY_ENABLED=true` in the backend environment, use
`TELEPHONY_HOST=0.0.0.0` only for this local Docker test, and keep
`TELEPHONY_MAX_CALLS=1` until capacity is measured. In a separate PowerShell
window, from `backend`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

In the `backend/telephony-local` window, start Compose with the backend `.env`
as an interpolation file:

```powershell
docker compose --env-file ..\.env up --build
$env:TELEPHONY_AUDIO_HOST = "host.docker.internal"
$env:TELEPHONY_META_ENABLED = "true"
docker compose --env-file ..\.env up -d asterisk
```

Compose passes only the telephony settings declared for Asterisk, not the full
backend `.env`. The same `TELEPHONY_META_KEY` must be configured on the backend
and in that local environment. Do not copy the key into tracked files.

## Limits

- The test credentials are disposable and must never be reused outside this
  loopback-only harness.
- The application binds the AudioSocket listener to loopback by default. Compose
  explicitly overrides that inside its local bridge network; do not publish
  port `9092` to the host or a public interface.
- For the host-backend test, binding the backend to `0.0.0.0` exposes ports
  `8000` and `9092` on host interfaces. Restrict both with the host firewall to
  the local Docker test, and restore loopback binding when the test ends.
- AudioSocket itself has no authentication. Restrict its listener and firewall
  so only Asterisk can reach it. Restrict `/api/telephony/call-meta` at the
  reverse proxy to the Asterisk host as well as validating its shared key.
- AudioSocket is an Asterisk interface, not a CUCM integration method. The CUCM
  media-streaming/API contract and ARS network rules still need written
  confirmation from DSI / OneTech before any real-call setup.
- Caller-ID metadata is submitted to the backend's authenticated
  `/api/telephony/call-meta` endpoint and handed to the AudioSocket process via
  Redis when `TELEPHONY_META_ENABLED=true`.
