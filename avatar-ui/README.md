# Edna Avatar UI — now part of the fitme repo

> **Merged topology (fitme §9):** this UI's source of truth is this
> repository (`avatar-ui/`). The backend it talks to is the fitme
> process itself (`FITME_AVATAR=1`): the avatar WebSocket server
> lives at `server/fitme/edna/avatar_server.py` (there is no
> `avatar-ui/server/` anymore — do not resurrect a second brain
> copy), the RAG/persona brain is `server/fitme/edna/`, and fitme
> serves the built dist at `/avatar/` on the app port. The
> Dockerfile/nginx.conf below remain as a legacy standalone
> alternative only. Dev loop: `npm run dev` proxies `/avatar-ws`
> to ws :8765 and `/audio` to :8766 — point those at a fitme
> backend with the avatar enabled (or at `python -m fitme.edna.avatar_server` standalone).

# Edna avatar UI

Animated 3D avatar front end for the Edna garment-knowledge agent — the
graphical alternative to the `rag/agent.py` CLI. Type a question (or speak
it in Chrome) and Edna answers from the local corpus (BGE-M3 retrieval over
Supabase pgvector + Ollama, doc-09 persona), with captions and avatar
gestures.

This UI is imported from the [`JINX`](https://github.com/geektechnophile/JINX/tree/main/jinx-avatar-ui-new-version)
project (`jinx-avatar-ui-new-version/`) and adapted to Edna: the backend is
`server/edna_avatar_server.py` (same folder level as this README's `server/`),
speaking the upstream v1 contract in [`docs/BACKEND_CONTRACT.md`](docs/BACKEND_CONTRACT.md).

## Run it with Docker (recommended)

UI build + nginx + Python server, containerised:

    cd avatar-ui
    cp .env.example .env      # edit SUPABASE_DB_URL / OLLAMA_* for your setup
    docker compose up --build

Open <http://localhost:8090> (or `AVATAR_UI_PORT` from `.env`). Two services:

- **ui** — node builds the app (`npm ci && npm run build`), nginx serves
  `dist/` and proxies `/avatar-ws` to the server with a 600s timeout
  (CPU RAG answers are slow).
- **server** — Python WebSocket backend (`avatar-ui/server/Dockerfile`,
  CPU-only torch). Published on `127.0.0.1:8765` for debugging; the UI
  itself only uses the nginx proxy.

Ollama (and optionally Supabase) stay on the host: run `ollama serve` with
a model pulled, and reach both via `host.docker.internal` as configured
in `.env.example` (the local Supabase CLI publishes port 54322 on the
host, so the example URL works as-is). After code changes,
`docker compose up --build` rebuilds — layer caching keeps rebuilds
fast unless dependencies changed. `docker compose down` stops everything.

No Docker? The two-terminal route below runs the same pieces directly.

## Run it (two terminals)

Prereqs: the RAG stack from the repo root README (chunks loaded into
Supabase, Ollama running with a model pulled), Node 20+.

```bash
# terminal 1 — Edna brain (WebSocket server, port 8765)
pip install -r avatar-ui/server/requirements.txt
SUPABASE_DB_URL='postgresql://postgres:postgres@127.0.0.1:54322/postgres' \
  python avatar-ui/server/edna_avatar_server.py

# terminal 2 — avatar UI
cd avatar-ui
npm install
npm run dev          # http://localhost:5173
```

Open the page, wait for the status to read **Ready**, and ask — e.g.
*"Which GSM should I use for a hoodie and what does it cost?"* (Telugu works
too; the agent mirrors your language.) Answers can take a while on CPU
(embedding + local LLM) — the UI allows up to 3 minutes of "thinking".

Production build instead of dev server: `npm run build` → serve `dist/`
with any static server, and point `dist/config.json`'s `url` at your
server (or keep the `/avatar-ws` path and proxy it the same way
`vite.config.ts` does in dev/preview). `npm run preview` serves the build
locally with the same proxy.

## How it fits together

| Piece | What |
|---|---|
| `src/` | React + Vite + Three.js UI (upstream JINX code, lightly patched — see below) |
| `public/models/`, `public/voice/` | 3D character models (full/medium/low) and the upstream demo voice clips |
| `server/edna_avatar_server.py` | Python WebSocket backend implementing the v1 contract; answers via `rag/agent.py` |
| `public/config.json` | Runtime config: `backend: websocket`, relative `url: /avatar-ws`, `assistantName: Edna`, optional `token` (set `EDNA_AVATAR_TOKEN` on the server to match) |

The browser never dials `127.0.0.1:8765` directly: it connects to the
relative `/avatar-ws` URL on the page's own origin, and the Vite
dev/preview proxy forwards it to the Python server. The same build
therefore works on `localhost` and behind any hosted preview domain.

Backend → UI messages: `session`, `conversation`, `transcript`, one
`speech` segment per sentence (estimated word timings, empty visemes),
`replyEnd`. UI → backend: `hello`, `userText`, `userSpeechStart/End`,
`cancel`, `playback`, `clearData`. Full details in
[`docs/BACKEND_CONTRACT.md`](docs/BACKEND_CONTRACT.md).

Edna-side patches to the imported UI (everything else is upstream):

- `public/config.json` — websocket backend, Edna name.
- `src/backend/WebSocketBackend.ts` — resolves site-relative URLs
  (`/avatar-ws`) against the page origin.
- `vite.config.ts` — `/avatar-ws` → `ws://127.0.0.1:8765/avatar` proxy
  for dev and preview servers.
- `src/core/controller.ts` — thinking timeout 20s → 180s (local RAG on
  CPU is slower than the upstream demo).
- `src/platform/WebSpeech.ts` + `session.ts` — browser speech
  recognition: what the microphone hears is transcribed in Chrome/Edge
  and sent as `userText` (see Voice below).
- `server/edna_avatar_server.py` — new: the Edna brain.

## Voice

- **In (you → Edna):** the microphone button measures volume and, in
  Chrome/Edge, transcribes via the browser `SpeechRecognition` API, then
  sends the text. The final transcript is awaited properly (Chrome
  delivers it around recognition end — a synchronous read loses fast
  push-to-talk utterances), and recognition errors (blocked mic, no
  network) surface as notices. Privacy: Chrome sends that audio to
  Google's speech service. Firefox has no such API — there the button
  still shows listening, but Edna answers that she heard nothing; type
  instead. Recognition needs a **secure context**: `https://` or
  `http://localhost` — opening the page via a LAN IP over plain
  `http://` disables both microphone and recognition. Recognition
  uses your browser language; the reply language is decided
  server-side from your text (EN/TE auto-detect).
- **Out (Edna → you):** the server synthesises each reply sentence
  with Edge neural TTS (en-IN-Neerja / te-IN-ShrutiPrabhu) and returns
  real word timings for captions; any TTS failure degrades that
  sentence to captions-only. Knobs (server env): `EDNA_TTS=off`
  disables voice, `EDNA_TTS_VOICE_EN` / `EDNA_TTS_VOICE_TE` pick other
  voices. Privacy: Edge TTS sends the reply text to Microsoft's speech
  service — set `EDNA_TTS=off` if answers must never leave the machine
  (a local Piper voice is the upgrade path;
  [`tools/voice/synthesize.py`](tools/voice/synthesize.py) shows the
  approach). The upstream pre-recorded clips in `public/voice/` are
  only used by the hardcoded demo backend.

## Image upload

Attach a photo (pattern piece, label, diagram, tech-pack page) with
the image button in the composer, optionally with a question ("What
seam allowance is shown?", "Which corpus doc covers this?"). The
browser downscales it to a 1280px JPEG and sends it over the same
WebSocket (`userImage`). The server then:

1. has a **vision model describe only what's visible** in the image
   (pieces, labels/numbers, construction lines, plus an explicit
   uncertainty note) — set `EDNA_VISION_MODEL` to an Ollama vision
   model you've pulled (`ollama pull llava`, or `qwen2.5-vl:7b` for
   stronger diagram reading); `off` disables this step,
2. OCRs the image (Tesseract, via the ingestion visual layer),
3. embeds it with CLIP and finds the most similar already-indexed
   corpus images (`garment_knowledge_visual_assets`, with scores),
4. retrieves ordinary text chunks for your question + description +
   OCR text,
5. answers with the same persona under a strict grounding rule: only
   claim measurements/features/verdicts present in that evidence,
   otherwise say what's not visible or verifiable and what's needed
   to check it (scale reference, flat-lay photo, or a DXF/SVG file —
   precise geometric validation of vector patterns happens in the
   ingestion pipeline's geometry layer, not from a photo).

Uploads are analysed ephemerally (not stored). The first image
analysis downloads the CLIP model (~600 MB; cached in the `hf-cache`
Docker volume, or `~/.cache/huggingface` for non-Docker runs). If the
vision model/visual tables are unavailable it falls back to OCR +
CLIP + text retrieval with the same grounding rule; if the corpus
itself is unreachable she says so.

## Development

    npm run dev        # development
    npm test           # upstream vitest suite (32 tests)
    npm run typecheck  # tsc, core + app
    npm run build      # production files in dist/

| Address | What it shows |
|---|---|
| `/` | desktop or phone layout, chosen by size |
| `/?view=watch` | watch layout |
| `/devices.html` | phone and watch side by side |
| `/?dev` | development rig panel (sliders, gestures, failure buttons) |
| `/?flat` | flat-faces version when 3D is unavailable |

Python-side helpers (sentence segmentation, timings, fallback text) are
unit-tested in the repo root: `python3 tests/test_avatar_server.py`.

The character rebuild assets (`tools/character/work`, `tools/motion/clips`,
reference sheets) were not imported — the finished models in
`public/models/` are all the app needs. The rebuild scripts remain in
`tools/`; upstream lives in the JINX repo if you ever need the assets.

## Troubleshooting

- **Docker: a different website answers on the UI port** — another
  container (or a Windows-side app forwarded into WSL) already owns
  that host port, so the browser never reaches our nginx (check the
  ui container actually started: `docker compose ps`). Find the
  squatter with `docker ps --filter publish=<port>` or
  `ss -ltnp | grep :<port>`, then either stop it or set
  `AVATAR_UI_PORT` in `.env` to a free port and
  `docker compose up -d --force-recreate ui`. Default is 8090.
- **Docker: `Bind for 0.0.0.0:8765 failed: port is already allocated`** — a
  host-side `edna_avatar_server.py` from a non-Docker run (or a leftover
  container) holds 8765. The server publishes **no** host port by
  default (the UI uses the in-network nginx proxy), so after pulling
  this state you can just `docker compose down && docker compose up`
  without killing anything. If you uncomment the debug port mapping,
  stop the host process first (`sudo fuser -k 8765/tcp`).
- **Docker: nginx `host not found in upstream "server"`** — fixed by
  resolving `server` per-request via Docker DNS in `nginx.conf`. If you
  see it on an older image: `docker compose down`, pull/rebuild
  (`docker compose up --build`), which also recreates any stale
  container network attachments from a failed first run.
- **New UI controls missing (e.g. no image-attach button)** — you're
  looking at a stale bundle: rebuild the ui image (`git pull` then
  `docker compose up --build`), then hard-refresh the page
  (Ctrl+Shift+R) so the service worker picks up the new app. Verify
  what the container actually serves with
  `docker compose exec ui sh -c "grep -rl userImage /usr/share/nginx/html/assets"`
  (no output = old image still running). Note the watch layout
  (`≤260px` / `?view=watch`) has no composer by design — use the phone
  or desktop layout for the microphone/attach controls.
- **Status stuck on Offline/Connecting** — the Python server isn't
  running, or the Vite proxy can't reach port 8765. Check terminal 1.
- **"SUPABASE_DB_URL is not set…" spoken by the avatar** — the server
  started but has no database URL in its environment; restart it with
  the variable set (see above).
- **Answers time out after ~3 min** — CPU embedding + Ollama generation
  exceeded the budget; pull a smaller Ollama model or raise
  `THINK_LIMIT` in `src/core/controller.ts`.
- **Microphone hears nothing / "I didn't catch any speech there"** —
  voice input needs Chrome/Edge on a secure context (`https://` or
  `http://localhost`; LAN-IP `http://` pages get no microphone at all),
  microphone permission, and (for Chrome's recogniser) internet.
  Firefox has no SpeechRecognition: type, or use Chrome.
- **Replies are captions-only (no sound)** — the TTS step failed or is
  disabled: check the server log for `tts failed` (Edge TTS needs
  outbound internet) and that `EDNA_TTS` isn't `off`. The browser also
  needs one user gesture (click/keypress) before audio may play.

## Upstream notes & rights

From the original JINX README (unchanged): the character is skinned, not
simulated; phone works in-browser/PWA, watch layout needs a native shell;
frame rate was measured without a GPU.

> The character looks very close to Jinx from Arcane and League of
> Legends. Generating it with an AI tool does not settle the rights. Get
> this cleared before any public or commercial release.
