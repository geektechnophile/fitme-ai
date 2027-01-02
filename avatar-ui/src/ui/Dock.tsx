import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import type { Session } from '../platform/session';
import type { StageStats } from '../render/Stage3D';
import { PROMPTS } from '../backend/hardcoded/HardcodedBackend';
import { Caption, Icon } from './bits';
import { statusText, useKeys, useMic, useView } from './hooks';
import { SettingsDialog } from './SettingsDialog';
import { Stage } from './Stage';
import { CopyLogsButton } from './CopyLogsButton';
import { LiveLogsButton } from './LiveLogsPopup';
import { ensureUnifiedStream, pipelineNotice, renderReadyNotice } from '../core/unifiedStream';
const DEV_TOOLS = import.meta.env.DEV || import.meta.env.VITE_DEV_PANEL === '1';
const DevPanel = DEV_TOOLS ? lazy(() => import('./DevPanel')) : null;
export function Dock({ s }: { s: Session }) {
  const v = useView(s.ctl), mic = useMic(s), [text, setText] = useState(''), [open, setOpen] = useState(false), [stats, setStats] = useState<StageStats | null>(null), log = useRef<HTMLDivElement>(null), fileRef = useRef<HTMLInputElement>(null), [img, setImg] = useState<{ mime: string; base64: string; thumb: string } | null>(null), dev = DEV_TOOLS && new URLSearchParams(location.search).has('dev'), demo = s.config.backend === 'hardcoded', name = s.config.assistantName;
  useKeys(s, mic); const status = statusText(v, mic.state), busy = v.conversation === 'speaking' || v.conversation === 'thinking';
  useEffect(() => { const e = log.current; if (e && v.messages.length) e.scrollTo({ top: e.scrollHeight, behavior: v.settings.motion === 'full' ? 'smooth' : 'auto' }); }, [v.messages, v.conversation, v.settings.motion]);
  // Unified /v1 stream: pipeline/agent events share the avatar's origin.
  // Terminal transitions surface as notices; everything else lands in the
  // store for workspace views. Silent when the backend is absent (demo/dev).
  useEffect(() => {
    if (!s.config.unifiedStream) return;
    const store = ensureUnifiedStream(s.config.token ? { url: `/v1/events?token=${encodeURIComponent(s.config.token)}` } : {});
    const off = store.subscribe(ev => {
      const notice = pipelineNotice(ev) ?? renderReadyNotice(ev);
      if (notice) s.ctl.notify(notice.text, notice.kind);
    });
    return () => { off(); };  // shared stream stays up for the Workspace view
  }, [s]);
  /** Load an image file, downscale it (1280px JPEG for the wire, 160px thumb for the log). */
  const pickImage = async (f: File | undefined) => {
    if (!f) return;
    try {
      const url = URL.createObjectURL(f), im = new Image();
      await new Promise<void>((res, rej) => { im.onload = () => res(); im.onerror = () => rej(new Error('unreadable')); im.src = url; });
      const fit = (w: number, h: number, max: number) => { const k = Math.min(1, max / Math.max(w, h)); return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k))] as const; };
      const [w, h] = fit(im.width, im.height, 1280), cv = document.createElement('canvas');
      cv.width = w; cv.height = h; cv.getContext('2d')?.drawImage(im, 0, 0, w, h); URL.revokeObjectURL(url);
      const full = cv.toDataURL('image/jpeg', 0.85), [tw, th] = fit(w, h, 160), tc = document.createElement('canvas');
      tc.width = tw; tc.height = th; tc.getContext('2d')?.drawImage(cv, 0, 0, tw, th);
      setImg({ mime: 'image/jpeg', base64: full.split(',')[1] ?? '', thumb: tc.toDataURL('image/jpeg', 0.7) });
    } catch { s.ctl.notify('That image could not be read. Try a JPG or PNG file.', 'error'); }
  };
  const talk = PROMPTS.filter(p => !p.move), moves = PROMPTS.filter(p => p.move), chip = (t: string) => <button key={t} className="chip" onClick={() => s.ctl.say(t)}>{t}</button>;
  return <main className={`dock ${v.conversation}`}>
    <section className="stage" aria-label={`${name}, your assistant`}>
      <Stage s={s} {...(dev ? { onStats: setStats } : {})} />
      <div className="who"><h1>{name}</h1><p role="status" data-state={v.link !== 'online' ? 'off' : v.conversation}>{status}</p></div>
      <div className="tools"><button className="icon" aria-pressed={v.settings.muted} aria-label={v.settings.muted ? 'Turn sound on' : 'Turn sound off'} onClick={() => s.ctl.setSettings({ muted: !v.settings.muted })}><Icon n={v.settings.muted ? 'mute' : 'sound'} /></button><button className="icon" aria-label="Settings" onClick={() => setOpen(true)}><Icon n="gear" /></button><LiveLogsButton compact feature="edna" /><CopyLogsButton compact feature="edna" /></div>
      <Caption ctl={s.ctl} view={v} />
      {dev && DevPanel && <Suspense fallback={null}><DevPanel s={s} stats={stats} /></Suspense>}
    </section>
    <section className="talk" aria-label="Conversation">
      <div className="log" ref={log} tabIndex={0} role="log" aria-label="Messages">
        {!v.messages.length && <div className="start">{demo ? <><h2>Say something to {name}</h2><p>Type, use the microphone, or pick a line. This demo knows these lines only.</p><h3>Talk</h3><div className="chips">{talk.map(p => chip(p.text))}</div><h3>Move</h3><div className="chips">{moves.map(p => chip(p.text))}</div></> : <><h2>Say something to {name}</h2><p>Type below, use the microphone, or attach an image to analyse.</p></>}</div>}
        {v.messages.map(m => <div key={m.id} className={`msg ${m.who}`}><span className="sr">{m.who === 'you' ? 'You said: ' : `${name} said: `}</span><p>{m.text}</p>{m.image && <img className="msgimg" src={m.image} alt="Uploaded image" />}{m.sample && <small>Sample phrase. The demo does not recognise real speech.</small>}{m.stopped && <small>Stopped</small>}</div>)}
        {v.partial && <div className="msg you partial"><p>{v.partial}</p></div>}
        {v.conversation === 'thinking' && <div className="msg avatar wait" aria-hidden><p><i /><i /><i /></p></div>}
      </div>
      {img && <div className="attachchip"><img src={img.thumb} alt="Attached" /><span>Image attached — ask a question about it, or just send.</span><button type="button" aria-label="Remove image" onClick={() => setImg(null)}>×</button></div>}
      {v.notice && <div className={`notice ${v.notice.kind}`} role={v.notice.kind === 'error' ? 'alert' : 'status'}><span>{v.notice.text}</span><button className="icon" aria-label="Dismiss" onClick={() => s.ctl.dismiss()}><Icon n="close" /></button></div>}
      {demo && v.messages.length > 0 && <div className="strip" role="group" aria-label="Lines to try">{PROMPTS.map(p => chip(p.text))}</div>}
      <form className="composer" onSubmit={e => { e.preventDefault(); if (img) { s.ctl.sayImage(text, { mime: img.mime, base64: img.base64 }, img.thumb); setImg(null); setText(''); } else if (text.trim()) { s.ctl.say(text); setText(''); } }}>
        <button type="button" className="send attach" aria-label="Attach an image to analyse" title="Attach image (pattern photo, label, diagram…)" onClick={() => fileRef.current?.click()}><Icon n="image" /></button>
        <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp,image/gif" hidden onChange={e => { void pickImage(e.target.files?.[0]); e.target.value = ''; }} />
        <button type="button" className={`micb ${mic.live ? 'live' : ''}`} aria-pressed={mic.live} aria-label={mic.live ? 'Stop microphone' : mic.mode === 'hold' ? 'Hold or tap to talk' : 'Turn microphone on'} title={mic.mode === 'hold' ? 'Hold or tap to talk (Space)' : 'Microphone'} onPointerDown={e => { if (e.button === 0) { e.currentTarget.setPointerCapture(e.pointerId); mic.down(); } }} onPointerUp={mic.up} onPointerCancel={mic.up} onKeyDown={e => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); mic.down(); } }} onKeyUp={e => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); mic.up(); } }} onContextMenu={e => e.preventDefault()}><Icon n="mic" /></button>
        <input value={text} onChange={e => setText(e.target.value)} placeholder={mic.live ? 'Microphone is on' : `Message ${name}`} aria-label={`Message ${name}`} autoComplete="off" enterKeyHint="send" maxLength={1000} />
        {busy && !text.trim() && !img ? <button type="button" className="send stop" onClick={() => s.ctl.cancel('button')} aria-label="Stop reply" title="Stop (Esc)"><Icon n="stop" fill /></button> : <button className="send" disabled={!text.trim() && !img} aria-label="Send"><Icon n="send" /></button>}
      </form>
    </section>
    <SettingsDialog s={s} open={open} onClose={() => setOpen(false)} />
  </main>;
}
