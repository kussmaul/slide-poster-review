"""How every script names the file's parts (D39): "slide" or "poster", and nothing in a one-page file.

A one-page file (a single poster or slide) gets no page references: "For example: poster 1" says
nothing there, and "1 poster has" reads as "The poster has".
"""
from __future__ import annotations


class Units:
    def __init__(self, kind: str, single: bool):
        self.kind, self.single = kind, single
        self.one, self.many = ("slide", "slides") if kind == "slides" else ("poster", "posters")

    @classmethod
    def of(cls, manifest: dict, kind: str | None = None) -> "Units":
        kind = kind or manifest.get("kind_guess", "slides")
        shown = sum(1 for p in manifest.get("pages", []) if not p.get("hidden"))
        return cls(kind, shown == 1)

    def noun(self, n: int = 1) -> str:
        """'slide' / 'slides' / 'poster' / 'posters'."""
        return self.one if n == 1 else self.many

    def count(self, n: int, singular: str = "has", plural: str = "have") -> str:
        """'3 slides have', '1 slide has', or 'The poster has' in a one-page file."""
        if self.single and n == 1:
            return f"The {self.one} {singular}"
        return f"{n} {self.noun(n)} {singular if n == 1 else plural}"

    def on_count(self, n: int) -> str:
        """'On 3 slides', or 'On the poster' in a one-page file."""
        return f"On the {self.one}" if self.single and n == 1 else f"On {n} {self.noun(n)}"

    def where(self, pages, limit: int = 3) -> str:
        """'slide 4' / 'slides 3, 5, 7'; 'the poster' in a one-page file. Callers list the pages
        worst first: the first `limit` are shown, in page order."""
        if self.single:
            return f"the {self.one}"
        shown = sorted(list(dict.fromkeys(pages))[:limit])
        return f"{self.noun(len(shown))} " + ", ".join(map(str, shown))

    def example(self, pages, limit: int = 3, end: str = ". ") -> str:
        """'For example: slides 3, 5, 7. ' or '' in a one-page file."""
        return "" if self.single or not pages else f"For example: {self.where(pages, limit)}{end}"

    def on_pages(self, pages, limit: int = 8) -> str:
        """' on slides 3, 5, 7…' for notices, or '' in a one-page file."""
        pages = sorted(set(pages))
        if self.single or not pages:
            return ""
        return (f" on {self.noun(len(pages))} " + ", ".join(map(str, pages[:limit]))
                + ("…" if len(pages) > limit else ""))

    def page(self, n: int) -> str:
        """'slide 4', or 'the poster' in a one-page file."""
        return f"the {self.one}" if self.single else f"{self.one} {n}"

    def paren(self, n: int) -> str:
        """' (slide 4)', or '' in a one-page file."""
        return "" if self.single else f" ({self.one} {n})"
