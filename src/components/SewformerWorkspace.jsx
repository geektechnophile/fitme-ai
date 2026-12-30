import { useId, useRef, useState } from "react";
import PatternSheet from "./art/PatternSheet.jsx";
import StitchView from "./art/StitchView.jsx";
import { localSewformerPreview, sewformerPreviewFromSpec } from "../lib/sewformer-preview.js";

const MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);
const FABRICS = [
  ["cotton", "Cotton"],
  ["silk", "Silk"],
  ["velvet", "Velvet"],
];
const DEBUG_REQUEST_ID = /^[A-Za-z0-9._-]{8,64}$/;

function makeRequestId() {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) return `req_${uuid}`;
  return `req_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10).padEnd(8, "0")}`;
}

function formatDebugEntry(entry) {
  const lines = [`[${entry.ts}] ${String(entry.level || "info").toUpperCase()} ${entry.source || "service"}`, entry.message || "diagnostic event"];
  if (entry.detail) lines.push(entry.detail);
  if (entry.stdout) lines.push(`stdout:\n${entry.stdout}`);
  if (entry.stderr) lines.push(`stderr:\n${entry.stderr}`);
  return lines.join("\n");
}

function EmptyPreview({ children }) {
  return <div className="sf-empty-preview">{children}</div>;
}

/** A deliberately schematic SVG, not a mesh, drape, SMPL body, or texture bake. */
function SchematicGarment({ texture, shape, pose, side }) {
  const rawId = useId();
  const patternId = `sf-texture-${rawId.replace(/:/g, "")}`;
  const width = 1 + (shape - 100) / 250;
  const armAngle = pose;
  const back = side === "back";
  const fabric = texture.fabric;
  return (
    <svg
      className="sf-schematic"
      viewBox="0 0 320 300"
      role="img"
      aria-label={`Schematic ${side} garment with local texture, shape and pose controls — approximation only`}
      data-approximation="true"
      data-fabric={fabric}
    >
      <defs>
        <pattern id={patternId} width="18" height="18" patternUnits="userSpaceOnUse" patternTransform={`scale(${texture.scale / 100})`}>
          <rect width="18" height="18" fill={texture.color} />
          {fabric === "silk" ? (
            <path d="M-4 18L18-4M4 22L22 4" stroke="rgba(255,255,255,.42)" strokeWidth="1" />
          ) : fabric === "velvet" ? (
            <><circle cx="4" cy="4" r="1.2" fill="rgba(255,255,255,.22)" /><circle cx="13" cy="13" r="1.2" fill="rgba(0,0,0,.18)" /></>
          ) : (
            <><path d="M0 4H18M0 12H18" stroke="rgba(255,255,255,.28)" strokeWidth="1" /><path d="M4 0V18M12 0V18" stroke="rgba(0,0,0,.12)" strokeWidth="1" /></>
          )}
        </pattern>
      </defs>
      <rect x="1" y="1" width="318" height="298" fill="none" stroke="currentColor" strokeOpacity=".18" strokeDasharray="4 5" />
      {/* The body is only a guide for the editing controls. */}
      <g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" opacity=".62">
        <circle cx="160" cy="40" r="22" />
        <path d="M160 62V78M160 78L160 205M160 112L112 165M160 112L208 165M160 205L137 270M160 205L183 270" />
      </g>
      <g transform={`translate(160 0) scale(${width} 1) translate(-160 0)`}>
        <path
          d={back
            ? "M116 82 Q160 68 204 82 L218 112 L202 124 L198 202 Q160 216 122 202 L118 124 L102 112 Z"
            : "M116 82 Q137 91 160 91 Q183 91 204 82 L218 112 L202 124 L198 202 Q160 216 122 202 L118 124 L102 112 Z"}
          fill={`url(#${patternId})`}
          stroke="currentColor"
          strokeWidth="1.5"
        />
        <path d={back ? "M160 76V207" : "M160 94V207"} fill="none" stroke="currentColor" strokeWidth="1" strokeDasharray="4 3" opacity=".65" />
        <path d="M122 202Q160 214 198 202" fill="none" stroke="currentColor" strokeWidth="1" opacity=".65" />
      </g>
      {/* Arm rotation is a visual approximation of pose, not a SMPL pose edit. */}
      <g transform={`rotate(${armAngle} 160 112)`} fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" opacity=".55">
        <path d="M116 112L88 166" />
        <path d="M204 112L232 166" />
      </g>
      <text x="160" y="288" textAnchor="middle" fill="currentColor" fontSize="9" letterSpacing="1.2">
        SCHEMATIC · NOT A 3D MESH
      </text>
    </svg>
  );
}

/** Upstream panels only: no reference body measurements, cut ticket or fabric claims. */
function RecoveredPatternPreview({ preview }) {
  const panels = preview.panels;
  const columns = Math.min(4, panels.length);
  const rows = Math.ceil(panels.length / columns);
  const bounds = panels.map((panel) => {
    const xs = panel.pts.map(([x]) => x);
    const ys = panel.pts.map(([, y]) => y);
    return { minX: Math.min(...xs), minY: Math.min(...ys), width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) };
  });
  const maxWidth = Math.max(...bounds.map((box) => box.width), 1);
  const maxHeight = Math.max(...bounds.map((box) => box.height), 1);
  const scale = Math.min(1, 105 / maxWidth, 75 / maxHeight);
  const width = columns * 125;
  const height = rows * 110 + 24;
  return (
    <svg
      className="pattern-sheet recovered-pattern"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label={`Upstream SewFormer panel-outline preview: ${panels.length} panels, no production measurements`}
    >
      <text x="10" y="14" fill="currentColor" fontSize="8" letterSpacing="1">UPSTREAM PATTERN · PANEL OUTLINES · NOT TO PRODUCTION SCALE</text>
      {panels.map((panel, index) => {
        const box = bounds[index];
        const x = 10 + (index % columns) * 125;
        const y = 30 + Math.floor(index / columns) * 110;
        const path = `M${panel.pts.map(([px, py]) => `${px} ${py}`).join("L")}Z`;
        return (
          <g key={`${panel.name}-${index}`}>
            <g transform={`translate(${x - box.minX * scale} ${y - box.minY * scale}) scale(${scale})`}>
              <path d={path} fill="rgba(28,27,23,.035)" stroke="currentColor" strokeWidth={1 / scale} strokeLinejoin="round" />
            </g>
            <text x={x} y={y + 86} fill="currentColor" fontSize="7" letterSpacing=".5">{panel.code} · {panel.label}</text>
          </g>
        );
      })}
    </svg>
  );
}

export default function SewformerWorkspace() {
  const inputRef = useRef(null);
  const [photo, setPhoto] = useState(null);
  const [preview, setPreview] = useState(() => localSewformerPreview());
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState({
    tone: "info",
    text: "Local approximation loaded: template parameters + the spec decoder. No RGB photo has been analysed.",
  });
  const [texture, setTexture] = useState({ color: "#a33427", fabric: "cotton", scale: 100 });
  const [shape, setShape] = useState(100);
  const [pose, setPose] = useState(0);
  const [side, setSide] = useState("front");
  const [lastRequestId, setLastRequestId] = useState(null);
  const [debugLog, setDebugLog] = useState(null);
  const [debugBusy, setDebugBusy] = useState(false);

  const choosePhoto = (event) => {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    setLastRequestId(null);
    setDebugLog(null);
    if (!IMAGE_TYPES.has(file.type)) {
      setStatus({ tone: "error", text: "Choose a PNG, JPEG or WebP RGB photo." });
      input.value = "";
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setStatus({ tone: "error", text: "That photo is larger than 8 MB. Choose a smaller image." });
      input.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => setStatus({ tone: "error", text: "The photo could not be read. Choose it again." });
    reader.onload = () => {
      setPhoto({ dataUrl: String(reader.result), name: file.name, size: file.size });
      setPreview(null);
      setStatus({ tone: "info", text: `${file.name} is ready. Recover the pattern to send it to the configured SewFormer service.` });
    };
    reader.readAsDataURL(file);
    input.value = "";
  };

  const loadLocal = () => {
    setPreview(localSewformerPreview());
    setStatus({ tone: "info", text: "Local approximation loaded. This is template-based geometry, not photo inference or a 3D edit." });
  };

  const recover = async () => {
    if (!photo) {
      setStatus({ tone: "error", text: "Choose one clothed-person RGB photo first." });
      return;
    }
    const correlationId = makeRequestId();
    setLastRequestId(correlationId);
    setDebugLog(null);
    setBusy(true);
    setStatus({ tone: "busy", text: "Sending the photo to the separately deployed SewFormer service…" });
    try {
      const response = await fetch("/planner/sewformer/reconstruct", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Request-Id": correlationId },
        body: JSON.stringify({ image: photo.dataUrl, options: { input: "rgb" } }),
      });
      const body = await response.json().catch(() => null);
      const returnedId = response.headers.get("X-Request-Id") || body?.requestId;
      if (typeof returnedId === "string" && DEBUG_REQUEST_ID.test(returnedId)) setLastRequestId(returnedId);
      if (!response.ok) throw new Error(body?.hint || body?.detail || `The reconstruction service returned ${response.status}.`);
      if (!body?.spec) throw new Error("The reconstruction service did not return a sewing-pattern spec.");
      const next = sewformerPreviewFromSpec(body.spec, { model: body.model, source: body.source });
      setPreview(next);
      setStatus({
        tone: "success",
        text: `SewFormer returned ${next.panelCount} panel(s) and ${next.stitchCount} stitch pair(s). 3D mesh reconstruction and editing still require external services.`,
      });
    } catch (error) {
      const message = error?.message || "The SewFormer service could not be reached. No photo result was produced.";
      setStatus({ tone: "error", text: `${message} Use Debug log for sanitized service and CLI diagnostics.` });
    } finally {
      setBusy(false);
    }
  };

  const showDebug = async () => {
    if (!lastRequestId || debugBusy) return;
    setDebugBusy(true);
    setDebugLog({ requestId: lastRequestId, entries: [], loading: true });
    try {
      const response = await fetch(`/planner/sewformer/debug?requestId=${encodeURIComponent(lastRequestId)}`, {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) throw new Error(body?.hint || body?.detail || `The debug service returned ${response.status}.`);
      setDebugLog({
        requestId: body?.requestId || lastRequestId,
        entries: Array.isArray(body?.entries) ? body.entries.filter((entry) => entry && typeof entry === "object" && !Array.isArray(entry)) : [],
        adapter: body?.adapter,
        found: body?.found === true,
        truncated: body?.truncated === true,
      });
    } catch (error) {
      setDebugLog({ requestId: lastRequestId, entries: [], error: error?.message || "The debug log could not be loaded." });
    } finally {
      setDebugBusy(false);
    }
  };

  const hasPreview = Boolean(preview?.panels?.length);
  const views = preview?.views || { front: null, back: null };

  return (
    <main className="sewformer-workspace" id="sewformer-workspace" aria-label="SewFormer RGB reconstruction workspace">
      <header className="sf-workspace-heading">
        <div>
          <p className="sf-kicker">RGB IMAGE → SEWING PATTERN → GARMENT WORKSPACE</p>
          <h1>SewFormer studio</h1>
          <p>One clothed-person photograph, recovered panels and stitches, then clearly separated downstream 3D tools.</p>
        </div>
        <span className="sf-boundary-badge">Pattern adapter · external 3D services</span>
      </header>

      <section className="sf-input-panel" aria-labelledby="sf-input-title">
        <div className="sf-section-heading">
          <div><span className="sf-step">01</span><h2 id="sf-input-title">RGB input</h2></div>
          <p>Upload one PNG, JPEG or WebP photo of a clothed person. The photo stays in this browser until you request reconstruction.</p>
        </div>
        <div className="sf-input-grid">
          <div className="sf-photo-slot">
            {photo ? (
              <img src={photo.dataUrl} alt={`Uploaded clothed-person photo: ${photo.name}`} />
            ) : (
              <EmptyPreview>Choose one RGB photo to begin.</EmptyPreview>
            )}
          </div>
          <div className="sf-input-actions">
            <label className="sf-file-label">
              Choose RGB photo
              <input ref={inputRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={choosePhoto} />
            </label>
            <button type="button" className="sf-primary" onClick={recover} disabled={busy || !photo}>
              {busy ? "Recovering pattern…" : "Recover sewing pattern from RGB"}
            </button>
            <button type="button" className="sf-secondary" onClick={loadLocal}>Load local approximation</button>
            <button
              type="button"
              className="sf-secondary sf-debug-button"
              onClick={showDebug}
              disabled={!lastRequestId || debugBusy}
            >
              {debugBusy ? "Loading debug log…" : debugLog ? "Refresh debug log" : "Debug log"}
            </button>
            <p className="sf-status" data-tone={status.tone} role="status" aria-live="polite">{status.text}</p>
          </div>
        </div>
      </section>

      {debugLog && (
        <section className="sf-debug-panel" aria-labelledby="sf-debug-title" data-request-id={debugLog.requestId || lastRequestId || undefined}>
          <div className="sf-section-heading">
            <div><span className="sf-step">!</span><h2 id="sf-debug-title">Debug log</h2></div>
            <span className="sf-count">sanitized · request scoped</span>
          </div>
          <p className="sf-note">
            Request {debugLog.requestId || lastRequestId}. Photos, credentials, upstream URLs and local paths are redacted. Only recent bounded events are retained.
          </p>
          {debugLog.error ? (
            <p className="sf-debug-error" role="alert">{debugLog.error}</p>
          ) : debugLog.loading ? (
            <p className="sf-debug-empty">Loading sanitized diagnostics…</p>
          ) : debugLog.entries?.length ? (
            <pre className="sf-debug-output" role="log" aria-label="Sanitized SewFormer diagnostics">{debugLog.entries.map(formatDebugEntry).join("\n\n")}</pre>
          ) : (
            <p className="sf-debug-empty">No diagnostics were retained for this request. Try the reconstruction again, then open Debug log.</p>
          )}
          {debugLog.truncated && <p className="sf-note">Older entries or CLI output were truncated to keep this log bounded.</p>}
          {debugLog.adapter && !debugLog.adapter.configured && <p className="sf-note">The RGB adapter is not configured; only planner events are available.</p>}
          {debugLog.adapter?.configured && !debugLog.adapter.available && <p className="sf-note">Planner events are shown; upstream CLI output is unavailable because the adapter is unreachable or does not provide debug logs.</p>}
        </section>
      )}

      <section className="sf-feature-map" aria-label="SewFormer features and service boundaries">
        <div>
          <h2>Direct SewFormer outputs</h2>
          <ul>
            <li>Variable numbers of 2D panels and closed Bézier edge loops</li>
            <li>Panel-edge stitch pairs and complete clothing-set grouping</li>
            <li>3D panel rotation and translation</li>
            <li>Human pose used by the model’s SMPL training regularization</li>
          </ul>
        </div>
        <div>
          <h2>Downstream / external applications</h2>
          <ul>
            <li>3D garment mesh and normals through Qualoth draping</li>
            <li>Garment texture, human shape and human pose editing</li>
            <li>RSC-Net SMPL estimates and Maya/simulation prerequisites</li>
            <li>Virtual try-on, digital avatars and character animation are downstream uses</li>
            <li>SewFactory depth, segmentation, mesh and texture labels are training annotations</li>
            <li>Human shape β was not supervised by the paper’s model</li>
          </ul>
        </div>
      </section>

      <div className="sf-results-grid">
        <section className="sf-pattern-panel" aria-labelledby="sf-pattern-title">
          <div className="sf-section-heading">
            <div><span className="sf-step">02</span><h2 id="sf-pattern-title">2D sewing pattern</h2></div>
            <span className="sf-count">{hasPreview ? `${preview.panelCount} panels · ${preview.stitchCount} stitch pairs` : "No pattern loaded"}</span>
          </div>
          {hasPreview ? (
            <div className="sf-pattern-sheet">
              {preview.source === "local-template" ? (
                <PatternSheet
                  garment={preview.garment}
                  panels={preview.panels}
                  measurements={preview.garment.measurements}
                  source="SF-LOCAL"
                  draftNote="LOCAL APPROXIMATION · NOT RGB INFERENCE"
                  instant
                />
              ) : (
                <RecoveredPatternPreview preview={preview} />
              )}
            </div>
          ) : (
            <EmptyPreview>Recover a pattern or load the local approximation to draw the panels.</EmptyPreview>
          )}
          <p className="sf-note">
            {preview?.source === "local-template"
              ? "Local template geometry only — not a photograph reconstruction."
              : "Direct upstream panel outlines; no body measurements or fabric/GSM are inferred, and this is not a 3D mesh."}
          </p>
          {preview?.placement?.length > 0 && (
            <details className="sf-placement">
              <summary>3D panel placement (rotation + translation)</summary>
              <ul>{preview.placement.map((panel) => <li key={panel.name}>{panel.name}: rotation {JSON.stringify(panel.rotation || [0, 0, 0])}; translation {JSON.stringify(panel.translation || [0, 0, 0])}</li>)}</ul>
            </details>
          )}
        </section>

        <section className="sf-flats-panel" aria-labelledby="sf-flats-title">
          <div className="sf-section-heading">
            <div><span className="sf-step">03</span><h2 id="sf-flats-title">Front / back previews</h2></div>
            <span className="sf-count">2D assembly only</span>
          </div>
          <div className="flats sf-flats">
            {["front", "back"].map((viewSide) => (
              <figure className="flat" key={viewSide}>
                {views[viewSide] ? <StitchView view={views[viewSide]} box={views.viewBox} accent={preview?.garment?.accent} /> : <EmptyPreview>No {viewSide} flat for this panel layout.</EmptyPreview>}
                <figcaption>{viewSide === "front" ? "Front preview" : "Back preview"}</figcaption>
              </figure>
            ))}
          </div>
          <p className="sf-note">These are 2D flats assembled from the recovered panels, not draped garment renders.</p>
        </section>
      </div>

      <section className="sf-edit-panel" aria-labelledby="sf-edit-title">
        <div className="sf-section-heading">
          <div><span className="sf-step">04</span><h2 id="sf-edit-title">3D garment mesh & editing</h2></div>
          <span className="sf-approx-badge">Local approximation</span>
        </div>
        <p className="sf-warning">
          Real mesh reconstruction needs an external Qualoth simulation and RSC-Net SMPL shape/pose estimates. The controls below only redraw this schematic SVG; they do not edit a garment mesh or upload a texture.
        </p>
        <div className="sf-edit-grid">
          <div className="sf-mesh-preview">
            <div className="sf-view-buttons" aria-label="Schematic view">
              {["front", "back"].map((viewSide) => <button type="button" key={viewSide} className={side === viewSide ? "is-on" : ""} onClick={() => setSide(viewSide)}>{viewSide === "front" ? "Front" : "Back"}</button>)}
            </div>
            <SchematicGarment texture={texture} shape={shape} pose={pose} side={side} />
          </div>
          <div className="sf-controls">
            <fieldset>
              <legend>Garment texture · approximation</legend>
              <label>Fabric<select value={texture.fabric} onChange={(event) => setTexture((old) => ({ ...old, fabric: event.target.value }))}>{FABRICS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
              <label>Colour<input type="color" value={texture.color} onChange={(event) => setTexture((old) => ({ ...old, color: event.target.value }))} /></label>
              <label>Texture scale<input type="range" min="50" max="200" value={texture.scale} onChange={(event) => setTexture((old) => ({ ...old, scale: Number(event.target.value) }))} /><output>{texture.scale}%</output></label>
            </fieldset>
            <fieldset>
              <legend>Human shape · approximation</legend>
              <label>Body width<input type="range" min="80" max="120" value={shape} onChange={(event) => setShape(Number(event.target.value))} /><output>{shape}%</output></label>
              <p>Not a supervised SewFormer shape β estimate.</p>
            </fieldset>
            <fieldset>
              <legend>Human pose · approximation</legend>
              <label>Arm angle<input type="range" min="-35" max="35" value={pose} onChange={(event) => setPose(Number(event.target.value))} /><output>{pose}°</output></label>
              <p>No RSC-Net or SMPL pose is being estimated or applied.</p>
            </fieldset>
            <button type="button" className="sf-external-button" disabled>Reconstruct 3D garment mesh · external service required</button>
          </div>
        </div>
      </section>
    </main>
  );
}
