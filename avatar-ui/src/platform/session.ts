import { AvatarController, type Storage } from '../core/controller';
import { readSettings } from '../core/settings';
import { createBackend, type AppConfig } from '../backend';
import { WebAudioPlayer } from './WebAudioPlayer';
import { Microphone } from './Microphone';
import { WebSpeech } from './WebSpeech';
const storage: Storage = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } }, remove: k => { try { localStorage.removeItem(k); } catch { /* private mode */ } } };
export interface Session { config: AppConfig; ctl: AvatarController; mic: Microphone; player: WebAudioPlayer; backend: ReturnType<typeof createBackend>; dispose(): void }
export function createSession(config: AppConfig): Session {
  const player = new WebAudioPlayer(), mic = new Microphone(), backend = createBackend(config), reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const ctl = new AvatarController(backend, player, storage, readSettings(storage.get('avatar.settings'), reduced));
  // Edna (websocket) mode: transcribe speech in the browser and send it as
  // userText. When recognition hears nothing final (unsupported browser,
  // permission denied, silence) fall back to the plain speechEnd signal
  // and the server answers that it didn't catch anything.
  const speech = config.backend === 'websocket' ? new WebSpeech() : null;
  if (speech) speech.onError = kind => {
    if (kind === 'not-allowed' || kind === 'service-not-allowed') ctl.notify('Speech recognition is blocked or unavailable here. Allow the microphone and use Chrome over https or localhost — or type instead.', 'error');
    else if (kind === 'network') ctl.notify('Speech recognition needs an internet connection (Chrome sends audio to Google). You can type instead.', 'error');
    else if (kind === 'audio-capture') ctl.notify('No microphone was found for speech recognition. You can type instead.', 'error');
  };
  mic.onStart = () => { ctl.speechStart(); speech?.start(); };
  // Await the final transcript (Chrome delivers it around recognition
  // end): reading it synchronously used to lose fast push-to-talk input.
  mic.onEnd = ms => { void (async () => { const t = speech ? await speech.stop() : ''; if (t) ctl.say(t); else ctl.speechEnd(ms); })(); };
  const unlock = () => player.unlock(); addEventListener('pointerdown', unlock); addEventListener('keydown', unlock);
  const off = ctl.subscribe(() => { mic.avatarSpeaking = ctl.getView().conversation === 'speaking'; }); let last = performance.now();
  const timer = setInterval(() => { const n = performance.now(); ctl.tick(Math.min(5, (n - last) / 1000)); last = n; ctl.userLevel = mic.state === 'hearing' ? mic.level : null; }, 60); ctl.start();
  return { config, ctl, mic, player, backend, dispose() { clearInterval(timer); off(); removeEventListener('pointerdown', unlock); removeEventListener('keydown', unlock); mic.onStart = mic.onEnd = () => {}; speech?.abort(); mic.close(); ctl.dispose(); } };
}
