"""Mark up a copy of the deck with the measured issues: boxes around the text or graphics at fault.

Usage:
    python scripts/annotate.py OUTPUT_DIR [--rubric CONTEXT.md] [--dest DIR] [--png]

Run after the measuring scripts (any that ran are used). Writes DECK-marked.pdf, by default next
to the reviewed file (--dest to change), with one page per slide so page numbers match the deck:
- Each shown slide with a finding gets numbered boxes around the places at fault, colored by
  level (red Level 1, orange Level 2, amber Level 3). The boxes are in a PDF layer, "Review
  marks", that viewers with a layers panel can hide; they are not annotations, so no pop-ups.
  Below the slide, a white strip lists the numbered places and the issues
  with no single place (e.g. colors that look alike), in black text: printed on the page, so it
  reads the same in every viewer and can be searched and read aloud.
- At the end, "Review notes": the same lists, slide by slide, each heading linked to its slide.
Also writes OUTPUT_DIR/marked.json (file, pages, items, note text). --png also renders the marked
pages to OUTPUT_DIR/marked/pNNN.png, for showing a page in chat.

Boxes: text too small (FS-1, FS-2) or too low in contrast (CT-1, CT-2) below Level 3; colliding,
cut-off, or overflowing text (LY-1); color-only emphasis below Level 3 (CO-2); pictures without
alt text (AC-1, .pptx only). No rewrites: the marks show where, not what to write.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

LEVEL_COLORS = {1: (200, 0, 0), 2: (230, 110, 0), 3: (215, 165, 0)}
MAX_BOXES = 30                    # numbered boxes per page; the rest are summarized
PNG_DPI = 110                     # --png previews
NOTE_SIZE = 1 / 38                # note text size, as a share of the slide height (14 pt at 540 pt)
NOTES_PAGE = (612, 792)          # posters: Review notes on US letter pages (D36)
NOTES_PAGE_SIZE = 11.0           # posters: note text size on those pages, pt
TEXT = (0, 0, 0)                # notes are black on white: 21:1
MEASURES = ("font_size", "contrast", "color", "readability", "layout", "accessibility")


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _page_of(u) -> int:
    return u[0] if isinstance(u, (list, tuple)) else u


def _short(t: str, n: int = 50) -> str:
    """At most n characters, cut at a word boundary."""
    t = re.sub(r"\s+", " ", t or "").strip()
    if len(t) <= n:
        return t
    cut = t[: n - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut[n // 2:] else cut).rstrip(" ,;:") + "…"


def _useful(q: str) -> bool:
    """A quote worth showing: at least 3 letters or digits ("a." and "b." aren't)."""
    return len(re.sub(r"[\W_]", "", q or "")) >= 3


def _merge_lines(spans: list[dict]) -> list[dict]:
    """Spans of the same level on one line, or on lines right below each other (a paragraph),
    become one box: the first span's text, the union of their boxes."""
    out: list[dict] = []
    for s in sorted(spans, key=lambda s: (s["bbox"][1], s["bbox"][0])):
        x0, y0, x1, y1 = s["bbox"]
        h = y1 - y0
        for o in out:
            ox0, oy0, ox1, oy1 = o["bbox"]
            same_col = min(x1, ox1) - max(x0, ox0) > -h          # overlapping or adjacent columns
            near = y0 - oy1 < 0.6 * h and oy0 - y1 < 0.6 * h     # same line or the next one
            if o["level"] == s["level"] and same_col and near:
                o["bbox"] = [min(x0, ox0), min(y0, oy0), max(x1, ox1), max(y1, oy1)]
                break
        else:
            out.append({**s, "bbox": list(s["bbox"])})
    return out


def figure_frames(out_dir: Path) -> dict[int, list[tuple]]:
    """Picture and chart frames (pt) by page: pictures from the PDF, charts and tables from the .pptx."""
    import pymupdf
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    text = _read(out_dir / "text.json") or {}
    frames: dict[int, list] = defaultdict(list)
    doc = pymupdf.open(out_dir / manifest["pdf"])
    for k, page in enumerate(doc, 1):
        area = page.rect.width * page.rect.height
        for info in page.get_image_info():
            r = pymupdf.Rect(info["bbox"]) & page.rect
            if 0.002 * area < r.width * r.height < 0.9 * area:  # not icons, not full-page backgrounds
                frames[k].append(tuple(r))
    for s in (text.get("pptx") or {}).get("slides", []):
        for sh in s.get("shapes", []):
            if sh.get("bbox") and (sh.get("chart") or sh.get("type") in ("CHART", "TABLE")):
                frames[s["index"]].append(tuple(sh["bbox"]))
    return frames


FIGURE_IDS = {"FS-1", "FS-2", "CT-1", "CT-2"}


def _group_figures(out_dir: Path, boxes: dict) -> None:
    """D20: small-text or low-contrast boxes inside one picture or chart become one box per figure."""
    try:
        frames = figure_frames(out_dir)
    except Exception:  # no PDF or text.json: leave the boxes as they are
        return
    for page, bs in boxes.items():
        for fr in sorted(frames.get(page, []), key=lambda f: (f[2] - f[0]) * (f[3] - f[1])):
            def inside(b):
                cx, cy = (b["bbox"][0] + b["bbox"][2]) / 2, (b["bbox"][1] + b["bbox"][3]) / 2
                return fr[0] <= cx <= fr[2] and fr[1] <= cy <= fr[3]
            for iid in sorted({b["id"] for b in bs if b["id"] in FIGURE_IDS}):
                hit = [b for b in bs if b["id"] == iid and inside(b) and not b.get("figure")]
                if len(hit) < 2:
                    continue
                quotes = list(dict.fromkeys(b["quote"] for b in hit if _useful(b["quote"])))
                quotes = quotes or list(dict.fromkeys(b["quote"] for b in hit))
                what = "small text" if iid.startswith("FS") else "low contrast"
                merged = {"bbox": list(fr), "level": min(b["level"] for b in hit), "id": iid, "figure": True,
                          "what": f"{what} in a picture or chart, {len(hit)} places, for example",
                          "quote": "\", \"".join(_short(q, 25) for q in quotes[:3])}
                bs[:] = [b for b in bs if b not in hit] + [merged]


def collect(out_dir: Path) -> tuple[dict, dict]:
    """(boxes, notes) by page. A box: {bbox (pt), level, id, text}. A note: {id, level, text}."""
    res = {m: _read(out_dir / f"{m}.json") for m in MEASURES}
    boxes: dict[int, list] = defaultdict(list)
    notes: dict[int, list] = defaultdict(list)

    for m, ids in (("font_size", {"body": "FS-1", "supporting": "FS-2"}),
                   ("contrast", {"body": "CT-1", "supporting": "CT-2"})):
        r = res[m] or {}
        for role, iid in ids.items():
            # Box what pulls the item down: spans below the level the deck reaches, and Level 1.
            # (In a 24 pt deck most body text is Level 2; boxing all of it would hide the rest.)
            deck = (r.get("items", {}).get(iid) or {}).get("level") or 4
            for u in r.get("units", []):
                if u.get("hidden"):
                    continue
                spans = [s for s in (u.get(role) or {}).get("low", []) if s["level"] < deck or s["level"] == 1]
                what = "small text" if m == "font_size" else "low contrast"
                if "footer" in u:  # repeated footer (D19): marked once, on its first slide
                    what += f" (same footer on {len(u['pages'])} slides)"
                for s in _merge_lines(spans):
                    boxes[u["page"]].append({"bbox": s["bbox"], "level": s["level"], "id": iid,
                                             "what": what, "quote": _short(s["text"], 40)})
    for u in (res["layout"] or {}).get("units", []):
        if u.get("hidden"):
            continue
        for c in (u.get("LY-1") or {}).get("collisions", []):
            if not c.get("bbox"):
                continue
            what = {"overlap": "text overlaps other text", "edge": "text cut off at the edge",
                    "overflow": "text runs outside its box"}[c["type"]]
            t = c["text"][0] if isinstance(c["text"], list) else c["text"]
            boxes[u["page"]].append({"bbox": c["bbox"], "level": 1, "id": "LY-1",
                                     "what": what, "quote": _short(t, 40)})
    for u in (res["color"] or {}).get("units", []):
        if u.get("hidden"):
            continue
        for s in (u.get("CO-2") or {}).get("spans", []):
            if s.get("bbox") and s["level"] <= 2:
                boxes[u["page"]].append({"bbox": s["bbox"], "level": s["level"], "id": "CO-2",
                                         "what": "emphasis by color alone", "quote": _short(s["text"], 40)})
    ac1 = (((res["accessibility"] or {}).get("items") or {}).get("AC-1") or {}).get("level") or 2
    for u in (res["accessibility"] or {}).get("units", []):
        if u.get("hidden"):
            continue
        for im in u.get("images", []):
            if im["status"] in ("missing", "auto") and im.get("bbox"):
                boxes[u["page"]].append({"bbox": im["bbox"], "level": ac1 if im["status"] == "missing" else 3,
                                         "id": "AC-1", "what": "no alt text" if im["status"] == "missing"
                                         else "alt text may be auto-generated", "quote": ""})

    _group_figures(out_dir, boxes)

    # page notes: every finding's pages, with per-page details where the measure has them
    unit_by = {m: _units_by_page((r or {}).get("units", [])) for m, r in res.items()}
    boxed = {(p, b["id"]) for p, bs in boxes.items() for b in bs}
    for m, r in res.items():
        for f in (r or {}).get("findings", []):
            for page in sorted({_page_of(x) for x in f.get("units", [])}):
                if (page, f["id"]) in boxed:
                    continue
                u = unit_by[m].get(page, {})
                text = _detail(f["id"], u, page, r)
                deck_level = ((r.get("items") or {}).get(f["id"]) or {}).get("level") or f["level"]
                if text:  # D23: a slide note only when there is something specific to say about the slide
                    notes[page].append({"id": f["id"], "level": deck_level, "text": text})
    # D22: judged items (judgments.json), on the slides each judgment names
    for it in (_read(out_dir / "judgments.json") or {}).get("items", []):
        for page in sorted(set(it.get("pages") or [])):
            text = it.get("headline", "") + (f" {it['details']}" if it.get("details") else "")
            notes[page].append({"id": it["id"], "level": it["level"], "text": _short(text, 300), "judged": True})
    return boxes, notes


def _units_by_page(units: list[dict]) -> dict:
    """One unit per page for page notes. Posters have a unit per text block: for each role, keep the
    block with the lowest level, so a poster's notes name its worst text."""
    out: dict = {}
    for u in units:
        if "footer" in u:
            continue
        if "block" not in u:
            out[u["page"]] = u
            continue
        agg = out.setdefault(u["page"], {"page": u["page"]})
        for role in ("body", "supporting"):
            if role in u and (role not in agg or u[role]["level"] < agg[role]["level"]):
                agg[role] = u[role]
    return out


def _pt(v: float) -> str:
    return f"{round(v * 2) / 2:g} pt"


def _detail(iid: str, u: dict, page: int | None = None, res: dict | None = None) -> str:
    """What is specific to this slide for a finding; "" if nothing (then no slide note, D23)."""
    role = {"FS-1": "body", "FS-2": "supporting", "CT-1": "body", "CT-2": "supporting"}.get(iid)
    hints = (res or {}).get("hints") or {}
    if iid == "RD-1":
        words = [a["word"] for a in hints.get("above_target", []) if page in a.get("pages", [])][:5]
        return f"rare words here: {', '.join(words)}" if words else ""
    if iid == "RD-3":
        acr = [a for a in hints.get("acronyms", [])
               if (not a.get("defined") and a.get("first_page") == page) or (a.get("late") and a.get("first_page") == page)]
        return ("first used here without being spelled out: " + ", ".join(a["acronym"] for a in acr)) if acr else ""
    if iid == "AC-2":
        return "no slide title a screen reader can find"
    if iid == "AC-3":
        return "a screen reader reads something else before the title"
    if role and u.get(role):
        r = u[role]
        if "smallest" in r:
            s = r["smallest"]
            colored = ", colored, so rated as if about 30% smaller" if s.get("colored") else ""
            return f"smallest is {_pt(s['size_pt'])} (Level {s['level']}{colored}): \"{_short(s['text'], 40)}\""
        if "worst" in r:
            s = r["worst"]
            return f"lowest contrast {s['ratio']:.1f}:1 (Level {s['level']}): \"{_short(s['text'], 40)}\""
    if iid == "CO-1" and u.get("CO-1", {}).get("pairs"):
        p = u["CO-1"]["pairs"][0]
        names = f" (series {p['names'][0]!r} and {p['names'][1]!r})" if p.get("names") else ""
        return f"{p['colors'][0]} and {p['colors'][1]}{names} look alike ({', '.join(p['types'][:2])})"
    if iid == "LY-2" and "LY-2" in u:
        return f"title is {u['LY-2']['ratio']:.2f}x the body text"
    if iid == "LY-4" and "LY-4" in u:
        return "title differs from other slides with this layout: " + ", ".join(u["LY-4"]["differs"])
    if iid == "LY-5" and "LY-5" in u:
        return f"bullet text is {_pt(u['LY-5']['size_pt'])}, smaller than on most slides"
    if iid == "RD-2" and u.get("longest_sentence"):
        return f"{u['longest_sentence']}-word sentence: \"{_short(u.get('longest_text', ''), 45)}\""
    return ""


def _places(boxes: list) -> list[dict]:
    """One numbered place per spot: marks on the same spot share a number. Worst first."""
    places: list[dict] = []
    for b in sorted(boxes, key=lambda b: (b["level"], b["bbox"][1], b["bbox"][0])):
        for p in places:
            if all(abs(p["bbox"][k] - b["bbox"][k]) < 2 for k in range(4)):
                p["marks"].append(b)
                p["level"] = min(p["level"], b["level"])
                break
        else:
            places.append({"bbox": b["bbox"], "level": b["level"], "marks": [b]})
    return places


def _place_text(n: int, p: dict) -> str:
    ids = sorted({m["id"] for m in p["marks"]})
    by_quote: dict = {}
    for m in p["marks"]:
        by_quote.setdefault(m["quote"], []).append(m["what"])
    what = "; ".join(", ".join(dict.fromkeys(ws)) + (f": \"{q}\"" if q else "") for q, ws in by_quote.items())
    return f"{n}. {', '.join(ids)} (Level {p['level']}): {what}"


def _note_lines(notes: list, names: dict) -> list[str]:
    out, seen = [], set()
    for nt in sorted(notes, key=lambda x: (x["level"], x["id"])):
        if nt["id"] not in seen:
            seen.add(nt["id"])
            out.append(f"- {nt['id']} {names.get(nt['id'], '')} (Level {nt['level']} for the deck)"
                       + (f": {nt['text']}" if nt["text"] else ""))
    return out


def _plain(t: str) -> str:
    """Characters the built-in PDF font can't show, replaced."""
    for k, v in {"‘": "'", "’": "'", "“": '"', "”": '"', "′": "'", "″": '"', "≥": ">=", "≤": "<=", "×": "x", "→": "->", "−": "-"}.items():
        t = t.replace(k, v)
    t = t.replace("…", "...")
    return "".join(c for c in t if ord(c) < 0x2500)  # bullets, emoji: dropped


def _wrap(text: str, size: float, width: float, font: str = "helv") -> list[str]:
    import pymupdf
    out, cur = [], ""
    for w in _plain(text).split(" "):
        trial = f"{cur} {w}" if cur else w
        if cur and pymupdf.get_text_length(trial, fontname=font, fontsize=size) > width:
            out.append(cur)
            cur = "    " + w
        else:
            cur = trial
    return out + [cur]


def page_lines(boxes: list, notes: list, names: dict,
               whole: str = "deck") -> tuple[list[dict], list[tuple[int, str]]]:
    """(places shown as numbered boxes, note lines as (level, text)): numbered places, then page-wide."""
    places = _places(boxes)
    shown, extra = places[:MAX_BOXES], places[MAX_BOXES:]
    lines = [(p["level"], _place_text(n, p)) for n, p in enumerate(shown, 1)]
    if extra:
        lines.append((min(p["level"] for p in extra), f"...and {len(extra)} more places: " + "; ".join(
            _place_text(k, p) for k, p in enumerate(extra, len(shown) + 1))))
    seen = set()
    for nt in sorted(notes, key=lambda x: (x["level"], x["id"])):
        if nt["id"] not in seen:
            seen.add(nt["id"])
            kind = f"judged, for the {whole}" if nt.get("judged") else f"for the {whole}"
            lines.append((nt["level"], f"- {nt['id']} {names.get(nt['id'], '')} (Level {nt['level']} {kind})"
                                       + (f": {nt['text']}" if nt["text"] else "")))
    return shown, lines


def draw_boxes(page, shown: list, H: float, layer: int) -> None:
    """Numbered boxes on the slide area of `page`, drawn as page content in the optional-content
    layer `layer` ("Review marks"): no annotations, so no viewer pop-ups; the layer can be hidden."""
    import pymupdf
    W = page.rect.width
    lw = max(1.5, H / 300)
    fsize = max(7.0, H / 45)
    tags: list[tuple] = []
    for n, p in enumerate(shown, 1):
        col = tuple(c / 255 for c in LEVEL_COLORS.get(p["level"], LEVEL_COLORS[3]))
        x0, y0, x1, y1 = p["bbox"]
        r = pymupdf.Rect(max(0, x0 - lw), max(0, y0 - lw), min(W, x1 + lw), min(H, y1 + lw))
        page.draw_rect(r, color=col, width=lw, oc=layer)
        tw = pymupdf.get_text_length(str(n), fontname="hebo", fontsize=fsize) + 0.8 * fsize
        th = fsize * 1.4
        # The number goes left of the box's top corner (text above the box stays readable); above
        # the box only if there is no room on the left.
        bx, by = (r.x0 - tw - lw, r.y0) if r.x0 - tw - lw >= 0 else (r.x0, max(0, r.y0 - th))
        while any(bx < t[2] and bx + tw > t[0] and by < t[3] and by + th > t[1] for t in tags):
            by += th + lw  # don't hide another place's number
        tags.append((bx, by, bx + tw, by + th))
        page.draw_rect((bx, by, bx + tw, by + th), color=None, fill=col, oc=layer)
        page.insert_text((bx + 0.4 * fsize, by + 1.05 * fsize), str(n), fontname="hebo", fontsize=fsize,
                         color=(1, 1, 1), oc=layer)


def _write_lines(page, x: float, y: float, width: float, size: float, lines: list[tuple[int, str]]) -> float:
    """Note lines in black, each after a small square in its level's color; returns the next y."""
    lh = size * 1.35
    for level, text in lines:
        col = tuple(c / 255 for c in LEVEL_COLORS.get(level, (90, 90, 90)))
        page.draw_rect((x, y - 0.75 * size, x + 0.6 * size, y - 0.15 * size), color=None, fill=col)
        for k, part in enumerate(_wrap(text, size, width - size)):
            page.insert_text((x + size, y), part, fontname="helv", fontsize=size, color=TEXT)
            y += lh
    return y


def _strip_height(lines: list[tuple[int, str]], size: float, width: float) -> float:
    n = sum(len(_wrap(t, size, width - size)) for _, t in lines)
    return size * 1.35 * (n + 1) + size * 1.2  # heading line + margins


def build_pdf(src, manifest: dict, boxes: dict, notes: dict, names: dict, title: str):
    """New PDF: every page in order (marked ones with a notes strip below), then Review notes."""
    import pymupdf
    out = pymupdf.open()
    layer = out.add_ocg("Review marks", on=True)
    summary = []
    for mp in manifest["pages"]:
        i = mp["index"]
        sp = src[i - 1]
        W, H = sp.rect.width, sp.rect.height
        if mp["hidden"] or not (boxes.get(i) or notes.get(i)):
            out.insert_pdf(src, from_page=i - 1, to_page=i - 1)
            continue
        whole = "poster" if manifest.get("kind_guess") == "poster" else "deck"
        shown, lines = page_lines(boxes.get(i, []), notes.get(i, []), names, whole)
        if manifest.get("kind_guess") == "poster":  # D33: posters keep their size; notes go at the end
            out.insert_pdf(src, from_page=i - 1, to_page=i - 1)
            draw_boxes(out[-1], shown, H, layer)
            summary.append({"page": i, "boxes": len(_places(boxes.get(i, []))), "lines": lines,
                            "items": sorted({b["id"] for b in boxes.get(i, [])} | {n["id"] for n in notes.get(i, [])})})
            continue
        size = max(9.0, H * NOTE_SIZE)
        margin = size * 1.2
        strip = _strip_height(lines, size, W - 2 * margin)
        page = out.new_page(width=W, height=H + strip)
        page.show_pdf_page(pymupdf.Rect(0, 0, W, H), src, i - 1)
        page.draw_rect((0, H, W, H + strip), color=None, fill=(1, 1, 1))
        page.draw_line((0, H), (W, H), color=(0.4, 0.4, 0.4), width=max(0.75, H / 600))
        y = H + margin + 0.4 * size
        page.insert_text((margin, y), f"Review notes for {_unit(manifest)} {i}", fontname="hebo",
                         fontsize=size, color=TEXT)
        _write_lines(page, margin, y + size * 1.35, W - 2 * margin, size, lines)
        draw_boxes(page, shown, H, layer)
        summary.append({"page": i, "boxes": len(_places(boxes.get(i, []))), "lines": lines,
                        "items": sorted({b["id"] for b in boxes.get(i, [])} | {n["id"] for n in notes.get(i, [])})})
    _summary_pages(out, summary, manifest, title, src[0].rect)
    return out, summary


def _unit(manifest: dict) -> str:
    return "slide" if manifest.get("kind_guess", "slides") == "slides" else "poster"


def _summary_pages(out, summary: list, manifest: dict, title: str, size_rect) -> None:
    """Review notes at the end, so page numbers above still match the deck's slide numbers."""
    import pymupdf
    if not summary:
        return
    if manifest.get("kind_guess") == "poster":  # D36: notes on letter-size pages, not poster-size ones
        W, H = NOTES_PAGE
        size = NOTES_PAGE_SIZE
    else:
        W, H = size_rect.width, size_rect.height  # the slide size, without a notes strip
        size = max(9.0, H * NOTE_SIZE)
    margin, lh = size * 2, size * 1.35
    page, y = None, 0.0

    def new_page():
        nonlocal page, y
        page = out.new_page(width=W, height=H)
        y = margin + size
        return page

    new_page()
    page.insert_text((margin, y), _plain(f"Review notes: {title}"), fontname="hebo", fontsize=size * 1.4, color=TEXT)
    y += lh * 1.6
    u = _unit(manifest)
    if len(manifest["pages"]) == 1:
        intro = f"Numbers in the notes refer to the numbered boxes on the {u}. The heading links to it."
    else:
        intro = (f"{len(summary)} {u}{'s have' if len(summary) != 1 else ' has'} issues. The pages before "
                 f"these notes are the {u}s, in order, so page numbers match {u} numbers. Numbers in the "
                 f"notes refer to the numbered boxes on each {u}. Each heading links to its {u}.")
    for line in _wrap(intro, size, W - 2 * margin):
        page.insert_text((margin, y), line, fontname="helv", fontsize=size, color=TEXT)
        y += lh
    y += lh * 0.5
    for rec in summary:
        need = lh * (1 + sum(len(_wrap(t, size, W - 2 * margin - size)) for _, t in rec["lines"]))
        if y + min(need, lh * 3) > H - margin:
            new_page()
        head = (f"{_unit(manifest).capitalize()} {rec['page']}" if len(manifest["pages"]) > 1
                else f"The {_unit(manifest)}")
        page.insert_text((margin, y), head, fontname="hebo", fontsize=size, color=(0, 0.2, 0.6))
        hw = pymupdf.get_text_length(head, fontname="hebo", fontsize=size)
        page.insert_link({"kind": pymupdf.LINK_GOTO, "page": rec["page"] - 1,
                          "from": pymupdf.Rect(margin, y - size, margin + hw, y + 0.3 * size)})
        y += lh
        for level, text in rec["lines"]:
            parts = _wrap(text, size, W - 2 * margin - size)
            if y + lh * len(parts) > H - margin:
                new_page()
            y = _write_lines(page, margin, y, W - 2 * margin, size, [(level, text)])
        y += lh * 0.4


def annotate(out_dir: Path, extra_rubrics: list[Path] = (), png: bool = False, dest: Path | None = None) -> Path:
    """Write DECK-marked.pdf to `dest` (default: OUTPUT_DIR) and OUTPUT_DIR/marked.json."""
    import pymupdf
    import scorecard
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    _, items = scorecard.load_rubric(extra_rubrics)
    names = {iid: it["name"] for iid, it in items.items()}
    boxes, notes = collect(out_dir)
    if scorecard.single_page(manifest):
        for nts in notes.values():
            for nt in nts:
                nt["text"] = scorecard.drop_page_refs(nt["text"])
    src = pymupdf.open(out_dir / manifest["pdf"])
    stem = Path(manifest["source"]).stem
    doc, summary = build_pdf(src, manifest, boxes, notes, names, Path(manifest["source"]).name)
    dest = Path(dest) if dest else out_dir
    dest.mkdir(parents=True, exist_ok=True)
    pdf_path = dest / f"{stem}-marked.pdf"
    replaced = pdf_path.exists()
    views = out_dir / "marked"
    for old in views.glob("*.png") if views.exists() else []:
        old.unlink()
    index = []
    for rec in summary:
        r = {"page": rec["page"], "boxes": rec["boxes"], "items": rec["items"],
             "notes": [_plain(t) for _, t in rec["lines"]]}
        if png:
            views.mkdir(exist_ok=True)
            doc[rec["page"] - 1].get_pixmap(dpi=PNG_DPI, annots=True).save(views / f"p{rec['page']:03d}.png")
            r["image"] = f"marked/p{rec['page']:03d}.png"
        index.append(r)
    doc.save(pdf_path, garbage=3, deflate=True)
    out = out_dir / "marked.json"
    out.write_text(json.dumps({"pdf": pdf_path.name, "path": str(pdf_path.resolve()), "replaced": replaced,
                               "pages": index},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--rubric", type=Path, action="append", default=[], help="context rubric(s), for item names")
    ap.add_argument("--dest", type=Path, help="folder for DECK-marked.pdf (default: next to the reviewed file)")
    ap.add_argument("--png", action="store_true", help="also render the marked pages to marked/pNNN.png")
    a = ap.parse_args(argv)
    try:
        manifest = json.loads((a.out_dir / "manifest.json").read_text(encoding="utf-8"))
        path = annotate(a.out_dir, a.rubric, a.png, a.dest or Path(manifest["source"]).parent)
    except (KeyError, FileNotFoundError, PermissionError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res = json.loads(path.read_text(encoding="utf-8"))
    n = len(res["pages"])
    unit = ("slide" if manifest.get("kind_guess", "slides") == "slides" else "page") + ("s" if n != 1 else "")
    print(f"Marked copy: {res['path']} ({n} {unit} marked)"
          + (" - replaced the previous marked copy" if res.get("replaced") else ""))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows consoles and pipes default to cp1252
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
