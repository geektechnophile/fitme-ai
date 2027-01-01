"""Edna avatar backend, merged into the unified fitme backend (merged topology).

Port of Edna's `avatar-ui/server/edna_avatar_server.py` with the brain
calls replaced by fitme's in-process `EdnaService` + `fitme.edna.visuals`
— the deployment no longer needs its own copy of `rag/agent.py`, its
own Supabase connection, or its own Ollama client. What remains here is
purely presentation/transport, unchanged from Edna's proven server:

- the v1 WebSocket contract (`avatar-ui/docs/BACKEND_CONTRACT.md`:
  in hello/userText/userSpeechStart/userSpeechEnd/cancel/playback/
  clearData/userImage — out session/conversation/transcript/speech/
  replyEnd/error),
- sentence segmentation + estimated word timings for captions,
- Edge-TTS voice output (EDNA_TTS=off -> captions-only; any TTS failure
  degrades that sentence to captions-only, text never breaks),
- the tiny static audio server (`/audio/<file>.mp3`, port 8766 in
  standalone/dev mode; when embedded in fitme the main API handler
  serves the same directory on the app port — see fitme.server.static).

Run standalone (dev parity with Edna's deployment):

    SUPABASE_DB_URL=... python -m fitme.edna.avatar_server

or embedded in the fitme process with FITME_AVATAR=1 (the default
merged topology: one backend deployment serves both UIs). The
`websockets` import is lazy inside serve_avatar_thread()/main() so
light images without the stack still boot fitme (the __main__ guard
covers the serve call, same as MCP serving).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fitme.edna import visuals

PROTOCOL_VERSION = 1
WORDS_PER_SECOND = 2.6            # ~156 wpm spoken estimate for timings
DEFAULT_MAX_SPEECH_CHARS = 1400   # spoken cap; the full text stays in chat
MAX_IMAGE_BYTES = 8 * 1024 * 1024
IMAGE_MIMES = ("image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif")
FALLBACK_UNHEARD = ("I didn't catch any speech there. You can type your "
                    "question below, or hold the microphone button and speak.")


def audio_dir() -> Path:
    """Where generated reply audio lives. fitme.server.static mirrors
    this resolution (it is stdlib-only and cannot import this module) —
    keep the two in sync."""
    return Path(os.environ.get("FITME_AUDIO_DIR")
                or os.environ.get("EDNA_AUDIO_DIR")
                or str(Path(tempfile.gettempdir()) / "edna-tts"))


AUDIO_DIR = audio_dir()
AUDIO_DIR.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------ service

_SERVICE = None


def _svc():
    """The in-process Edna service (lazy singleton, injectable for tests
    via the module global `_SERVICE`)."""
    global _SERVICE
    if _SERVICE is None:
        from fitme.edna.service import EdnaService

        _SERVICE = EdnaService()
    return _SERVICE


def _answer_question(question: str) -> dict:
    """One corpus Q&A turn through the unified backend's EdnaService —
    same result shape Edna's rag/agent.py returned ({answer, lang,
    sources, retrieved}), so the protocol code below is unchanged."""
    return _svc().ask(question)


# ------------------------------------------------------- speech segmentation

def clean_for_speech(text: str) -> str:
    """Strip Markdown/URLs so the answer reads sensibly as captions/speech."""
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)       # [label](url) -> label
    s = re.sub(r"https?://\S+", "", s)                       # bare URLs are noise aloud
    s = s.replace("**", "").replace("__", "").replace("`", "")
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", s)              # headings
    s = re.sub(r"(?m)^\s*[-*+]\s+", "", s)                   # bullets
    s = re.sub(r"(?m)^\s*\|[\s:|-]*\|\s*$", "", s)           # markdown table separator rows
    s = s.replace("|", ", ")                                 # tables -> commas (rough)
    return re.sub(r"\s+", " ", s).strip()


_ABBREV = re.compile(r"\b(Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|approx)\.\s", re.I)


def split_sentences(text: str) -> list:
    # Protect common abbreviations ("Mr. Aldrich") from the sentence split.
    protected = _ABBREV.sub(r"\1<•>", text.strip())
    parts = [p.strip() for p in re.split(r"(?<=[.!?।])\s+|\n\s*\n", protected) if p.strip()]
    return [s for s in (clean_for_speech(p.replace("<•>", ". ")) for p in parts) if s]


def segment_for_sentence(text: str, reply_id: str, index: int) -> dict:
    words = text.split()
    duration = max(0.9, len(words) / WORDS_PER_SECOND)
    timing, t = [], 0.0
    total_chars = max(1, sum(len(w) + 1 for w in words))
    for w in words:
        span = duration * (len(w) + 1) / total_chars
        timing.append([w, round(t, 3), round(t + span, 3)])
        t += span
    seg = {"replyId": reply_id, "index": index, "text": text, "audioUrl": None,
           "duration": round(duration, 3), "visemes": [], "words": timing,
           "emotion": "neutral", "intensity": 0.4}
    if index == 0:
        seg["gesture"] = {"name": "explain", "word": 0}
    return seg


def build_segments(answer: str, reply_id: str,
                   max_chars: int = DEFAULT_MAX_SPEECH_CHARS) -> list:
    """One protocol `speech` payload per sentence, with estimated timings."""
    sentences = split_sentences(answer)
    kept, total = [], 0
    for s in sentences:
        if kept and total + len(s) > max_chars:
            break
        kept.append(s)
        total += len(s) + 1
    if not kept:
        kept = [clean_for_speech(answer)[:max_chars] or FALLBACK_UNHEARD]
    if len(kept) < len(sentences):
        kept.append("The full answer with tables is in the chat text above.")
    return [segment_for_sentence(s, reply_id, i) for i, s in enumerate(kept)]


def _unavailable_text(exc: BaseException) -> str:
    reason = (str(exc).splitlines() or [exc.__class__.__name__])[0][:160]
    reason = re.sub(r"postgres(?:ql)?://\S+", "[database url hidden]", reason)
    return ("I'm Edna, your garment-knowledge assistant, but I can't reach the "
            f"corpus right now ({reason}). On the home machine this needs "
            "the fitme backend running with SUPABASE_DB_URL set, the corpus "
            "chunks loaded, and Ollama running. The corpus documents are in "
            "the repository meanwhile — please try again once the backend "
            "is connected.")


# ------------------------------------------------------------ voice output

def _tts_enabled() -> bool:
    return os.environ.get("EDNA_TTS", "edge").strip().lower() not in ("", "off", "none", "0")


def _voice_for(lang: str) -> str:
    if lang == "te":
        return os.environ.get("EDNA_TTS_VOICE_TE", "te-IN-ShrutiPrabhuNeural")
    return os.environ.get("EDNA_TTS_VOICE_EN", "en-IN-NeerjaNeural")


def _prune_audio():
    try:
        files = sorted(AUDIO_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
        for p in files[:-300]:
            p.unlink(missing_ok=True)
    except Exception:
        pass


def _tts_mode() -> str:
    return os.environ.get("EDNA_TTS", "edge").strip().lower()


def _synthesize_piper_sync(text: str, lang: str, filename: str):
    """Offline Piper TTS: piper binary + voice model -> wav -> mp3 (ffmpeg).

    Hermetic fallback when Edge TTS has no internet. Requires `piper` on PATH
    and EDNA_PIPER_VOICE_EN/TE pointing at a .onnx voice (plus ffmpeg to
    encode the mp3 the audio routes serve). Returns None (captions-only)
    when anything is missing — never raises.
    """
    import shutil
    import subprocess
    import tempfile

    piper = shutil.which("piper")
    voice = (os.environ.get("EDNA_PIPER_VOICE_TE") if lang == "te"
             else os.environ.get("EDNA_PIPER_VOICE_EN")) or os.environ.get("EDNA_PIPER_VOICE", "")
    ffmpeg = shutil.which("ffmpeg")
    if not piper or not voice or not Path(voice).is_file() or not ffmpeg:
        return None
    wav = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav = Path(tf.name)
        proc = subprocess.run([piper, "--model", voice, "--output_file", str(wav)],
                              input=text, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not wav.is_file() or wav.stat().st_size == 0:
            return None
        out = AUDIO_DIR / filename
        enc = subprocess.run([ffmpeg, "-y", "-i", str(wav), str(out)],
                             capture_output=True, text=True, timeout=60)
        if enc.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
            return None
        _prune_audio()
        return filename, round(max(0.9, len(text.split()) / WORDS_PER_SECOND), 3), []
    except Exception as e:
        print(f"[edna-avatar] piper tts failed ({e!r}) — captions only", file=sys.stderr, flush=True)
        return None
    finally:
        if wav is not None:
            wav.unlink(missing_ok=True)


async def _synthesize(text: str, lang: str, filename: str):
    """TTS one sentence -> (filename, duration_s, real word timings).

    Edge TTS (default, real word timings) or offline Piper (EDNA_TTS=piper,
    estimated timings). Returns None on any failure (caller keeps the
    captions-only segment).
    """
    if not _tts_enabled():
        return None
    if _tts_mode() == "piper":
        import asyncio

        return await asyncio.to_thread(_synthesize_piper_sync, text, lang, filename)
    try:
        import edge_tts
        path = AUDIO_DIR / filename
        words, last_end = [], 0.0
        with open(path, "wb") as f:
            async for chunk in edge_tts.Communicate(text, _voice_for(lang)).stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    off = chunk["offset"] / 10_000_000
                    end = off + chunk["duration"] / 10_000_000
                    words.append([chunk["text"], round(off, 3), round(end, 3)])
                    last_end = max(last_end, end)
        if not path.is_file() or path.stat().st_size == 0:
            return None
        _prune_audio()
        duration = last_end or max(0.9, len(text.split()) / WORDS_PER_SECOND)
        return filename, round(duration, 3), words
    except Exception as e:
        print(f"[edna-avatar] tts failed ({e!r}) — captions only for this sentence",
              file=sys.stderr, flush=True)
        return None


class _AudioHandler(BaseHTTPRequestHandler):
    """Serves generated reply audio under /audio/<file>.mp3 (read-only)."""

    def do_GET(self):
        name = Path(self.path.split("?")[0]).name
        path = AUDIO_DIR / name
        if self.path.split("?")[0].startswith("/audio/") and name.endswith(".mp3") \
                and path.is_file():
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass


def start_audio_server(host: str, port: int):
    try:
        httpd = ThreadingHTTPServer((host, port), _AudioHandler)
    except OSError as e:
        print(f"[edna-avatar] audio server on :{port} unavailable ({e!r}) — "
              "replies will be captions-only", file=sys.stderr, flush=True)
        return None
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"[edna-avatar] audio on http://{host}:{port}/audio/", file=sys.stderr, flush=True)
    return httpd


# ------------------------------------------------------------------- images

def decode_image(payload) -> bytes:
    """Validate/decode a userImage payload -> raw bytes (ValueError if bad)."""
    if not isinstance(payload, dict):
        raise ValueError("no image was attached")
    mime = str(payload.get("mime", "")).lower()
    if mime not in IMAGE_MIMES:
        raise ValueError(f"unsupported image type '{mime or 'unknown'}' — "
                         "please upload a JPG, PNG, WebP or GIF")
    try:
        data = base64.b64decode(payload.get("base64", ""))
    except Exception:
        raise ValueError("the image data could not be decoded")
    if not data:
        raise ValueError("the attached image is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("the image is larger than 8 MB — please use a smaller one")
    return data


def _analyze_image_sync(data: bytes, question: str):
    """Delegate to the merged visuals pipeline (fitme.edna.visuals):
    VLM description + OCR + CLIP neighbours + corpus, grounded answer.
    Returns (text, lang)."""
    return visuals.analyze_image_sync(data, question)


# --------------------------------------------------------------- connection

_CONVERSATION_BUS = None


def _publish_conversation(session_id: str, type_: str, payload: dict) -> None:
    """Mirror every outbound avatar message onto the unified /v1 event bus
    (conversation.* canonical events). Observability only — a bus failure
    must never break the socket loop, hence the blanket guard."""
    global _CONVERSATION_BUS
    try:
        if _CONVERSATION_BUS is None:
            from fitme.contracts.events import conversation_event
            from fitme.server.eventbus import get_bus

            _CONVERSATION_BUS = (get_bus(), conversation_event)
        bus, builder = _CONVERSATION_BUS
        bus.publish(builder(type_, payload if isinstance(payload, dict) else {},
                            session_id))
    except Exception:
        pass


class Connection:
    def __init__(self, ws, token: str):
        self.ws = ws
        self.token = token
        self.session_id = "edna-" + format(int(time.time() * 1000), "x")
        self.seq = 0
        self.reply_no = 0
        self.generation = 0          # bumped on cancel/new question
        self.tasks = set()
        self.greeted = False

    async def send(self, type_: str, payload: dict):
        self.seq += 1
        _publish_conversation(self.session_id, type_, payload)
        msg = {"v": PROTOCOL_VERSION, "sessionId": self.session_id,
               "seq": self.seq, "ts": int(time.time() * 1000),
               "type": type_, "payload": payload}
        try:
            await self.ws.send(json.dumps(msg, ensure_ascii=False))
        except Exception:
            pass  # socket gone; the read loop will end

    async def _speak(self, text: str, generation: int, lang: str = "en"):
        if generation != self.generation:
            return
        self.reply_no += 1
        reply_id = f"r{self.reply_no}"
        for seg in build_segments(text, reply_id):
            if generation != self.generation:   # cancelled mid-reply
                return
            try:
                synth = await asyncio.wait_for(
                    _synthesize(seg["text"], lang,
                                f"{reply_id}-{seg['index']}.mp3"), timeout=25)
            except Exception:
                synth = None
            if generation != self.generation:
                return
            if synth:
                name, duration, words = synth
                seg["audioUrl"] = f"/audio/{name}"
                seg["duration"] = duration
                if words:
                    seg["words"] = words
            await self.send("speech", seg)
            await asyncio.sleep(0.12)
        await self.send("replyEnd", {"replyId": reply_id, "cancelled": False})

    def _spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _answer(self, question: str, generation: int):
        await self.send("conversation", {"state": "thinking"})
        lang = "en"
        try:
            result = await asyncio.to_thread(_answer_question, question)
            text, lang = result["answer"], result.get("lang", "en")
        except Exception as e:  # corpus/model down: say so, don't die
            print(f"[edna-avatar] answer failed: {e!r}", file=sys.stderr, flush=True)
            text = _unavailable_text(e)
        await self._speak(text, generation, lang)

    async def _answer_image(self, payload, question: str, generation: int):
        await self.send("conversation", {"state": "thinking"})
        lang = "te" if re.search(r"[\u0c00-\u0c7f]", question or "") else "en"
        try:
            data = decode_image(payload)
        except ValueError as e:
            await self._speak(f"I couldn't read that image: {e}.", generation, lang)
            return
        try:
            text, lang = await asyncio.to_thread(_analyze_image_sync, data, question)
        except Exception as e:
            print(f"[edna-avatar] image analysis failed: {e!r}",
                  file=sys.stderr, flush=True)
            text = _unavailable_text(e)
        await self._speak(text, generation, lang)

    async def handle(self, raw) -> bool:
        """Returns False when the connection should be closed."""
        try:
            cmd = json.loads(raw)
        except Exception:
            return True
        type_ = cmd.get("type")
        if type_ == "hello":
            if self.token and cmd.get("token", "") != self.token:
                await self.ws.close(code=1008, reason="bad token")
                return False
            self.greeted = True
            await self.send("session", {
                "conversation": "idle", "posture": "standing",
                "emotion": "neutral", "brain": "fitme backend · Edna corpus + Ollama"})
        elif type_ == "userText":
            question = str(cmd.get("text", "")).strip()
            if question:
                self.generation += 1
                self._spawn(self._answer(question, self.generation))
        elif type_ == "userImage":
            self.generation += 1
            self._spawn(self._answer_image(
                cmd.get("image"), str(cmd.get("text", "")), self.generation))
        elif type_ == "userSpeechStart":
            await self.send("conversation", {"state": "listening"})
        elif type_ == "userSpeechEnd":
            # Browser STT normally converts speech to userText before this;
            # reaching here means nothing final was transcribed.
            self.generation += 1
            self._spawn(self._speak(FALLBACK_UNHEARD, self.generation))
        elif type_ == "cancel":
            self.generation += 1
            if self.reply_no:
                await self.send("replyEnd", {
                    "replyId": f"r{self.reply_no}", "cancelled": True})
        elif type_ == "clearData":
            self.generation += 1
        # playback: informational only
        return True


async def handle_ws(ws):
    conn = Connection(ws, os.environ.get("EDNA_AVATAR_TOKEN", ""))
    try:
        async for raw in ws:
            if not await conn.handle(raw):
                break
    except Exception:
        pass  # client went away mid-reply etc.


# -------------------------------------------------------------------- serve

def serve_avatar_thread(host: str = "127.0.0.1", port: int = 8765,
                        audio_port: int | None = None) -> threading.Thread:
    """Serve the avatar WebSocket on a daemon thread (own event loop).

    `websockets` imports HERE, synchronously, so a light image without
    the stack raises ImportError to the caller (fitme's __main__ guard
    treats that like the MCP stack: log + continue serving HTTP). The
    socket is pre-bound so port conflicts also raise synchronously
    (OSError). `audio_port=None` (embedded mode) skips the standalone
    audio server — fitme's main handler serves /audio/ itself.
    """
    from websockets.asyncio.server import serve  # lazy: light images skip it

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(128)
    if audio_port is not None:
        start_audio_server(host, audio_port)

    async def runner():
        async with serve(handle_ws, sock=sock):
            print(f"[edna-avatar] listening on ws://{host}:{port}/avatar "
                  "(merged fitme backend)", file=sys.stderr, flush=True)
            await asyncio.Future()  # serve until interrupted

    thread = threading.Thread(target=lambda: asyncio.run(runner()),
                              name="fitme-edna-avatar", daemon=True)
    thread.start()
    return thread


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=os.environ.get("EDNA_AVATAR_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int,
                    default=int(os.environ.get("EDNA_AVATAR_PORT", "8765")))
    ap.add_argument("--audio-port", type=int,
                    default=int(os.environ.get("EDNA_AUDIO_PORT", "8766")))
    args = ap.parse_args(argv)
    serve_avatar_thread(args.host, args.port, audio_port=args.audio_port)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
