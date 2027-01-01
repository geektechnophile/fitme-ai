# FitMe AI — installation, build and run (browser + Android APK)

Everything runs on **one Ubuntu PC**. The phone is a thin client: it uploads photos/videos
and shows results — **zero ML/3D compute happens on the phone**. Two front doors:

1. **Browser** — any desktop or phone browser at `http://<pc>:8080/app`
2. **Android APK** — a one-activity WebView shell in `android/` that wraps the same
   page and installs as a normal app

```
 phone (browser or APK)  ──Wi-Fi──►  Ubuntu PC: fitme server :8080
                                       ├── /app        the thin client
                                       ├── /api        REST + SSE job progress
                                       └── workers     Blender (bpy), video, photo, agent
```

---

**No Blender installation needed.** The `bpy==4.5.18` pip package *is* Blender 4.5 LTS as a
Python library — every 3D stage runs `import bpy` inside the venv, never a `blender`
executable. (This is why Python 3.11 is mandatory.) A Blender app installed from before is
simply unused.

## 0. What you need

| Where | What |
|---|---|
| Ubuntu PC | 4+ CPU cores, 8 GB RAM, **Python 3.11** (Ubuntu 24.04/WSL ships 3.12 only — install 3.11 from deadsnakes, see §2), `git`. GPU optional (Cycles renders on CPU too; a CUDA card makes Outputs 3/4 much faster) |
| Network | PC and phone on the **same Wi-Fi** |
| Android (APK path only) | JDK 17 + Android Studio (or the command-line Android SDK), an Android 7.0+ phone, a USB cable (or just a file manager) |
| Nice to have | Internet on first loads (the 3D viewer script comes from a CDN; see §6) |

---

## 1. Get the code

```bash
git clone https://github.com/geektechnophile/fitme-ai.git
cd fitme-ai
```

---

## 2. Server setup (do this once)

```bash
cd server
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[test,video]"
```

> **If `mediapipe` fights the resolver** (a known clash over `opencv-contrib`):
> ```bash
> pip install --no-deps mediapipe==0.10.21
> pip install -e ".[test,video]"
> ```
> The pins in `pyproject.toml` are deliberate — do not upgrade `numpy` (bpy breaks) or
> `mediapipe` past 0.10.21 (later wheels lose the bundled pose models).

### Headless PC (no monitor / no X11)

The `bpy` wheel is linked against X11/GL. On a headless box, build the one-time stand-ins
and use them:

```bash
python tools/make_stubs.py            # writes ~/stubs
export LD_LIBRARY_PATH=~/stubs        # add to ~/.bashrc to keep it
```

A desktop PC with a display does not need this.

---

## 3. Optional extras

**Model weights** (only improve video pose QC; the classical fallback works without them):

```bash
# place yolo11n-pose.pt in server/  (Ultralytics' CDN, or any trusted mirror)
```

**Local LLM advisor** (Slot 0; the agent runs fine on deterministic rules
without it):

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b-instruct-q4-k_m
```

---

## 4. Probe, seed, run

```bash
cd server && source .venv/bin/activate

python -m fitme.server --probe          # bpy / eevee / ffmpeg / cuda / GPU memory
python -m fitme.worker --probe          # which render engine this machine can use

python -m fitme.server --root . --seed-gallery     # fill the gallery catalogue once

python -m fitme.server --root . --port 8080        # ← leave this running
```

> **The data folder is everything.** `--root .` means "keep the database, avatars and
> outputs in the current directory". Always start the server from the same folder
> (`server/`) with the same `--root`, or it will create a **fresh empty database**
> (no outfits, no avatars, no jobs) somewhere else. The server prints
> `data in <absolute path>` on startup — that line is where your work lives. If the
> gallery is ever empty on a fresh folder, the server seeds the 242-row catalogue by
> itself at startup.

**Find the PC's phone-facing address** (needed by the phone and the APK):

```bash
hostname -I                             # e.g. 192.168.1.42 → http://192.168.1.42:8080/app
```

**Firewall** (if `ufw` is on):

```bash
sudo ufw allow 8080/tcp
```

Smoke-test from the PC itself: open `http://localhost:8080/` — it redirects to the
unified SPA at `/avatar/` (FitMe Core/Studio + Edna Dock; legacy `/app` deep links
redirect into the shell as well).

**Avatar UI + unified gateway (optional).** The Edna avatar UI lives in
`avatar-ui/` (React/Vite); build it once and serve it from the same backend:

```bash
# (Docker builds the SPA in-image via the ui-builder stage; a manual
#  `cd avatar-ui && npm ci && npm run build` is only needed for host runs)
FITME_AVATAR=1 FITME_V1_AGENT=1 FITME_AVATAR_UI="$(pwd)/avatar-ui/dist" python -m fitme.server --root server --port 8080
# avatar stage:  http://<host>:8080/avatar/          (3D Dock / Watch)
# FitMe Core/Studio: http://<host>:8080/avatar/?view=core&tab=library (legacy ?view= links still resolve)
# canonical SSE: http://<host>:8080/v1/events        (always on)
```

`FITME_V1_AGENT=1` enables the graph runs API (`/v1/agent/runs` + HITL
`/decision`); without it those routes answer 503 and `/api/agent/run` remains
the entry point. The graph orchestrator is the default agent engine —
`FITME_AGENT_ENGINE=machine` restores the legacy engine verbatim. When
`FITME_GATEWAY_TOKEN` is set, every `/v1/*` call needs that token
(`Authorization: Bearer`, `X-FitMe-Token`, or `?token=` for SSE); unset keeps
the trusted-network posture. See `docs/architecture/unified-architecture.md`.

### Docker: fast builds and the dev loop

Images install **CPU-only torch** (PyPI's wheel pulls ~5 GB of CUDA packages
this CPU stack never loads) and layer dependencies before source behind
BuildKit cache mounts — a cold `docker compose up -d --build` takes ~2 min
and produces a ~4 GB monolith; code-only rebuilds take seconds. **Never add
`--no-cache`** except after changing pinned dependencies: it throws away the
pip/npm/apt download caches and costs ~10 min. Reclaim disk occasionally
with `docker buildx du` / `docker builder prune`.

For day-to-day development, skip rebuilds entirely with the dev override
(bind-mounted source; Python edits = container restart, tests run
in-container against the same mount):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.dev.yml restart fitme   # after editing server/fitme
docker compose -f docker-compose.yml -f docker-compose.dev.yml exec fitme python -m pytest tests -q
```

---

## 5. Browser end-to-end (the four journeys)

Open `http://<pc>:8080/app` (desktop) or `http://<pc-ip>:8080/app` (phone browser).
The bottom tabs walk the flow: **Base · Video · Outfit · Fit · Jobs · Outputs · Assets**.

1. **Base → Output 1 (avatar).** Set height, unit, body base, age → *Build my avatar*.
   The result panel shows the avatar id and its artifacts (`avatar.glb`, `measurements.json`).
2. **Video → Output 1 from a 360° capture (Workflow A).** Film per the on-screen hint
   (front-facing, arms slightly away, head to toe, one slow turn against a plain wall),
   pick the file → *Upload & measure*. Watch live status on the **Jobs** tab. A blurry or
   dark clip is rejected with recapture guidance — that is the system working.
3. **Outfit → Output 4 (Workflow B).** Lay the garment flat on a contrasting background,
   photograph the front (plus an optional back) → *Upload & build 3D asset*. ~40 s later
   the outfit appears under **Outputs → Gallery assets** as a rotatable 3D asset.
4. **Fit → Outputs 2 and 3 (Workflow C).** Pick the avatar + an outfit, choose
   **Auto Size-Tier** or **Custom-Tailored** (with ease), tick *Also make the 60s
   ramp-walk video* if you want Output 3 → *Fit it*. Output 2 (`.glb`) appears in
   **Outputs**; with the walk ticked, Output 3 (`.mp4`) follows (minutes on CPU).
5. **Jobs.** Every run is a job: tap it for the event log and its artifact links.
6. **Outputs.** Tap any `.glb` for the pan/zoom 3D viewer, any `.mp4` for the player,
   `measurements.json` for the numbers.

The same journeys work from curl/CI; `server/tests/test_client.py` drives exactly these
calls end to end.

---

## 6. Android APK

The shell is `android/` — **one Activity, one system WebView, no third-party
libraries**. It loads the server's `/app`, so the app and the website can never drift.

### 6.1 Install the toolchain (once)

* **Android Studio** (easiest): install from https://developer.android.com/studio,
  open once, let it install the Android SDK (API 34). Studio provides Gradle and JDK too.
* **Command line only:**

  ```bash
  sudo apt install openjdk-17-jdk unzip
  # Android command-line tools:
  wget https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
  sudo mkdir -p /opt/android-sdk/cmdline-tools && sudo unzip -q commandlinetools-linux-*.zip \
      -d /opt/android-sdk/cmdline-tools && sudo mv /opt/android-sdk/cmdline-tools/cmdline-tools \
      /opt/android-sdk/cmdline-tools/latest
  export ANDROID_HOME=/opt/android-sdk
  export PATH=$PATH:$ANDROID_HOME/cmdline-tools/latest/platform-tools
  yes | sdkmanager --licenses
  sdkmanager "platforms;android-34" "build-tools;34.0.0"
  echo "sdk.dir=/opt/android-sdk" > android/local.properties
  # Gradle 8.7+ (the apt one is too old):  https://gradle.org/releases/  or `sdk install gradle 8.7`
  ```

### 6.2 Point the app at your PC

Edit `android/gradle.properties`:

```properties
fitme.server=http://192.168.1.42:8080/app     # your hostname -I address
```

### 6.3 Build the APK

* **Android Studio:** *File → Open* → select `android/` → let it sync →
  *Build → Build App Bundle(s) / APK(s) → Build APK(s)*.
* **Command line:**

  ```bash
  cd android
  gradle assembleDebug          # or ./gradlew if you ran `gradle wrapper` once
  ```

Either way the APK lands at:

```
android/app/build/outputs/apk/debug/app-debug.apk
```

### 6.4 Install it on the phone

* **USB:** enable *Developer options → USB debugging* on the phone, plug in, then

  ```bash
  adb install -r app/build/outputs/apk/debug/app-debug.apk
  ```

* **No USB:** copy `app-debug.apk` to the phone (cloud drive, `python3 -m http.server`
  on the PC, whatever), tap it, allow *Install unknown apps* for your file manager.

### 6.5 Run it

1. Phone and PC on the **same Wi-Fi** (or a hotspot from the PC).
2. Server running on the PC (§4, `--port 8080`).
3. Open **FitMe AI** — the status dot turns green and the same six tabs appear.
4. Run the journeys of §5 exactly as in the browser. Videos and photos upload from the
   phone's own camera; everything heavy happens on the PC.

> Changing the PC's IP? Edit `fitme.server` in `gradle.properties` and rebuild (the URL is
> baked in at build time). The browser version has no such step — it is just a URL.

---

## 7. End-to-end smoke checklist

On first setup, tick these in order — each one exercises a whole pipeline:

- [ ] `python -m fitme.server --probe` — `bpy` and `ffmpeg` ok (eevee/cuda on GPU machines)
- [ ] `http://localhost:8080/app` loads, status dot green
- [ ] **Base** builds an avatar (Output 1) in ~5 s
- [ ] **Outfit** turns a flat-lay photo into a 3D asset (Output 4) in ~40 s
- [ ] **Fit** with Auto Size-Tier produces Output 2 in ~50 s
- [ ] **Fit** with the walk ticked produces Output 3 (CPU: allow minutes; GPU: much faster)
- [ ] Phone browser reaches `http://<pc-ip>:8080/app` on the LAN
- [ ] APK installs, launches green, and completes at least Base + Outfit + Fit
- [ ] (Optional) `python -m fitme.agent profile --root . --slots 3,4` — `within_budget: true`

---

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `pip` fails on `mediapipe` | `pip install --no-deps mediapipe==0.10.21`, then re-run the install |
| `ImportError: libSM.so.6: cannot open shared object file` (or `libXext`/`libGL`/`libXi`) | the bpy wheel needs the X11/GL runtime: `sudo apt install libsm6 libice6 libxext6 libxrender1 libxi6 libgl1 libegl1 libxkbcommon0 libxxf86vm1 libglu1-mesa` (§2); true headless: §2 stubs + `LD_LIBRARY_PATH` |
| `ERROR: Package 'fitme' requires a different Python: 3.12.x not in '==3.11.*'` | the venv was created on the wrong interpreter. Recreate it with `python3.11 -m venv` (install 3.11 per §2 — deadsnakes on 24.04/WSL) and confirm `python --version` says 3.11.x before `pip install` |
| Status dot red on the phone | PC firewall (§4), wrong IP in the URL, or the server is not running; try `curl http://<pc-ip>:8080/api/health` from the phone's browser |
| APK: "There was a problem parsing the package" | Android 7+ required; allow *Install unknown apps*; re-download the APK |
| 3D viewer blank in the APK/offline | the viewer script is a CDN module — first open with internet, or use the *Download* link (app falls back automatically) |
| Output 3 takes forever | expected on CPU; use `--render-samples 4`/lower resolution on agent runs, or a CUDA GPU |
| A job sits `RUNNING` for minutes | one GPU job at a time is by design (NFR-01) — the Jobs tab shows which; heavy walk renders queue behind each other |
| Video upload rejected | follow the on-screen guidance (blurry/exposure/framing) and recapture — bad clips never auto-retry |

Support files: `docs/operations/runbook.md` (operations, backup/retention, sign-off checklist),
`docs/operations/complete-reference.md` (every route, process and config knob) and
`docs/architecture/unified-architecture.md` (event gateway, graph engine, memory, auth).
