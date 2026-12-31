/** Browser speech recognition (Chrome/Edge `SpeechRecognition`).
 *
 * The JINX Microphone class only measures volume to show listening and
 * detect pauses; transcription is this recogniser's job. Privacy note:
 * Chrome sends the audio to Google's speech service. Where the API is
 * unavailable (Firefox, non-secure origins such as LAN http:// pages),
 * `supported` is false and the session falls back to ctl.speechEnd(),
 * i.e. the Edna server answers that it heard nothing and suggests typing.
 *
 * stop() returns a Promise: Chrome often delivers the final result only
 * after stop() is called, so callers must await the `onend` event (with
 * a short timeout) instead of reading the transcript synchronously —
 * the synchronous read used to lose fast push-to-talk utterances.
 */
interface RecognitionResultLike { isFinal: boolean; item(index: number): { transcript: string } }
interface RecognitionEventLike { resultIndex: number; results: ArrayLike<RecognitionResultLike> }
interface RecognitionLike {
  lang: string; interimResults: boolean; continuous: boolean; maxAlternatives: number;
  onresult: ((e: RecognitionEventLike) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
type RecognitionCtor = new () => RecognitionLike;

export class WebSpeech {
  /** Recognition error kinds worth surfacing ('not-allowed', 'network', …). */
  onError: (kind: string) => void = () => {};
  private rec: RecognitionLike | null = null;
  private want = false;
  private active = false;
  private finalText = '';
  private stopResolve: (() => void) | null = null;
  get supported(): boolean { return !!this.ctor(); }
  private ctor(): RecognitionCtor | null {
    const w = globalThis as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
    return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
  }
  /** Begin (or keep) listening. Restarts itself after each automatic
   *  end while `want` is set, which suits hands-free mode. */
  start() {
    const C = this.ctor(); if (!C) return;
    this.want = true; this.finalText = '';
    if (!this.rec) {
      const r = this.rec = new C();
      r.lang = globalThis.navigator?.language || 'en-IN';
      r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
      r.onresult = e => {
        let fin = '';
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const res = e.results[i];
          if (res?.isFinal) fin += res.item(0)?.transcript ?? '';
        }
        if (fin.trim()) this.finalText = fin.trim();
      };
      r.onerror = e => { this.onError(e.error); };
      r.onend = () => {
        this.active = false;
        const settle = this.stopResolve; this.stopResolve = null;
        if (settle) settle();
        else if (this.want) { try { r.start(); this.active = true; } catch { /* already started */ } }
      };
    }
    try { this.rec.start(); this.active = true; } catch { /* already started */ }
  }
  /** Stop and resolve with the final transcript ('' when nothing final
   *  was heard). Waits for the recognition `end` event (max ~900ms) so
   *  a late final result is not lost. */
  stop(): Promise<string> {
    this.want = false;
    if (!this.rec || !this.active) {
      try { this.rec?.stop(); } catch { /* not running */ }
      const t = this.finalText; this.finalText = '';
      return Promise.resolve(t);
    }
    const done = new Promise<string>(resolve => {
      let settled = false;
      const finish = () => { if (settled) return; settled = true; this.stopResolve = null; const t = this.finalText; this.finalText = ''; resolve(t); };
      this.stopResolve = finish;
      setTimeout(finish, 900);
    });
    try { this.rec.stop(); } catch { this.stopResolve?.(); }
    return done;
  }
  abort() {
    this.want = false; this.finalText = '';
    try { this.rec?.abort(); } catch { /* not running */ }
    this.stopResolve?.(); this.stopResolve = null;
  }
}
