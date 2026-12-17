# ARS deployment bundle

This is a deployment draft for the dedicated host. ARS confirmed CUCM signaling
addresses `22.34.60.1` and `22.34.60.2`, and CUBE media source `22.34.60.253`.
Confirm called-number formats and the authorized test slot before live calls.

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
- Do not copy the development `backend/.env` unchanged to production. Create a
  server-specific `deploy/.env`, rotate credentials as needed, and keep only
  approved production provider keys there.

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
3. Validate Docker/Asterisk startup on the target Ubuntu host, then verify
   `/ready`, SIP endpoint matching, call-meta storage, RTP routing, and an
   authorized end-to-end call.
4. Apply inbound firewall rules for the confirmed CUCM/CUBE addresses and the
   approved administrator network. Never open SIP/RTP broadly for the pilot.

The current host does not have a running Docker engine, so a PostgreSQL dump,
container build, Asterisk runtime validation, and server transfer have not been
performed here.
