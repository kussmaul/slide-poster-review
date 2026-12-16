"""Split a file holding several posters (one per page or slide) into one file per poster.

Usage:
    python scripts/split_pages.py INPUT --out OUT [--pages 1,3]

Each poster is then reviewed on its own (D30): a judged level for a file of several posters would
blend posters of very different quality, and each poster has to define its own terms. Writes
OUT/split/STEM - poster N.pptx (or .pdf) and prints one path per line. For a .pptx, the other
slides are removed from a copy; nothing else in the file changes.
"""
from __future__ import annotations
import deps  # noqa: F401  (first: a missing package prints how to install it)

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def split(src: Path, out_root: Path, pages: set[int] | None = None) -> list[Path]:
    out_dir = out_root / "split"
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = src.suffix.lower()
    if ext == ".pptx":
        from pptx import Presentation
        n = len(Presentation(str(src)).slides)
    elif ext == ".pdf":
        import pymupdf
        n = pymupdf.open(src).page_count
    else:
        raise ValueError(f"{src.name}: only .pptx and .pdf can be split")
    paths = []
    for k in range(1, n + 1):
        if pages and k not in pages:
            continue
        dst = out_dir / f"{src.stem} - poster {k}{ext}"
        if ext == ".pptx":
            from pptx import Presentation
            prs = Presentation(str(src))
            ids = prs.slides._sldIdLst
            for i, sld in reversed(list(enumerate(list(ids)))):
                if i != k - 1:
                    prs.part.drop_rel(sld.rId)  # the slide part is no longer referenced, so not saved
                    ids.remove(sld)
            prs.save(str(dst))
        else:
            import pymupdf
            doc = pymupdf.open(src)
            doc.select([k - 1])
            doc.save(dst, garbage=3, deflate=True)
        paths.append(dst)
    return paths


def main(argv: list[str] | None = None) -> int:
    import render
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("input", type=Path)
    ap.add_argument("--out", type=Path, default=Path("output"))
    ap.add_argument("--pages", help="only these, e.g. 1,3 or 2-3")
    a = ap.parse_args(argv)
    try:
        for p in split(a.input, a.out, render.parse_pages(a.pages) or None):
            print(p)
    except (ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows consoles and pipes default to cp1252
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
