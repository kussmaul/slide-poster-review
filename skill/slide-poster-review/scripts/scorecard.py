"""Combine measured and judged results into a scorecard.

Usage:
    python scripts/scorecard.py OUTPUT_DIR [--rubric CONTEXT.md ...]

Reads from OUTPUT_DIR:
    manifest.json      (render.py)      notices, page counts, hidden slides
    font_size.json     (font_size.py)   measured items FS-*
    contrast.json      (contrast.py)    measured items CT-*
    color.json         (color.py)       measured items CO-1, CO-2
    readability.json   (readability.py) measured items RD-1, RD-2, RD-3
    layout.json        (layout.py)      measured items LY-1 to LY-5
    accessibility.json (accessibility.py) measured items AC-1 to AC-3
    marked.json        (annotate.py)    marked-up PDF copy, if made (mentioned at the end)
    judgments.json     (the agent)      judged items, see below
Rubric: rubrics/default.md, then each --rubric file in order. A later file overrides fields of an
item with the same ID, adds new items, and overrides section weights by name. Weight 0 leaves an
item or section out entirely (not scored, not listed). Examples: rubrics/examples/.

judgments.json:
    {"key_ideas": ["...", ...],                      # inferred; [] if unclear
     "items": [{"id": "CN-1", "level": 3, "confidence": "high|medium|low",
                "headline": "one sentence", "details": "optional second line",
                "pages": [4, 9, 12]}]}

Writes OUTPUT_DIR/scorecard.md (for people) and scorecard.json, and copies the .md next to the
reviewed file as DECK-review.md (--dest to change).
Scores: an item has a level 1-4. A section's score is the weighted average of its assessed items'
levels; the overall score is the weighted average of assessed sections. Issues are ranked by
level (worst first), then section weight x item's share of its section, then how many slides are affected.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
LEVEL_RE = re.compile(r"^Level ([1-4])$")
MEASURE_FILES = ("font_size.json", "contrast.json", "color.json", "readability.json", "layout.json",
                 "accessibility.json")  # written by the measure scripts


# ---------- rubric ----------

def parse_rubric(text: str) -> tuple[dict, dict]:
    """(sections {name: {weight, notes}}, items {id: {...}}) from a rubric markdown file."""
    sections, items = {}, {}
    part, item = None, None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("## "):
            part, item = line[3:].strip().lower(), None
            if part == "sections":
                rows = []
                i += 1
                while i < len(lines) and (lines[i].startswith("|") or not lines[i].strip()):
                    if lines[i].startswith("|"):
                        rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                    i += 1
                header = rows[0]
                for r in rows[2:]:
                    row = dict(zip(header, r))
                    sections[row["section"]] = {"weight": float(row["weight"]), "notes": row.get("notes", "")}
                continue
        elif line.startswith("### "):
            m = re.match(r"###\s+(\S+)\s+(.*)", line)
            item = items.setdefault(m.group(1), {"id": m.group(1)})
            item["name"] = m.group(2).strip()
            if part and "measured" in part:
                item.setdefault("type", "measured")
            elif part and "judged" in part:
                item.setdefault("type", "judged")
            item.setdefault("levels", {})
        elif item is not None and (m := re.match(r"^- ([^:]+):\s*(.*)$", line)):
            key, value = m.group(1).strip(), m.group(2).strip()
            if lm := LEVEL_RE.match(key):
                item["levels"][int(lm.group(1))] = value
            elif key == "weight":
                item["weight"] = float(value)
            else:
                item[key] = value
        i += 1
    return sections, items


def rubric_title(path: Path) -> str:
    """The file's '# ' heading, else its name."""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return Path(path).stem


def load_rubric(extra: list[Path] = ()) -> tuple[dict, dict]:
    sections, items = parse_rubric((SKILL / "rubrics" / "default.md").read_text(encoding="utf-8"))
    for path in extra:
        s2, i2 = parse_rubric(Path(path).read_text(encoding="utf-8"))
        for name, sec in s2.items():
            sections.setdefault(name, {}).update(sec)
        for iid, it in i2.items():
            base = items.setdefault(iid, {"id": iid, "levels": {}})
            levels = {**base.get("levels", {}), **it.pop("levels", {})}
            base.update(it)
            base["levels"] = levels
    return sections, items


# ---------- results ----------

_ONE = r"(?:slide|poster|page)"
SINGLE_PAGE_SUBS = [  # (pattern, replacement): page references that say nothing in a one-page file
    (re.compile(rf"For example: {_ONE} 1 \(([^()]*)\)\.?"), r"For example: \1."),
    (re.compile(rf"\s*For example: {_ONE}s? 1\.?(?=\s|$)"), ""),
    (re.compile(rf"\s*Most on {_ONE} 1\."), ""),
    (re.compile(rf" \({_ONE} 1\)"), ""),
    (re.compile(rf" on {_ONE}s? 1(?=[.,;:)]|$)"), ""),
]


def single_page(manifest: dict) -> bool:
    return sum(1 for p in manifest.get("pages", []) if not p.get("hidden")) == 1


def drop_page_refs(text: str | None) -> str | None:
    """For a one-page file (a single poster or slide): drop "page 1", "poster 1" references."""
    if not text:
        return text
    for pat, rep in SINGLE_PAGE_SUBS:
        text = pat.sub(rep, text)
    return text.strip()


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def not_applicable(out_dir: Path, items: dict, manifest: dict) -> dict:
    """Measured items a script ran for but couldn't apply, with why: {id: (name, reason)}."""
    kind = manifest.get("kind_guess", "slides")
    pptx = bool((_read(out_dir / "text.json") or {}).get("pptx"))
    out = {}
    for measure_file in MEASURE_FILES:
        for iid, it in ((_read(out_dir / measure_file) or {}).get("items") or {}).items():
            if it.get("level") is None and iid in items:
                why = ("needs the .pptx" if measure_file == "accessibility.json" and not pptx
                       else "not measured for posters" if kind == "poster" else "nothing to measure in this file")
                out[iid] = (items[iid]["name"], why)
    return out


def collect_results(out_dir: Path, items: dict) -> tuple[dict, list, dict | None]:
    """{item id: result}, notes about inputs, judgments (or None)."""
    results, problems = {}, []
    for measure_file in MEASURE_FILES:
        fs = _read(out_dir / measure_file)
        if not fs:
            continue
        for iid, it in fs["items"].items():
            if it.get("level") is None:
                continue
            finding = next((f for f in fs["findings"] if f["id"] == iid), None)
            results[iid] = {
                "level": it["level"], "confidence": it.get("confidence", "medium"),
                "headline": finding["headline"] if finding else None,
                "details": finding["details"] if finding else None,
                "count": finding["count"] if finding else 0,
            }
    judgments = _read(out_dir / "judgments.json")
    for j in (judgments or {}).get("items", []):
        iid = j.get("id")
        if iid not in items or items[iid].get("type") != "judged":
            problems.append(f"judgments.json: {iid!r} is not a judged item in the rubric; ignored.")
            continue
        if j.get("level") not in (1, 2, 3, 4):
            problems.append(f"judgments.json: {iid} has no level 1-4; ignored.")
            continue
        pages = j.get("pages") or []
        details = j.get("details") or ""
        if pages:
            word = "slide" if (_read(out_dir / "manifest.json") or {}).get("kind_guess", "slides") == "slides" else "poster"
            details = (details + " " if details else "") + f"For example: {word}{'s' if len(pages) > 1 else ''} " + \
                ", ".join(map(str, pages[:5])) + "."
        results[iid] = {"level": j["level"], "confidence": j.get("confidence", "medium"),
                        "headline": j.get("headline"), "details": details or None,
                        "count": len(pages)}
    return results, problems, judgments


# ---------- scoring ----------

def score(sections: dict, items: dict, results: dict) -> dict:
    by_section: dict = {}
    for it in items.values():
        if it.get("weight", 1) > 0:  # weight 0: left out by a context rubric
            by_section.setdefault(it.get("section", "Other"), []).append(it)
    rows, issues, not_assessed_sections, not_assessed_items = [], [], [], []
    total_w = total = 0.0
    for name, sec in sections.items():
        if sec.get("weight", 1) <= 0:
            continue
        its = by_section.get(name, [])
        done = [it for it in its if it["id"] in results]
        if not done:
            if its:  # a section with no items in the rubric isn't listed as "not assessed"
                not_assessed_items += [it for it in its]
                not_assessed_sections.append(name)
            continue
        w_sum = sum(it.get("weight", 1) for it in done)
        sec_score = sum(it.get("weight", 1) * results[it["id"]]["level"] for it in done) / w_sum
        kinds = {it.get("type") for it in done}
        rows.append({"section": name, "score": round(sec_score, 1), "weight": sec["weight"],
                     "type": "judged" if kinds == {"judged"} else "measured" if kinds == {"measured"} else "mixed",
                     "items": [{"id": it["id"], "name": it["name"], "type": it.get("type"),
                                "level": results[it["id"]]["level"],
                                "confidence": results[it["id"]]["confidence"]} for it in done]})
        not_assessed_items += [it for it in its if it["id"] not in results]
        total += sec["weight"] * sec_score
        total_w += sec["weight"]
        for it in done:
            r = results[it["id"]]
            if r["level"] < 4 and r.get("headline"):
                importance = sec["weight"] * it.get("weight", 1) / w_sum * (4 - r["level"])
                issues.append({"id": it["id"], "name": it["name"], "level": r["level"],
                               "confidence": r["confidence"], "headline": r["headline"],
                               "details": r.get("details"), "importance": round(importance, 3),
                               "count": r.get("count", 0)})
    issues.sort(key=lambda x: (x["level"], -x["importance"], -x["count"]))  # D31: worst level first
    assessed = sum(len(r["items"]) for r in rows)
    return {"overall": round(total / total_w, 1) if total_w else None,
            "items_assessed": assessed,
            "items_total": sum(len(v) for k, v in by_section.items() if sections.get(k, {}).get("weight", 1) > 0),
            "sections": rows, "issues": issues,
            "not_assessed_sections": not_assessed_sections,
            "not_assessed_items": [{"id": it["id"], "name": it["name"]} for it in not_assessed_items]}


# ---------- report ----------

AUDIENCE_NAMES = {"general": "general audience", "l2": "second-language readers", "experts": "experts"}


def _context_line(manifest: dict, fs: dict | None, rd: dict | None = None) -> str:
    kind = (fs or {}).get("kind") or manifest.get("kind_guess", "slides")
    pages = manifest["pages"]
    hidden = sum(p["hidden"] for p in pages)
    if kind == "slides":
        what = f"{len(pages)} slides"
        if hidden:
            what += f" ({hidden} hidden, not scored)"
    else:
        what = f"{len(pages)} poster{'s' if len(pages) != 1 else ''}"
    parts = [what]
    if fs:
        p = fs["preset"]
        if p["distance_unit"] == "H":
            parts.append(f"viewing distance {p['distance']:g}× image height")
        else:
            parts.append(f"reading distance {p['distance']:g} m")
        if kind == "poster":
            if fs.get("print_size"):
                parts.append(f"printed at {fs['print_size']}")
            else:
                w, h = pages[0]["width_pt"] / 72, pages[0]["height_pt"] / 72
                parts.append(f"printed at {w:g} × {h:g} in (assumed)")
    if rd:
        parts.append(f"vocabulary for {AUDIENCE_NAMES.get(rd['audience'], rd['audience'])} (CEFR {rd['target']})")
    return " · ".join(parts)


def render_markdown(src_name: str, context: str, sc: dict, notices: list, judgments: dict | None,
                    problems: list, rubric_names: list[str] = ()) -> str:
    L = [f"# Scorecard: {src_name}", "", context, ""]
    if rubric_names:
        L[-1:-1] = [f"Context rubric: {'; '.join(rubric_names)} (on top of the default rubric)."]
    L += ["| Section and item | Score (1–4) |", "|---|---|"]
    overall = "—" if sc["overall"] is None else f"{sc['overall']:.1f}"
    L.append(f"| **Overall** | **{overall}** |")
    for row in sc["sections"]:
        tag = " (judged)" if row["type"] == "judged" else ""
        L.append(f"| **{row['section']}**{tag} | **{row['score']:.1f}** |")
        for it in row["items"]:
            L.append(f"| &emsp;{it['name']} | {it['level']} |")
    L.append("")
    L.append(f"4 is best. Section and overall scores are weighted averages; "
             f"{sc['items_assessed']} of {sc['items_total']} rubric items assessed.")
    if sc["not_assessed_sections"] or sc["not_assessed_items"]:
        na = sc.get("not_applicable") or {}
        names = [i["name"] for i in sc["not_assessed_items"] if i["id"] not in na]
        parts = [", ".join(sc["not_assessed_sections"])] if sc["not_assessed_sections"] else []
        parts += [f"items: {', '.join(names)}"] if names else []
        if parts:
            L += ["", "**Not assessed yet:** " + "; ".join(parts)]
        if na:
            L += ["", "**Not measured for this file:** " + "; ".join(f"{n} ({why})" for n, why in na.values())]
    if judgments and judgments.get("key_ideas") is not None:
        ki = judgments["key_ideas"]
        L += ["", "**Key ideas (as inferred from the content):**"]
        L += [f"- {k}" for k in ki] if ki else ["- Unclear: no key ideas could be identified."]
    L += ["", "## Issues, most important first", ""]
    if not sc["issues"]:
        L.append("No issues found in the assessed items.")
    for n, iss in enumerate(sc["issues"], 1):
        L.append(f"{n}. **{iss['name']}** ({iss['level']} of 4, {iss['confidence']} confidence): "
                 f"{iss['headline']}")
        if iss.get("details"):
            L.append(f"   {iss['details']}")
    shown = [x for x in notices if x["level"] == "warning"] + [x for x in notices if x["level"] != "warning"]
    if shown or problems:
        L += ["", "## Notes about this review", ""]
        for x in shown:
            label = "Warning" if x["level"] == "warning" else "Note"
            advice = f" {x['advice']}" if x.get("advice") else ""
            L.append(f"- **{label}:** {x['message']}{advice}")
        L += [f"- **Note:** {p}" for p in problems]
    L += ["", "_This review reports issues only; it does not suggest rewrites._", ""]
    return "\n".join(L)


DATA_TAG = "slide-poster-review:data"   # hidden data in DECK-review.md, for the next review's comparison


def snapshot(sc: dict) -> dict:
    """What the next review compares against: overall, sections, item levels, issues."""
    import datetime
    return {"date": datetime.date.today().isoformat(), "overall": sc["overall"],
            "sections": {r["section"]: r["score"] for r in sc["sections"]},
            "items": {it["id"]: {"name": it["name"], "level": it["level"]} for r in sc["sections"] for it in r["items"]},
            "issues": {i["id"]: {"name": i["name"], "level": i["level"], "count": i.get("count", 0)} for i in sc["issues"]}}


def read_snapshot(review: Path) -> dict | None:
    """The hidden data saved at the end of an earlier DECK-review.md, if any."""
    try:
        text = review.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"<!-- " + re.escape(DATA_TAG) + r" (\{.*?\}) -->", text, re.S)
    try:
        return json.loads(m.group(1)) if m else None
    except ValueError:
        return None


def changes_section(old: dict, new: dict, unit: str = "slides") -> list[str]:
    """Markdown: what changed since the last review (D29)."""
    def fmt(v):
        return "—" if v is None else f"{v:.1f}"
    L = [f"## Changes since the last review ({old.get('date', 'earlier')})", "",
         f"Overall {fmt(old.get('overall'))} → {fmt(new['overall'])}.", ""]
    changed = [(iid, it["name"], old["items"][iid]["level"], it["level"]) for iid, it in new["items"].items()
               if iid in old.get("items", {}) and old["items"][iid]["level"] != it["level"]]
    if changed:
        L += ["| Item | Before | Now |", "|---|---|---|"]
        L += [f"| {name} | {a} | {b} |" for _, name, a, b in sorted(changed, key=lambda c: c[3] - c[2])]
        L.append("")
    else:
        L += ["No item changed level.", ""]
    oi, ni = old.get("issues", {}), new["issues"]
    fixed = [v["name"] for k, v in oi.items() if k not in ni]
    added = [v["name"] for k, v in ni.items() if k not in oi]
    still = [(v["name"], oi[k].get("count", 0), v.get("count", 0)) for k, v in ni.items() if k in oi]
    if fixed:
        L.append("**Fixed:** " + "; ".join(fixed) + ".")
    if added:
        L.append("**New:** " + "; ".join(added) + ".")
    if still:
        L.append("**Still open:** " + "; ".join(
            f"{n} ({a} → {b} {unit})" if a != b and (a or b) else n for n, a, b in still) + ".")
    new_items = [it["name"] for iid, it in new["items"].items() if iid not in old.get("items", {})]
    if new_items:
        L.append("**Not assessed last time:** " + "; ".join(new_items) + ".")
    return L + [""]


def build(out_dir: Path, extra_rubrics: list[Path] = (), dest: Path | None = None) -> Path:
    """Write OUTPUT_DIR/scorecard.md and .json; with `dest`, also copy the .md there as DECK-review.md."""
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    sections, items = load_rubric(extra_rubrics)
    results, problems, judgments = collect_results(out_dir, items)
    sc = score(sections, items, results)
    sc["not_applicable"] = not_applicable(out_dir, items, manifest)
    fs = _read(out_dir / "font_size.json")
    notices = list(manifest.get("notices", []))
    for measure_file in MEASURE_FILES:
        notices += (_read(out_dir / measure_file) or {}).get("notices", [])
    if single_page(manifest):
        for iss in sc["issues"]:
            iss["headline"], iss["details"] = drop_page_refs(iss["headline"]), drop_page_refs(iss.get("details"))
        notices = [{**x, "message": drop_page_refs(x["message"])} for x in notices]
    src_name = Path(manifest["source"]).name
    rd = _read(out_dir / "readability.json")
    names = [rubric_title(Path(r)) for r in extra_rubrics]
    md = render_markdown(src_name, _context_line(manifest, fs, rd), sc, notices, judgments, problems, names)
    review = Path(dest) / f"{Path(manifest['source']).stem}-review.md" if dest else None
    old = read_snapshot(review) if review else None
    snap = snapshot(sc)
    if old:  # D29: a re-review says what changed, at the top, after the score table
        unit = "slides" if manifest.get("kind_guess", "slides") == "slides" else "pages"
        lines = md.split("\n")
        at = next((k for k, l in enumerate(lines) if l.startswith("4 is best.")), len(lines) - 1) + 1
        md = "\n".join(lines[:at] + [""] + changes_section(old, snap, unit) + lines[at:])
    marked = _read(out_dir / "marked.json")
    if marked and marked["pages"]:
        n = len(marked["pages"])
        tail = "_This review reports issues only"
        if manifest.get("kind_guess", "slides") == "slides":
            what = (f"on {n} slide{'s' if n != 1 else ''}, with notes printed below each one and a summary at "
                    "the end. Page numbers match the deck.")
        elif len(manifest["pages"]) == 1:
            what = "on the poster, with notes on the pages after it."
        else:
            what = f"on {n} posters, with notes on the pages after them. Page numbers match the file."
        md = md.replace(tail, f"**Marked-up copy:** `{marked['pdf']}` has a numbered box at each measured "
                              f"issue {what}\n\n" + tail, 1)
    (out_dir / "scorecard.md").write_text(md, encoding="utf-8")
    (out_dir / "scorecard.json").write_text(json.dumps(
        {"source": manifest["source"], "context_rubrics": names, **sc, "notices": notices, "problems": problems,
         "key_ideas": (judgments or {}).get("key_ideas")}, indent=2, ensure_ascii=False), encoding="utf-8")
    if dest:
        Path(dest).mkdir(parents=True, exist_ok=True)
        replaced = review.exists()
        review.write_text(md + f"\n<!-- {DATA_TAG} {json.dumps(snap, ensure_ascii=False)} -->\n", encoding="utf-8")
        print(f"Review: {review.resolve()}" + (" - replaced the previous review" if replaced else ""),
              file=sys.stderr)
    return out_dir / "scorecard.md"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--rubric", type=Path, action="append", default=[],
                    help="context rubric that overrides the default (repeatable)")
    ap.add_argument("--dest", type=Path, help="folder for DECK-review.md (default: next to the reviewed file)")
    a = ap.parse_args(argv)
    if not (a.out_dir / "manifest.json").exists():
        print(f"error: no manifest.json in {a.out_dir}; run render.py first", file=sys.stderr)
        return 2
    manifest = json.loads((a.out_dir / "manifest.json").read_text(encoding="utf-8"))
    print(build(a.out_dir, a.rubric, a.dest or Path(manifest["source"]).parent).read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows consoles and pipes default to cp1252
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
