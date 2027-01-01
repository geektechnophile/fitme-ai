"""Filling the gallery: catalogue metadata for everything that can be built, real assets
for everything that has been.

Seeding is idempotent and order matters: catalogue rows come first, then any finished
gallery folders are read back (`outfit.json` is the truth) and overwrite their row.
"""

from __future__ import annotations

import json
from pathlib import Path

from fitme.server.db import Database
from fitme.server.storage import DataRoot


def seed_catalogue(db: Database) -> int:
    """One row per build definition (every wave, tier M): browsable before it exists."""
    from fitme.library import builds

    n = 0
    for b in builds():
        db.upsert_outfit({
            "outfit_id": b.id, "name": b.title, "variant": b.variant,
            "category": b.entry.category, "sex": b.sex, "age_group": b.entry.group,
            "min_age": b.entry.min_age, "max_age": b.entry.max_age,
            "simulation_wave": b.entry.wave, "default_fabric": b.entry.fabric,
            "view_coverage": "front_back", "built": 0, "status": "pending", "faults": [],
            "folder": None, "thumbnail": None, "preview": None, "pattern": None,
            "spec": b.spec.model_dump(mode="json")})
        n += 1
    return n


def register_built(db: Database, folder: Path) -> str | None:
    """One finished outfit folder becomes (or updates) its gallery row. `outfit.json`
    is the truth. Returns the outfit id, or None when the folder holds no finished outfit."""
    outfit_json = folder / "outfit.json"
    if not outfit_json.is_file():
        return None
    try:
        o = json.loads(outfit_json.read_text())
    except Exception:
        return None
    looks = sorted(folder.glob("look*.jpg")) or sorted(folder.glob("*.jpg"))
    db.upsert_outfit({
        "outfit_id": o["outfit_id"], "name": o.get("name", o["outfit_id"]),
        "variant": o.get("variant", ""), "category": o.get("category", ""),
        "sex": o.get("sex", ""), "age_group": o.get("age_group", ""),
        "min_age": (o.get("ages") or [0, 0])[0], "max_age": (o.get("ages") or [0, 0])[1],
        "simulation_wave": o.get("simulation_wave", 1),
        "default_fabric": o.get("default_fabric", ""),
        "view_coverage": o.get("view_coverage", "front_only"),
        "built": 1, "status": o.get("status", "passed"), "faults": o.get("faults", []),
        "folder": str(folder),
        "thumbnail": looks[0].name if looks else None,
        "preview": "outfit.glb" if (folder / "outfit.glb").is_file() else None,
        "pattern": "pattern.svg" if (folder / "pattern.svg").is_file() else None,
        "spec": o.get("spec")})
    return str(o["outfit_id"])


def scan_built(db: Database, root: DataRoot) -> int:
    """Finished garments in the gallery folder become rows with their real assets."""
    n = 0
    gallery = root.root / "gallery"
    for folder in sorted(p for p in gallery.iterdir() if p.is_dir()):
        if register_built(db, folder) is not None:
            n += 1
    return n


def seed(db: Database, root: DataRoot) -> dict:
    catalogue = seed_catalogue(db)
    built = scan_built(db, root)
    return {"catalogue_rows": catalogue, "built_rows": built}


def register_job_outfits(db: Database, job_id: str, folder: Path) -> list[str]:
    """Every finished outfit a job built becomes its own gallery row — additively.

    Photo builds land in the job's folder one level down (`jobs/<job>/<outfit_id>/`).
    Each build gets its own unique gallery id (the build's id plus this job's suffix),
    so building the same photo again adds a new outfit instead of silently replacing
    the previous one (owner, 24 Dec: every output stays until the user deletes it).
    The row's `folder` points into the job's folder, where the artifacts stay served.
    Returns the new gallery ids."""
    made: list[str] = []
    folder = Path(folder)
    if not folder.is_dir():
        return made
    suffix = "".join(c for c in job_id if c.isalnum())[-6:] or "job"
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        outfit_json = sub / "outfit.json"
        if not (outfit_json.is_file() and (sub / "outfit.glb").is_file()):
            continue
        try:
            o = json.loads(outfit_json.read_text())
        except Exception:
            continue
        base = str(o.get("outfit_id") or sub.name)
        gallery_id = f"{base}-{suffix}"
        # the folder's own truth file takes the unique id, so every record agrees
        if o.get("outfit_id") != gallery_id:
            o["outfit_id"] = gallery_id
            try:
                outfit_json.write_text(json.dumps(o, indent=1))
            except OSError:
                pass
        looks = sorted(sub.glob("look*.jpg")) or sorted(sub.glob("thumbnail.jpg")) \
            or sorted(sub.glob("*.jpg"))
        db.upsert_outfit({
            "outfit_id": gallery_id, "name": o.get("name", base),
            "variant": o.get("variant", ""), "category": o.get("category", ""),
            "sex": o.get("sex", ""), "age_group": o.get("age_group", ""),
            "min_age": (o.get("ages") or [0, 0])[0], "max_age": (o.get("ages") or [0, 0])[1],
            "simulation_wave": o.get("simulation_wave", 1),
            "default_fabric": o.get("default_fabric", ""),
            "view_coverage": o.get("view_coverage", "front_only"),
            "built": 1, "status": o.get("status", "passed"), "faults": o.get("faults", []),
            "folder": str(sub),
            "thumbnail": looks[0].name if looks else None,
            "preview": "outfit.glb",
            "pattern": "pattern.svg" if (sub / "pattern.svg").is_file() else None,
            "spec": o.get("spec")})
        made.append(gallery_id)
    return made


# what counts as a user output inside a job folder, and what each one is called
OUTPUT_KINDS = (("avatar.glb", "avatar", "Avatar body (Output 1)"),
                ("measurements.json", "measurements", "Measurements (Output 1)"),
                ("output2.glb", "fit", "Fitted outfit (Output 2)"),
                ("output3.mp4", "walk", "Ramp-walk video (Output 3)"))


def _resolve_job_folder(job: dict, jobs_root: Path) -> Path:
    """The job's real folder: its recorded folder when it exists (absolute,
    or relative to the data root / cwd as older registries stored it),
    else the canonical `<jobs_root>/<job_id>`."""
    jobs_root = Path(jobs_root)
    raw = job.get("folder")
    candidates: list[Path] = []
    if raw:
        path = Path(raw)
        candidates += [path if path.is_absolute() else jobs_root.parent / path,
                       jobs_root / path.name, path]
    candidates.append(jobs_root / str(job["job_id"]))
    for cand in candidates:
        if cand.is_dir():
            return cand
    return candidates[-1]


def _piece_colour_fabric(spec: dict) -> tuple[str | None, str | None]:
    """The first piece's chosen colour + fabric from a garment spec dict."""
    pieces = spec.get("pieces") if isinstance(spec, dict) else None
    if not isinstance(pieces, list) or not pieces or not isinstance(pieces[0], dict):
        return None, None
    first = pieces[0]
    return (first.get("look") or {}).get("colour"), first.get("fabric")


def _output_meta(db: Database | None, job: dict, folder: Path) -> dict:
    """What an output shows: which garment, which colour/fabric, which avatar.

    Sources, in order: the job payload (avatar / outfit / look the owner
    picked), the fit report and spec recorded in the job folder (the
    garment's own colourway when no look was chosen), and the outfit
    registry for display names. Every field is best-effort — an output
    with no recorded provenance simply carries no meta."""
    meta: dict = {}
    payload = job.get("payload") if job else None
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except Exception:
            payload = {}
    if not isinstance(payload, dict):
        payload = {}
    identifiers = payload.get("identifiers") or {}
    avatar = (payload.get("avatar") or identifiers.get("avatar_id")
              or (job or {}).get("avatar_id"))
    if avatar:
        meta["avatar_id"] = Path(str(avatar)).name
    if not meta.get("avatar_id"):
        try:
            recorded = json.loads((folder / "measurements.json").read_text())
            if isinstance(recorded, dict) and recorded.get("avatar_id"):
                meta["avatar_id"] = str(recorded["avatar_id"])
        except Exception:
            pass
    outfit_id = (payload.get("outfit") or identifiers.get("outfit_id")
                 or (job or {}).get("outfit_id"))
    if outfit_id:
        meta["outfit_id"] = str(outfit_id)
    outfit_name = payload.get("name")
    if not outfit_name and outfit_id and db is not None:
        row = db.outfit(str(outfit_id))
        if row is None:  # tier-suffixed ids (…-m) resolve by their base id
            row = db.outfit(str(outfit_id).rsplit("-", 1)[0])
        if row:
            outfit_name = row.get("name")
    report = {}
    try:
        loaded = json.loads((folder / "fit_reconciliation_report.json").read_text())
        if isinstance(loaded, dict):
            report = loaded
    except Exception:
        pass
    if not outfit_name and report.get("outfit"):
        outfit_name = report["outfit"]
    if outfit_name:
        meta["outfit_name"] = str(outfit_name)
    look = payload.get("look") or {}
    colour_hex = look.get("colour") if isinstance(look, dict) else None
    colour_name = None
    fabric = look.get("fabric") if isinstance(look, dict) else None
    if isinstance(look, dict) and look.get("palette_id"):
        from fitme.garment.colourways import PALETTE_BY_ID

        pal = PALETTE_BY_ID.get(str(look["palette_id"]))
        if pal:
            colour_hex, colour_name = pal["hex"], pal["name"]
    if not colour_hex or not fabric:
        spec = payload.get("spec") or {}
        spec_hex, spec_fabric = _piece_colour_fabric(spec)
        if spec_hex is None and not spec:
            try:
                recorded_spec = json.loads((folder / "spec.json").read_text())
            except Exception:
                recorded_spec = {}
            spec_hex, spec_fabric = _piece_colour_fabric(recorded_spec)
        colour_hex = colour_hex or spec_hex
        fabric = fabric or spec_fabric
    if colour_hex:
        meta["color_hex"] = str(colour_hex)
    if colour_name:
        meta["color_name"] = colour_name
    if fabric:
        meta["fabric"] = str(fabric)
        from fitme.garment.colourways import CHART_BY_FABRIC

        entry = CHART_BY_FABRIC.get(str(fabric))
        if entry:
            meta["fabric_name"] = entry["name"]
    return meta


def _outputs_in(folder: Path, base: dict, meta: dict | None = None) -> list[dict]:
    rows: list[dict] = []
    thumb = "thumbnail.jpg" if (folder / "thumbnail.jpg").is_file() else None
    for name, kind, label in OUTPUT_KINDS:
        f = folder / name
        if f.is_file():
            row = base | (meta or {}) | {"kind": kind, "label": label, "file": name,
                          "size": f.stat().st_size}
            if thumb and kind in ("fit", "avatar"):
                row["thumbnail"] = thumb
            rows.append(row)
    # built outfits one folder down (photo builds, Output 4)
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        glb = sub / "outfit.glb"
        if not (glb.is_file() and (sub / "outfit.json").is_file()):
            continue
        try:
            o = json.loads((sub / "outfit.json").read_text())
        except Exception:
            o = {}
        sthumb = next((t.name for t in (sorted(sub.glob("look*.jpg"))
                                        + sorted(sub.glob("thumbnail.jpg")))), None)
        outfit_meta = dict(meta or {})
        if o.get("outfit_id"):
            outfit_meta["outfit_id"] = o["outfit_id"]
        if o.get("name"):
            outfit_meta["outfit_name"] = o["name"]
        o_hex, o_fabric = _piece_colour_fabric(o.get("spec") or {})
        if o_hex and "color_hex" not in outfit_meta:
            outfit_meta["color_hex"] = str(o_hex)
        if o_fabric and "fabric" not in outfit_meta:
            outfit_meta["fabric"] = str(o_fabric)
        rows.append(base | outfit_meta | {"kind": "outfit",
                            "label": f"Built outfit — {o.get('name', sub.name)} (Output 4)",
                            "file": f"{sub.name}/outfit.glb", "size": glb.stat().st_size,
                            "thumbnail":
                                f"{sub.name}/{sthumb}" if sthumb else None})
    return rows


def collect_outputs(db: Database, jobs_root: Path) -> list[dict]:
    """Every output ever produced, newest first — avatars, fitted outfits, ramp-walk
    videos and built outfits (including the ones inside job subfolders), across ALL
    jobs with no hundred-job cap. An output disappears only when its file is deleted.
    Job folders found on disk without a registry row are included too: the files
    are the history, the registry is only an index to them."""
    jobs_root = Path(jobs_root)
    rows: list[dict] = []
    seen: set[str] = set()
    for job in db.jobs(limit=None):
        seen.add(str(job["job_id"]))
        folder = _resolve_job_folder(job, jobs_root)
        if not folder.is_dir():
            continue
        base = {"job_id": job["job_id"], "job_status": job.get("status"),
                "created_at": job.get("created_at")}
        rows += _outputs_in(folder, base, _output_meta(db, job, folder))
    if jobs_root.is_dir():
        for folder in sorted(q for q in jobs_root.iterdir()
                             if q.is_dir() and not q.name.startswith(".")):
            if folder.name in seen:
                continue
            try:
                created = folder.stat().st_mtime
            except OSError:
                created = None
            base = {"job_id": folder.name, "job_status": None, "created_at": created}
            rows += _outputs_in(folder, base, _output_meta(db, {}, folder))
    rows.sort(key=lambda r: (str(r.get("created_at") or "")), reverse=True)
    return rows


# ---------------------------------------------------------------- the gallery page
# `/` and `/page` (owner, 24 Dec 2026): the outfit gallery in an iPad / iOS-style glass
# look — paged, scrollable, each garment previewed as a 2D sewing pattern marker or a
# 3D garment rendering. The Assets tab shows this same page (embed=1).

PAGE_SIZE = 12
_GLASS_CSS = """
:root { --ink:#1d2433; --muted:#5b6578; --glass:rgba(255,255,255,.62);
  --glass-strong:rgba(255,255,255,.86); --stroke:rgba(255,255,255,.7); --blue:#0a72e8; }
* { box-sizing: border-box; }
html, body { margin: 0; min-height: 100%; }
body { font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text",
  "Helvetica Neue", system-ui, sans-serif; color: var(--ink); -webkit-font-smoothing: antialiased;
  background: radial-gradient(1200px 700px at 10% -10%, #dfe9fb 0%, transparent 60%),
    radial-gradient(900px 600px at 100% 0%, #f6e7f3 0%, transparent 55%),
    linear-gradient(160deg, #eef2f9 0%, #e4eaf5 100%); background-attachment: fixed; }
header.glass-bar { position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; gap: 10px;
  align-items: center; justify-content: space-between; padding: 14px 22px;
  background: var(--glass-strong); backdrop-filter: blur(22px) saturate(1.4);
  -webkit-backdrop-filter: blur(22px) saturate(1.4); border-bottom: 1px solid var(--stroke); }
header h1 { font-size: 20px; font-weight: 650; letter-spacing: -.01em; margin: 0; }
header .count { color: var(--muted); font-size: 13px; }
form.filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
form.filters label { font-size: 12px; color: var(--muted); display: flex; gap: 4px; align-items: center; }
input, select, button { font: inherit; }
input, select { padding: 7px 10px; border-radius: 12px; border: 1px solid rgba(29,36,51,.12);
  background: rgba(255,255,255,.8); color: var(--ink); width: 130px; }
input[name=q] { width: 180px; }
button, .pill-btn { padding: 8px 14px; border-radius: 999px; border: 1px solid rgba(255,255,255,.8);
  background: rgba(255,255,255,.75); color: var(--blue); font-weight: 560; cursor: pointer;
  text-decoration: none; box-shadow: 0 1px 2px rgba(29,36,51,.08); }
button:hover, .pill-btn:hover { background: #fff; }
main { padding: 20px 22px 40px; }
main.embed { padding: 14px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 16px; }
.card { background: var(--glass); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  border: 1px solid var(--stroke); border-radius: 22px; overflow: hidden; display: flex;
  flex-direction: column; box-shadow: 0 10px 30px rgba(29,36,51,.08); }
.thumb { aspect-ratio: 3 / 4; background: linear-gradient(180deg, #f7f9fd, #e7ecf5);
  display: flex; align-items: center; justify-content: center; color: var(--muted);
  font-size: 13px; text-align: center; padding: 10px; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.card .body { padding: 12px 14px 14px; display: flex; flex-direction: column; gap: 6px; flex: 1; }
.card h2 { font-size: 15px; font-weight: 620; margin: 0; line-height: 1.25; }
.meta { font-size: 12px; color: var(--muted); }
.tags { display: flex; gap: 5px; flex-wrap: wrap; }
.tag { font-size: 11px; padding: 3px 8px; border-radius: 999px; background: rgba(10,114,232,.1); color: #0957b3; }
.tag.dim { background: rgba(29,36,51,.07); color: var(--muted); }
.tag.warn { background: rgba(217,140,20,.14); color: #8a5a00; }
.card .actions { margin-top: auto; padding-top: 6px; display: flex; gap: 6px; }
.card .actions button { flex: 1; padding: 7px 10px; font-size: 13px; }
.pager { display: flex; align-items: center; justify-content: center; gap: 12px; margin: 24px 0 0; }
.pager span { font-size: 13px; color: var(--muted); }
.empty { padding: 40px; text-align: center; color: var(--muted); }
/* the popup: a glass sheet over the page */
.sheet { position: fixed; inset: 0; z-index: 50; display: none; align-items: center; justify-content: center;
  background: rgba(20,26,38,.32); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); }
.sheet.open { display: flex; }
.sheet-card { width: min(960px, calc(100vw - 28px)); max-height: 88vh; overflow: auto; background: var(--glass-strong);
  border: 1px solid var(--stroke); border-radius: 26px; padding: 18px 22px 22px;
  box-shadow: 0 30px 80px rgba(20,26,38,.35); -webkit-overflow-scrolling: touch; }
.sheet-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.sheet-head h2 { font-size: 18px; margin: 0; font-weight: 650; }
.seg { display: inline-flex; background: rgba(29,36,51,.07); border-radius: 999px; padding: 3px; }
.seg button { background: transparent; border: 0; box-shadow: none; color: var(--muted); padding: 6px 14px; }
.seg button.on { background: #fff; color: var(--ink); box-shadow: 0 1px 3px rgba(29,36,51,.12); }
.marker { width: 100%; min-width: 0; max-width: 100%; background: #fff; border-radius: 16px;
  padding: 12px; overflow: hidden; text-align: center; }
.marker img { display: block; width: auto; max-width: 100%; height: auto; margin: 0 auto; }
.sheet h3 { font-size: 14px; margin: 18px 0 6px; font-weight: 650; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid rgba(29,36,51,.08); vertical-align: top; }
th { color: var(--muted); font-weight: 560; font-size: 12px; }
.swatch { display: inline-block; width: 14px; height: 14px; border-radius: 50%; vertical-align: -2px;
  border: 1px solid rgba(29,36,51,.2); margin-right: 6px; }
.note { font-size: 12px; color: var(--muted); line-height: 1.45; }
model-viewer { width: 100%; height: 60vh; background: linear-gradient(180deg,#f7f9fd,#e3e9f4); border-radius: 16px; }
/* Compact iPhone-style duo catalogue and a touch-friendly preview sheet. */
header.glass-bar{padding:18px clamp(16px,3vw,28px);gap:12px}
header h1{font-size:clamp(22px,4vw,30px);letter-spacing:-.035em}
main{max-width:1440px;margin:auto;padding:20px clamp(14px,3vw,28px) calc(36px + env(safe-area-inset-bottom))}
main.embed{padding:14px 14px calc(28px + env(safe-area-inset-bottom))}
.gallery-heading{display:flex;align-items:end;justify-content:space-between;gap:12px;margin-bottom:16px}
.gallery-heading h2{margin:0;font-size:22px;letter-spacing:-.035em}.gallery-heading p{margin:4px 0 0;color:var(--muted);font-size:13px}
.gallery-count{flex:none;border:1px solid #fff;border-radius:999px;background:#ffffffa6;color:#637086;padding:6px 10px;font-size:12px}
form.filters{padding:12px;background:#ffffff80;border:1px solid #fff;border-radius:18px;margin:0 0 18px;gap:10px}
form.filters label{display:grid;gap:4px;font-size:11px;font-weight:650;text-transform:capitalize}
form.filters input,form.filters select{min-height:44px;max-width:100%;border-radius:11px}form.filters button{min-height:44px;align-self:end}
.grid{grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px}
.card{border-radius:20px;min-width:0;box-shadow:0 6px 24px #2937500e}
.thumb{aspect-ratio:4/5;padding:0;background:linear-gradient(145deg,#fafbfe,#e6edf7)}
.thumb img{object-fit:contain}.card .body{gap:7px}.card h2{overflow-wrap:anywhere}.meta{line-height:1.4}
.card .actions{gap:8px}.card .actions button{min-height:44px;background:#fff;color:#245b95;border:1px solid #d6e1ee}.card .actions button:disabled{opacity:.45;cursor:not-allowed}
button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #377bd2;outline-offset:2px}
.sheet-card{overscroll-behavior:contain}.sheet-head{position:sticky;top:-18px;z-index:2;padding:10px 0;background:#f6f8fcf2;backdrop-filter:blur(18px);flex-wrap:wrap}
.sheet-head h2{flex:1;min-width:100px;overflow-wrap:anywhere}.sheet-head button{min-height:44px}
.sheet-card:focus{outline:none}.pager .pill-btn{min-height:44px;display:inline-flex;align-items:center}
@media(max-width:600px){
  .grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}main{padding:14px 12px calc(28px + env(safe-area-inset-bottom))}
  .gallery-heading h2{font-size:20px}.gallery-heading p{font-size:12px}.gallery-count{font-size:11px}
  form.filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;padding:10px}form.filters label{min-width:0}form.filters input,form.filters select{width:100%}form.filters button{width:100%}
  .card{border-radius:16px}.card .body{padding:10px;gap:6px}.card h2{font-size:14px}.meta{font-size:11px}.tag{font-size:10px;padding:3px 6px}.card .actions{gap:5px}.card .actions button{padding:8px 5px}
  .sheet{align-items:flex-end}.sheet-card{width:100%;max-height:92dvh;border-radius:24px 24px 0 0;padding:14px 16px calc(20px + env(safe-area-inset-bottom))}.sheet-head{top:-14px}.sheet-head h2{font-size:16px}.sheet-head .seg button{padding:6px 10px}.sheet-head #sheet-tabs{order:3;width:100%}.seg{display:flex}.seg button{flex:1}model-viewer{height:52vh}
}
@media(max-width:320px){.grid{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important;animation:none!important}}

"""

_GLASS_JS = """
const $ = (s, r = document) => r.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const sheet = $("#sheet");
let opener = null, previewRequest = 0;
function closeSheet() { previewRequest++; sheet.classList.remove("open"); sheet.setAttribute("aria-hidden", "true"); $("#sheet-body").innerHTML = ""; opener?.focus(); opener = null; }
$("#sheet-close").addEventListener("click", closeSheet);
sheet.addEventListener("click", (e) => { if (e.target === sheet) closeSheet(); });
document.addEventListener("keydown", (e) => {
  if (!sheet.classList.contains("open")) return;
  if (e.key === "Escape") { e.preventDefault(); closeSheet(); return; }
  if (e.key !== "Tab") return;
  const focusable = [...sheet.querySelectorAll('button:not([disabled]), a[href], model-viewer[tabindex]')];
  if (!focusable.length) { e.preventDefault(); return; }
  if (e.shiftKey && (document.activeElement === focusable[0] || !sheet.contains(document.activeElement))) {e.preventDefault(); focusable[focusable.length-1].focus();}
  else if (!e.shiftKey && document.activeElement === focusable[focusable.length-1]) {e.preventDefault(); focusable[0].focus();}
});
async function openPreview(id, mode) {
  const request = ++previewRequest;
  if (!sheet.classList.contains("open")) { opener = document.activeElement; sheet.classList.add("open"); sheet.setAttribute("aria-hidden", "false"); $("#sheet-close").focus(); }
  $("#sheet-title").textContent = "Outfit preview";
  $("#sheet-tabs").innerHTML = "";
  $("#sheet-body").textContent = "Loading outfit…";
  let o;
  try {
    const response = await fetch(`/api/gallery/${encodeURIComponent(id)}`, {cache:"no-store"});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    o = await response.json();
  } catch (error) {
    if (request === previewRequest) $("#sheet-body").textContent = `Could not load this outfit: ${error.message}`;
    return;
  }
  if (request !== previewRequest) return;
  $("#sheet-title").textContent = o.name;
  const tab = (m, label) => `<button data-mode="${m}" class="${mode === m ? "on" : ""}" aria-pressed="${mode === m}">${label}</button>`;
  $("#sheet-tabs").innerHTML = `<div class="seg">${tab("2d", "2D pattern")}${tab("3d", "3D garment")}</div>`;
  $("#sheet-tabs").querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    const nextMode = b.dataset.mode; await openPreview(id, nextMode);
    if (sheet.classList.contains("open")) $("#sheet-tabs").querySelector(`[data-mode="${nextMode}"]`)?.focus();
  }));
  sheet.classList.add("open");
  const body = $("#sheet-body");
  if (mode === "3d") {
    if (!o.preview) { body.innerHTML = '<p class="note">The 3D garment is not drawn yet — it is drawn the first time the garment is picked in the Fit tab.</p>'; return; }
    body.innerHTML = `<model-viewer src="/api/gallery/${encodeURIComponent(id)}/artifacts/${esc(o.preview)}?v=${encodeURIComponent(o.created_at || '')}" camera-controls touch-action="pan-y" alt="3D garment" auto-rotate></model-viewer>
      <p class="note">Drag to turn the garment, pinch or scroll to zoom.</p>`;
    return;
  }
  if (!o.pattern) { body.innerHTML = '<p class="note">The 2D pattern is not drawn yet — it is drawn when the garment is built.</p>'; return; }
  const sh = o.sheet || {};
  const cloths = sh.cloths || [];
  const layouts = cloths.map((c) => `<tr><td>${esc(c.piece)}</td><td>${esc(c.fabric)}</td><td>${Object.keys(c.finished_cm || {}).length} measured lines</td></tr>`).join("");
  const cutRows = cloths.map((c) => Object.entries(c.finished_cm || {}).map(([k, v]) =>
    `<tr><td>${esc(c.piece)}</td><td>${esc(k.replace(/_/g, " "))}</td><td>${esc(v)} cm</td></tr>`).join("")).join("");
  const size = sh.size || {};
  const sizeRows = ["chest", "waist", "hip"].map((k) => size[k + "_cm"]
    ? `<tr><td>${k}</td><td>${esc(size[k + "_cm"][0])} – ${esc(size[k + "_cm"][1])} cm</td></tr>` : "").join("");
  body.innerHTML = `
    <h3>2D Sewing Pattern Marker (100% Scale)</h3>
    <div class="marker"><img src="/api/gallery/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(o.pattern)}?v=${encodeURIComponent(o.created_at || '')}" alt="2D sewing pattern marker, scaled to fit the preview"></div>
    <p class="note">The on-screen preview is scaled to fit. Download the original and print at 100% for true-size pieces; check one square against a ruler before cutting.</p>
    <a class="pill-btn" href="/api/gallery/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(o.pattern)}" download>Download original pattern</a>
    <h3>Cut Piece Layouts</h3>
    <table><tr><th>Piece</th><th>Fabric</th><th>Measured</th></tr>${layouts || '<tr><td colspan="3">no piece list yet</td></tr>'}</table>
    <h3>Seam Allowances</h3>
    <p class="note">Seam and hem allowances are not calculated or drawn. The marker is an approximate draft, not a validated cutting pattern. Have a qualified patternmaker check construction, seam lengths and allowances before cutting.</p>
    <h3>Measurement Specs for Cutting</h3>
    <table><tr><th>Piece</th><th>Point</th><th>Finished size</th></tr>${cutRows || '<tr><td colspan="3">no measurements yet</td></tr>'}</table>
    <h3>Measurement Specs for Stitching</h3>
    <table><tr><th>Size</th><th>Body range</th></tr>
      <tr><td>Tier</td><td>${esc(size.label || size.tier || "")} (height ${esc(size.height_cm ?? "")} cm)</td></tr>${sizeRows}</table>
    <p class="note">These dimensions are estimates; verify them against the draft and intended construction before stitching.</p>`;
}
document.querySelectorAll("[data-preview]").forEach((b) => b.addEventListener("click", () => openPreview(b.dataset.preview, b.dataset.mode)));
"""


def _query_value(query: dict, key: str) -> str:
    return ((query.get(key) or [""])[0] or "").strip()


def _paged(rows: list[dict], page: int, per: int) -> tuple[list[dict], int]:
    pages = max(1, -(-len(rows) // per))
    page = min(max(1, page), pages)
    return rows[(page - 1) * per: page * per], page


def render_page(db, query: dict, embed: bool = False) -> str:
    """The outfit gallery page: filters, a page of garment cards, pagination, and the
    2D / 3D preview popup. `embed=1` (the Assets tab) drops the bar and keeps the grid."""
    esc = html_escape
    one = lambda k: _query_value(query, k)  # noqa: E731
    # Outfit assets shows actual generated items by default. The complete catalogue
    # remains available explicitly and is the default on the standalone gallery page.
    built_raw = one("built") or ("1" if embed else "all")
    rows = db.gallery(
        category=one("category") or None, gender=one("gender") or None,
        wave=int(one("wave")) if one("wave").isdigit() else None,
        built=None if built_raw == "all" else built_raw not in ("0", "false"),
        q=one("q") or None)
    per = int(one("per")) if one("per").isdigit() and 1 <= int(one("per")) <= 60 else PAGE_SIZE
    try:
        page_no = int(one("page") or 1)
    except ValueError:
        page_no = 1
    shown, page_no = _paged(rows, page_no, per)
    pages = max(1, -(-len(rows) // per))

    def href(**changes) -> str:
        keep = {k: one(k) for k in ("category", "gender", "wave", "q", "built") if one(k)}
        if embed:
            keep["embed"] = "1"
        keep["per"] = str(per)
        keep["page"] = str(page_no)
        keep.update({k: str(v) for k, v in changes.items()})
        from urllib.parse import urlencode
        return "?" + urlencode(keep)

    cards = []
    for r in shown:
        oid = esc(str(r["outfit_id"]))
        picture = (f'<img alt="{esc(r["name"])}" loading="lazy" '
                   f'src="/api/gallery/{oid}/artifacts/{esc(str(r["thumbnail"]))}?v={esc(str(r.get("created_at") or ""))}">'
                   if r["built"] and r["thumbnail"] else
                   f'<span>{esc(r["category"] or "garment")}<br><small>picture drawn on first pick</small></span>')
        status = ('<span class="tag">built</span>' if r["built"]
                  else '<span class="tag dim">not built yet</span>')
        if r["built"] and r.get("status") == "needs_review":
            status = '<span class="tag warn">needs review</span>'
        cards.append(
            f'<article class="card"><div class="thumb">{picture}</div><div class="body">'
            f'<h2>{esc(r["name"])}</h2>'
            f'<div class="meta">{esc(r["category"])} · {esc(r["sex"])} · {esc(str(r["age_group"]).replace("_", " "))}</div>'
            f'<div class="tags">{status}<span class="tag dim">wave {esc(r["simulation_wave"])}</span>'
            f'<span class="tag dim">{esc(r["default_fabric"])}</span></div>'
            f'<div class="actions"><button data-preview="{oid}" data-mode="2d"'
            + ('' if r["built"] and r["pattern"] else ' disabled title="2D pattern not generated"')
            + f'>2D</button><button data-preview="{oid}" data-mode="3d"'
            + ('' if r["built"] and r["preview"] else ' disabled title="3D model not generated"')
            + '>3D</button></div>'
            "</div></article>")
    empty = ('No generated outfits match these filters. Choose “All catalogue outfits” to browse designs.'
             if built_raw not in ('all', '0', 'false') else 'No garment matches these filters.')
    grid = "".join(cards) or f'<div class="empty">{empty}</div>'
    filters = (f'<label>Category<input name="category" value="{esc(one("category"))}" placeholder="All categories"></label>'
               f'<label>Search<input type="search" name="q" value="{esc(one("q"))}" placeholder="Find an outfit"></label>')
    if one("gender"):
        filters += f'<input type="hidden" name="gender" value="{esc(one("gender"))}">'
    filters += (f'<label>wave <input name="wave" value="{esc(one("wave"))}" size="3"></label>'
                f'<label>Outfits <select name="built"><option value="1"{" selected" if built_raw == "1" else ""}>Generated assets</option>'
                f'<option value="all"{" selected" if built_raw == "all" else ""}>All catalogue outfits</option>'
                f'<option value="0"{" selected" if built_raw in ("0", "false") else ""}>Not generated</option>'
                "</select></label>")
    pager = ""
    if pages > 1:
        prev = (f'<a class="pill-btn" href="{href(page=page_no - 1)}">‹ Previous</a>'
                if page_no > 1 else "")
        nxt = (f'<a class="pill-btn" href="{href(page=page_no + 1)}">Next ›</a>'
               if page_no < pages else "")
        pager = (f'<nav class="pager">{prev}<span>page {page_no} of {pages}</span>{nxt}</nav>')
    head = "" if embed else (
        '<header class="glass-bar"><h1>FitMe AI — outfit gallery</h1>'
        f'<span class="count">{len(rows)} garments · {len([r for r in rows if r["built"]])} built</span>'
        f'<form class="filters" method="get">{filters}'
        f'<input type="hidden" name="per" value="{per}"><button>Filter</button></form></header>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FitMe AI — outfit gallery</title>
<script type="module" src="https://ajax.googleapis.com/ajax/libs/model-viewer/3.5.0/model-viewer.min.js"></script>
<style>{_GLASS_CSS}{'html,body{height:100%}body{overflow:hidden}main.embed{height:100vh;overflow-y:auto}' if embed else ''}</style>
</head><body>{head}
<main class="{'embed' if embed else ''}">
  <div class="gallery-heading"><div><h2>Explore outfits</h2><p>Generated outfits appear here. Use the filter to browse all catalogue designs.</p></div><span class="gallery-count">{len(rows)} outfits</span></div>
  {'<form class="filters" method="get" aria-label="Filter outfits">' + filters + f'<input type="hidden" name="embed" value="1"><input type="hidden" name="per" value="{per}"><button>Apply filters</button></form>' if embed else ''}
  <section class="grid" aria-label="Outfit catalogue">{grid}</section>
  {pager}
</main>
<div id="sheet" class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title" aria-hidden="true">
  <div class="sheet-card">
    <div class="sheet-head"><h2 id="sheet-title">garment</h2><div id="sheet-tabs"></div>
      <button id="sheet-close">Close</button></div>
    <div id="sheet-body"></div>
  </div>
</div>
<script>{_GLASS_JS}</script>
</body></html>"""


def html_escape(value) -> str:
    import html

    return html.escape(str(value), quote=True)
