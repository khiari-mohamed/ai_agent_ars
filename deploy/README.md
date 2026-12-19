# ARS deployment bundle

This is a deployment package for the dedicated host. ARS confirmed CUCM signaling
addresses `22.34.60.1` and `22.34.60.2`, and CUBE media source `22.34.60.253`.
Confirm called-number formats and the authorized test slot before live calls.

The confirmed target host is Ubuntu 24.04 LTS at `10.34.60.200/24`, with
8 vCPU, 24 GB RAM and no GPU. Production Compose therefore uses CPU Whisper
and CPU BGE-M3. The SIP trunk is TCP 5060 with G.711 A-law, DTMF RFC 4733,
Delayed Offer and MTP off. The dialed number to configure is `36200201`.
Internet access is limited to HTTPS 443 for package installation and
`api.elevenlabs.io` and `api.anthropic.com` at runtime.

## Important configuration decisions

- The backend and Asterisk use host networking so Asterisk reaches the backend
  through loopback: HTTP `127.0.0.1:8000` and AudioSocket `127.0.0.1:9092`.
- PostgreSQL and Redis publish only on host loopback, at ports 5433 and 6379.
- LLM fallback is explicitly disabled in Compose. The current local
  `LLM_FALLBACK=openai` setting would otherwise permit conversation text to be
  sent to OpenAI. Enable it only after ARS authorization and an egress rule for
  `api.openai.com`.
- `pjsip.conf` matches inbound CUCM signaling from the ARS-confirmed
  `22.34.60.1` and `22.34.60.2` addresses.
- The ARS-confirmed CUBE media source is `22.34.60.253`. Restrict the proposed
  `10000-10199/UDP` RTP range to that source, subject to the final DSI firewall
  rule and test authorization.
- The Asterisk dialplan posts URL-encoded form data to `/call-meta`; the API
  accepts POST form fields. Sending those values as query parameters would not
  satisfy the API contract.
- BGE-M3 is loaded from the local model directory `/opt/ars/hf/bge-m3`, with
  `HF_HUB_OFFLINE=1`. Model loading plus 1024-dimensional inference passed
  offline on the development PC. The deployment archive must materialize the
  model files rather than preserve Hugging Face's Windows cache links.
- Production settings require non-example `APP_SECRET_KEY` and `JWT_SECRET_KEY`
  values of at least 32 characters. Keep deploy/.env out of archives and Git.
- Staging and production reject debug mode, wildcard origins and placeholder
  secrets. Production requires an LLM key for the primary provider, a strong
  Redis password, and ElevenLabs/telephony credentials when telephony is enabled.
  DigiHealth is out of scope. Keep `LLM_FALLBACK=none` unless ARS authorizes
  the secondary provider.
- Do not copy the development `backend/.env` unchanged to production. Create a
  server-specific `deploy/.env`, rotate credentials as needed, and keep only
  approved production provider keys there.
- Generated email drafts require explicit approval in the admin console before
  sending. Configure `SMTP_ALLOWED_RECIPIENTS` as a comma-separated allowlist;
  leaving it empty disables email approval and delivery.
- Browser WebSocket requests must use an origin listed in `ALLOWED_ORIGINS`.
  New chat/voice connections are limited by `WS_MAX_CONNECTIONS_PER_MINUTE`
  per source IP; configure trusted proxy handling so the backend sees the real
  client address without trusting arbitrary forwarded headers.
- Customer satisfaction is collected as an explicit 1–5 rating after a browser
  conversation closes. Dashboard averages use submitted ratings only; no rating
  is shown as unavailable rather than inferred from sentiment.

## Build-time outbound hosts

The backend image uses Debian apt repositories and downloads the CPU PyTorch
wheel. The temporary build allowlist must include:

- `deb.debian.org`
- `security.debian.org`
- `download.pytorch.org`
- `registry-1.docker.io`
- `auth.docker.io`
- `production.cloudflare.docker.com`
- `pypi.org`
- `files.pythonhosted.org`

The host's Docker installation instructions additionally require
`archive.ubuntu.com` and `security.ubuntu.com`.

The deployed model cache is intended to avoid Hugging Face access at runtime.
The deployment uses Anthropic (`api.anthropic.com`) and ElevenLabs
(`api.elevenlabs.io`) according to the approved service list; OpenAI fallback
remains disabled unless separately authorized.

## Deployment validation still required

1. Prepare deploy/.env with backend configuration and strong production secrets;
   verify DB/Redis URLs target localhost on ports 5433/6379.
2. Verify the Whisper mount and `/opt/ars/hf/bge-m3` are complete and readable
   by the container user. On the PC, make the BGE archive by dereferencing the
   current main snapshot links:

   ```powershell
   $snapshot = "$env:USERPROFILE\.cache\huggingface\hub\models--BAAI--bge-m3\snapshots\5617a9f61b028005a4858fdac845db406aefb181"
   tar.exe -czhf "$env:TEMP\bge-m3.tgz" -C $snapshot modules.json config.json config_sentence_transformers.json sentence_bert_config.json tokenizer.json tokenizer_config.json special_tokens_map.json sentencepiece.bpe.model pytorch_model.bin 1_Pooling
   ```

   On the server, extract the archive to `/opt/ars/hf/bge-m3` (create the
   directory first). This keeps the Python model load independent of Hugging
   Face cache symlinks and network access.
3. Before migration, inspect the database revision and knowledge-base counts.
   The modified migration 003 will not run again on a database that already
   records that revision. If it has not been applied, start PostgreSQL and run:

   ```sh
   docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head
   docker compose -f docker-compose.prod.yml run --rm backend python -m scripts.reindex_knowledge_docs
   docker compose -f docker-compose.prod.yml run --rm backend python -m app.cli create-admin --email admin@ars.tn
   ```

   Migration 003 preserves document rows and copies original chunk text/vectors
   to `knowledge_chunks_legacy`; the reindex command rebuilds the active BGE-M3
   chunks. Keep that rollback copy until the new index is verified and the
   database backup-retention period has passed. Do not start the backend if
   reindexing fails. The admin command prompts for the password and prints the
   TOTP provisioning URI once; store it in an authenticator before closing the
   terminal.

   If migration 003 is already recorded and `knowledge_chunks_legacy` is absent,
   the earlier destructive migration may have deleted the documents. Restore a
   pre-migration database dump or ingest the original ARS JSONL source before
   going live. Reindexing cannot reconstruct source text no longer in the DB.
4. Validate Docker/Asterisk startup on the target Ubuntu host, then verify
   `/ready`, SIP endpoint matching, call-meta storage, RTP routing, and an
   authorized end-to-end call.
5. Apply inbound firewall rules for the confirmed CUCM/CUBE addresses and the
   approved administrator network. Never open SIP/RTP broadly for the pilot.

The deployment image build, target-host startup, Asterisk runtime validation,
and server transfer must still be completed on the authorized deployment host.

## Server-specific secret and network checks

When installing on `10.34.60.200`, generate and set `REDIS_PASSWORD` separately,
then set `REDIS_URL` with the same password. Do not reuse the development Redis
URL. A secret-only rotation example:

```sh
redis_password="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 - "$redis_password" <<'PY'
import pathlib
import sys

password = sys.argv[1]
path = pathlib.Path(".env")
lines = path.read_text().splitlines()
new = {
    "REDIS_PASSWORD": password,
    "REDIS_URL": f"redis://:{password}@127.0.0.1:6379/0",
}
seen = set()
out = []
for line in lines:
    key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
    if key in new:
        out.append(f"{key}={new[key]}")
        seen.add(key)
    else:
        out.append(line)
out += [f"{k}={v}" for k, v in new.items() if k not in seen]
path.write_text("\n".join(out) + "\n")
PY
chmod 600 .env
unset redis_password
```

The Asterisk package is configured for:

- TCP 5060 for inbound CUCM signaling
- CUCM sources `22.34.60.1` and `22.34.60.2`
- G.711 A-law, RFC 4733 DTMF and no DTMF reinvite
- CUBE RTP source `22.34.60.253`
- RTP range `10000-10199/UDP`
- Dialed number `36200201`

Before nginx starts, verify both certificate files exist and readable:

```sh
test -s /opt/ars/certs/server.crt
test -s /opt/ars/certs/server.key
openssl x509 -in /opt/ars/certs/server.crt -noout -subject -dates
```

## Scheduled local operations

Configure these on the host after deployment (server operations remain manual):

```sh
docker compose -f docker-compose.prod.yml run --rm backend \
  python -m scripts.verify_audit_chain

docker compose -f docker-compose.prod.yml run --rm backend \
  python -m scripts.purge_retention --dry-run
```

Do not enable destructive purge until an ARS retention period is approved.
The purge command anonymises expired conversation/ticket PII and removes
attachments belonging only to those expired conversations. Migration and
database backups must remain under the DSI backup policy.
