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


def collect_outputs(db: Database, jobs_root: Path) -> list[dict]:
    """Every output ever produced, newest first — avatars, fitted outfits, ramp-walk
    videos and built outfits (including the ones inside job subfolders), across ALL
    jobs with no hundred-job cap. An output disappears only when its file is deleted."""
    jobs_root = Path(jobs_root)
    rows: list[dict] = []
    for job in db.jobs(limit=None):
        folder = Path(job["folder"]) if job.get("folder") else jobs_root / str(job["job_id"])
        if not folder.is_dir():
            continue
        base = {"job_id": job["job_id"], "job_status": job.get("status"),
                "created_at": job.get("created_at")}
        for name, kind, label in OUTPUT_KINDS:
            f = folder / name
            if f.is_file():
                rows.append(base | {"kind": kind, "label": label, "file": name,
                                    "size": f.stat().st_size})
        # built outfits one folder down (photo builds, Output 4)
        for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
            glb = sub / "outfit.glb"
            if not (glb.is_file() and (sub / "outfit.json").is_file()):
                continue
            try:
                o = json.loads((sub / "outfit.json").read_text())
            except Exception:
                o = {}
            thumb = next((t.name for t in (sorted(sub.glob("look*.jpg"))
                                              + sorted(sub.glob("thumbnail.jpg")))), None)
            rows.append(base | {"kind": "outfit",
                                "label": f"Built outfit — {o.get('name', sub.name)} (Output 4)",
                                "file": f"{sub.name}/outfit.glb", "size": glb.stat().st_size,
                                "outfit_id": o.get("outfit_id"), "thumbnail":
                                    f"{sub.name}/{thumb}" if thumb else None})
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
@media (max-width: 600px) { .grid { grid-template-columns: repeat(2, 1fr); gap: 10px; } main { padding: 12px; } }
"""

_GLASS_JS = """
const $ = (s, r = document) => r.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const sheet = $("#sheet");
function closeSheet() { sheet.classList.remove("open"); $("#sheet-body").innerHTML = ""; }
$("#sheet-close").addEventListener("click", closeSheet);
sheet.addEventListener("click", (e) => { if (e.target === sheet) closeSheet(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });
async function openPreview(id, mode) {
  const o = await (await fetch(`/api/gallery/${encodeURIComponent(id)}`)).json();
  $("#sheet-title").textContent = o.name;
  const tab = (m, label) => `<button data-mode="${m}" class="${mode === m ? "on" : ""}">${label}</button>`;
  $("#sheet-tabs").innerHTML = `<div class="seg">${tab("2d", "2D pattern")}${tab("3d", "3D garment")}</div>`;
  $("#sheet-tabs").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => openPreview(id, b.dataset.mode)));
  sheet.classList.add("open");
  const body = $("#sheet-body");
  if (mode === "3d") {
    if (!o.preview) { body.innerHTML = '<p class="note">The 3D garment is not drawn yet — it is drawn the first time the garment is picked in the Fit tab.</p>'; return; }
    body.innerHTML = `<model-viewer src="/api/gallery/${encodeURIComponent(id)}/artifacts/${esc(o.preview)}" camera-controls touch-action="pan-y" alt="3D garment" auto-rotate></model-viewer>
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
    <div class="marker"><img src="/api/gallery/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(o.pattern)}" alt="2D sewing pattern marker, scaled to fit the preview"></div>
    <p class="note">The on-screen preview is scaled to fit. Download the original and print at 100% for true-size pieces; check one square against a ruler before cutting.</p>
    <a class="pill-btn" href="/api/gallery/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(o.pattern)}" download>Download original pattern</a>
    <h3>Cut Piece Layouts</h3>
    <table><tr><th>Piece</th><th>Fabric</th><th>Measured</th></tr>${layouts || '<tr><td colspan="3">no piece list yet</td></tr>'}</table>
    <h3>Seam Allowances</h3>
    <table><tr><th>Seam</th><th>Allowance</th></tr>
      <tr><td>Side, shoulder and sleeve seams</td><td>1.0 cm</td></tr>
      <tr><td>Hems</td><td>3.0 cm</td></tr>
      <tr><td>Neck and armhole edges</td><td>0.8 cm</td></tr></table>
    <p class="note">Studio standard, added to every edge when the fabric is cut. The drawn outline is the finished shape.</p>
    <h3>Measurement Specs for Cutting</h3>
    <table><tr><th>Piece</th><th>Point</th><th>Finished size</th></tr>${cutRows || '<tr><td colspan="3">no measurements yet</td></tr>'}</table>
    <h3>Measurement Specs for Stitching</h3>
    <table><tr><th>Size</th><th>Body range</th></tr>
      <tr><td>Tier</td><td>${esc(size.label || size.tier || "")} (height ${esc(size.height_cm ?? "")} cm)</td></tr>${sizeRows}</table>
    <p class="note">Stitch to these finished sizes. Sew the seams with a 1.0 cm allowance and press each seam before the next is joined.</p>`;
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
    built_raw = one("built")
    rows = db.gallery(
        category=one("category") or None, gender=one("gender") or None,
        wave=int(one("wave")) if one("wave").isdigit() else None,
        built=None if built_raw == "" else built_raw not in ("0", "false"),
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
        keep["per"] = str(per)
        keep["page"] = str(page_no)
        keep.update({k: str(v) for k, v in changes.items()})
        from urllib.parse import urlencode
        return "?" + urlencode(keep)

    cards = []
    for r in shown:
        oid = esc(str(r["outfit_id"]))
        picture = (f'<img alt="{esc(r["name"])}" loading="lazy" '
                   f'src="/api/gallery/{oid}/artifacts/{esc(str(r["thumbnail"]))}">'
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
            f'<div class="actions"><button data-preview="{oid}" data-mode="2d">2D</button>'
            f'<button data-preview="{oid}" data-mode="3d">3D</button></div>'
            "</div></article>")
    grid = "".join(cards) or '<div class="empty">No garment matches these filters.</div>'
    filters = "".join(
        f'<label>{k} <input name="{k}" value="{esc(one(k))}"></label>' for k in ("category", "q"))
    filters += (f'<label>wave <input name="wave" value="{esc(one("wave"))}" size="3"></label>'
                f'<label>built <select name="built"><option value="">any</option>'
                f'<option value="1"{" selected" if built_raw not in ("", "0", "false") else ""}>built</option>'
                f'<option value="0"{" selected" if built_raw == "0" else ""}>not built</option>'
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
  {'<form class="filters" method="get" style="margin-bottom:12px">' + filters + f'<input type="hidden" name="per" value="{per}"><button>Filter</button><span class="count">{len(rows)} garments</span></form>' if embed else ''}
  <section class="grid">{grid}</section>
  {pager}
</main>
<div id="sheet" class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title">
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
