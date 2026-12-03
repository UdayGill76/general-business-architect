import base64
import re
import hashlib
import html
import json
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Optional

from app.cards.render import FONT_DIR
from app.compliance.models import FormSpec
from app.config import settings
from app.documents.forms import _resolve
from app.pii.vault import resolve_path

FORMS_DIR = Path(__file__).resolve().parents[1] / "compliance" / "forms"
INK = "#14246b"
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
BASE_SIZE = 10.5
MIN_SIZE = 5.5


class OfficialFormError(Exception):
    pass


@lru_cache(maxsize=1)
def overlays() -> dict:
    return json.loads((FORMS_DIR / "overlays.json").read_text(encoding="utf-8"))


def cache_path(form_id: str) -> Path:
    return resolve_path(settings.official_forms_dir) / f"{form_id.replace('.', '_')}.pdf"


def _download(url: str) -> bytes:
    import httpx

    response = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "GBA-form-fetch"})
    response.raise_for_status()
    return response.content


def official_pdf(spec: FormSpec, fetch=_download) -> bytes:
    mapping = overlays().get(spec.id)
    if mapping is None:
        raise OfficialFormError(f"GBA has not mapped {spec.id} onto the official PDF yet.")
    path = cache_path(spec.id)
    if path.exists():
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() == mapping["sha256"]:
            return data
    try:
        data = fetch(spec.url)
    except Exception as exc:
        raise OfficialFormError(f"The official form could not be downloaded ({exc.__class__.__name__}).") from exc
    if hashlib.sha256(data).hexdigest() != mapping["sha256"]:
        raise OfficialFormError(
            "The official form has changed since GBA mapped it on "
            f"{mapping['mapped_on']}; re-verify the layout before filling it automatically."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def _value(source: str, role: Optional[tuple[str, str]], profile: dict, context: dict) -> Optional[str]:
    from datetime import date

    if role:
        source = source.replace("{self}", role[0]).replace("{spouse}", role[1])
    kind, _, rest = source.partition(":")
    if kind == "derived":
        name, _, path = rest.partition(":")
        if name in ("upper", "day_ordinal", "month", "year"):
            raw = profile.get(path)
            if not raw:
                return None
            if name == "upper":
                return raw.upper()
            d = date.fromisoformat(raw)
            if name == "day_ordinal":
                suffix = "th" if 11 <= d.day % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
                return f"{d.day}{suffix}"
            if name == "month":
                return d.strftime("%B")
            return str(d.year)
    value, _ = _resolve(source, profile, context)
    return ISO_DATE.sub(lambda m: f"{m.group(3)}-{m.group(2)}-{m.group(1)}", value) if value else value


def _font_face() -> str:
    faces = []
    for subset in ("latin", "devanagari"):
        path = FONT_DIR / f"mukta-{subset}-400-normal.woff2"
        if path.exists():
            faces.append(f"@font-face{{font-family:'Mukta';src:url('{path.as_uri()}') format('woff2');}}")
    return "".join(faces)


FIT_SCRIPT = """
(() => {
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  const width = (text, size) => { ctx.font = `${size}pt Mukta, 'Nirmala UI', sans-serif`; return ctx.measureText(text).width * 0.75; };
  for (const group of document.querySelectorAll('[data-field]')) {
    const words = group.dataset.text.split(/\\s+/).filter(Boolean);
    const boxes = [...group.querySelectorAll('.box')];
    const caps = boxes.map((b) => parseFloat(b.dataset.width));
    let size = parseFloat(group.dataset.size);
    let placed = null;
    while (size >= parseFloat(group.dataset.min)) {
      const lines = boxes.map(() => []);
      let i = 0;
      let ok = true;
      for (const word of words) {
        while (i < boxes.length && width([...lines[i], word].join(' '), size) > caps[i]) {
          if (lines[i].length === 0) { ok = false; break; }
          i += 1;
        }
        if (!ok || i >= boxes.length) { ok = false; break; }
        lines[i].push(word);
      }
      if (ok) { placed = lines; break; }
      size -= 0.25;
    }
    if (!placed) { placed = boxes.map((_, k) => (k === 0 ? words : [])); size = parseFloat(group.dataset.min); }
    boxes.forEach((b, k) => { b.textContent = placed[k].join(' '); b.style.fontSize = size + 'pt'; });
  }
})();
"""


def _box_html(rotate: bool, x0: float, a: float, b: float, size: float, lift: float = 0.0) -> str:
    if rotate:
        x, y_start, y_end = x0, a, b
        length = y_start - y_end
        return (f'<div class="box rot" data-width="{length}" style="left:{x}pt;top:{y_start}pt;width:{length}pt;'
                f'height:{size * 1.3}pt"></div>')
    left, right, baseline = x0, a, b
    top = baseline - size * 1.08 - lift
    return f'<div class="box" data-width="{right - left}" style="left:{left}pt;top:{top}pt;width:{right - left}pt"></div>'


def overlay_html(spec: FormSpec, profile: dict, context: dict, role: Optional[tuple[str, str]], background: bool) -> str:
    mapping = overlays()[spec.id]
    rotate = mapping.get("rotate") == "up"
    pages_html = []
    for page_no, (w, h) in enumerate(mapping["pages"]):
        parts = []
        if background:
            png = FORMS_DIR / f"{spec.id.replace('.', '_')}_p{page_no}.png"
            data = base64.b64encode(png.read_bytes()).decode()
            parts.append(f'<img class="bg" src="data:image/png;base64,{data}">')
        for field in mapping["fields"]:
            if field["page"] != page_no:
                continue
            value = _value(field["source"], role, profile, context)
            if not value:
                continue
            boxes = "".join(_box_html(rotate, *box, BASE_SIZE, mapping.get("raise", 0.0)) for box in field["boxes"])
            parts.append(f'<div data-field data-size="{BASE_SIZE}" data-min="{MIN_SIZE}" '
                         f'data-text="{html.escape(value)}">{boxes}</div>')
            if field.get("strike"):
                x, ys, ye = field["strike"]
                parts.append(f'<div class="strike" style="left:{x + 6}pt;top:{ye}pt;height:{ys - ye}pt"></div>')
        for mark in mapping.get("marks", []):
            if mark["page"] != page_no:
                continue
            value = _value(mark["source"], role, profile, context)
            option = mark["options"].get(value or "")
            if option is None and value in ("widow", "widower"):
                option = next((v for k, v in mark["options"].items() if k in ("widow", "widower")), None)
            if option:
                x, ys, ye = option
                parts.append(f'<div class="mark" style="left:{x - 1.5}pt;top:{ye - 2}pt;width:15pt;height:{ys - ye + 4}pt"></div>')
        pages_html.append(f'<section class="page" style="width:{w}pt;height:{h}pt">{"".join(parts)}</section>')
    w, h = mapping["pages"][0]
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"{_font_face()}@page{{size:{w}pt {h}pt;margin:0}}*{{margin:0;padding:0;box-sizing:border-box}}"
        "html,body{background:transparent}"
        ".page{position:relative;overflow:hidden;page-break-after:always;break-after:page}"
        ".bg{position:absolute;inset:0;width:100%;height:100%}"
        f".box{{position:absolute;white-space:nowrap;overflow:visible;font-family:Mukta,'Nirmala UI',sans-serif;color:{INK};line-height:1.05}}"
        ".box.rot{transform-origin:0 0;transform:rotate(-90deg)}"
        f".mark{{position:absolute;border:1.2pt solid {INK};border-radius:8pt}}"
        f".strike{{position:absolute;width:1pt;background:{INK}}}"
        f"</style></head><body>{''.join(pages_html)}</body></html>"
    )


def fill_official(spec: FormSpec, profile: dict, context: dict, session, role: Optional[tuple[str, str]] = None,
                  fetch=_download) -> tuple[bytes, bytes]:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=BytesIO(official_pdf(spec, fetch)))
    mapping = overlays()[spec.id]
    w, h = mapping["pages"][0]
    viewport = (round(w * 96 / 72), round(h * 96 / 72))
    overlay_pdf = session.pdf(overlay_html(spec, profile, context, role, background=False), viewport, FIT_SCRIPT,
                              width=f"{w / 72}in", height=f"{h / 72}in", print_background=True, prefer_css_page_size=True)
    overlay = PdfReader(BytesIO(overlay_pdf))
    for index, page in enumerate(writer.pages):
        if index < len(overlay.pages):
            page.merge_page(overlay.pages[index])
    out = BytesIO()
    writer.write(out)
    thumbnail = session.png(overlay_html(spec, profile, context, role, background=True), viewport, 0.5, FIT_SCRIPT)
    return out.getvalue(), thumbnail
