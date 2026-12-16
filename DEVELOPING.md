# Developing slide-poster-review

For people changing the skill. Users start with [README.md](README.md).

## Repository layout

```
skill/slide-poster-review/   the skill itself (this folder is what gets installed)
  SKILL.md                   instructions for the agent
  scripts/                   render.py, extract_text.py, font_size.py, ...
                             shared: units.py (all "slide"/"poster" wording, D39), deps.py
                             (missing-package hint; every script imports it first)
  rubrics/                   rubric items and viewing presets
  references/                evidence and standards notes
tests/                       pytest suite; also uses real decks in test-inputs/ (not in git)
  decks/                     generated decks with known levels (tools/make_test_decks.py)
tools/                       dev tools, e.g. build_skill_zip.py, eval_judgments.py (not shipped)
.github/workflows/           release.yml: builds the skill zip for each version tag
evals/                       reports from blind evals of the judged items
docs/ratings.md              how each item is rated (linked from README)
DESIGN.md                    design brief
QUEUE.md                     task queue
```

## Development

```
py -3.14 -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest -q tests   # renders are cached in .cache/; a repeat run takes seconds
.venv/Scripts/agentskills validate skill/slide-poster-review
```

To review everything in `test-inputs/` and read the results as rendered Markdown:

```
.venv/Scripts/python tools/review_test_inputs.py   # scorecards -> test-outputs/*.md, index.md
```

Intermediate files (PDF, page images, JSON) go to `.cache/work/`.

Decks with known flaws come from a generator; each has an `.expected.json` with the level every
flaw should get, which the tests check. The decks are committed in `tests/decks/`; a test fails
if they differ from what the generator makes, so rerun it after changing the generator:

```
.venv/Scripts/python tools/make_test_decks.py     # -> tests/decks/{flaws,judged}-*.pptx and .expected.json
```

`review_test_inputs.py` includes `tests/decks/`. Open a scorecard in VS Code's
Markdown preview (Ctrl+Shift+V) to see the tables.

To run the pipeline by hand:

```
python skill/slide-poster-review/scripts/render.py        deck.pptx --out output
python skill/slide-poster-review/scripts/extract_text.py  output/deck-pptx
python skill/slide-poster-review/scripts/font_size.py     output/deck-pptx
python skill/slide-poster-review/scripts/contrast.py      output/deck-pptx
python skill/slide-poster-review/scripts/color.py         output/deck-pptx
python skill/slide-poster-review/scripts/readability.py   output/deck-pptx --audience general
python skill/slide-poster-review/scripts/layout.py        output/deck-pptx
python skill/slide-poster-review/scripts/accessibility.py output/deck-pptx
# the agent writes output/deck-pptx/judgments.json (see SKILL.md), then:
python skill/slide-poster-review/scripts/scorecard.py     output/deck-pptx   # deck-review.md next to deck.pptx
python skill/slide-poster-review/scripts/annotate.py      output/deck-pptx   # deck-marked.pdf next to deck.pptx
```

`render.py` reuses an earlier render when the input file, settings, and installed fonts are unchanged.
Use `--force` to render again.

To try changes to the skill without a release, link the skill folder of your clone into a skills
folder (Windows: `mklink /J %USERPROFILE%\.claude\skills\slide-poster-review skill\slide-poster-review`
in cmd; elsewhere `ln -s "$PWD/skill/slide-poster-review" ~/.claude/skills/`).

## Releases

The download link in [Install](README.md#install) points to the zip attached to the latest GitHub release.
`.github/workflows/release.yml` makes a release whenever a version tag (`v*`) is pushed: it builds
the zip with `tools/build_skill_zip.py` and attaches it. GitHub runs the workflow from the tagged
commit, so the tag must be on a commit that is already pushed. When to release is task 30 in
[QUEUE.md](QUEUE.md).

To publish a release, in this order:

1. **Check the tests pass and the zip builds:**
   ```
   .venv/Scripts/python -m pytest -q tests
   .venv/Scripts/python tools/build_skill_zip.py     # -> dist/slide-poster-review.zip
   ```
2. **Commit and push** everything that should be in the release:
   ```
   git status                 # nothing left uncommitted
   git push origin main
   ```
3. **Choose the version.** Find the latest with `git tag --sort=-v:refname | head -1`. Raise the
   middle number for new or changed checks or rubric wording (v0.1.3 → v0.2.0), and the last
   number for fixes (v0.2.0 → v0.2.1).
4. **Tag the pushed commit and push the tag:**
   ```
   git tag v0.2.0
   git push origin v0.2.0
   ```
5. **Wait a minute or two,** then open the repository's **Actions** tab on GitHub. The run
   "Release skill zip" for the tag should show a green check. If it is still running, wait and
   reload. If it failed, open it to read the log. A common cause is workflows having read-only
   access: Settings > Actions > General > Workflow permissions must be "Read and write". After
   fixing, redo the tag (step 6).
6. **Only if the tag went to the wrong commit or the run failed** (no release was made), move the
   tag to the latest pushed commit and push it again, then repeat step 5:
   ```
   git tag -d v0.2.0
   git push origin :refs/tags/v0.2.0
   git tag v0.2.0
   git push origin v0.2.0
   ```
   Never move a tag that already has a release; publish a new version instead.
7. **Check the result:** the [releases page](https://github.com/kussmaul/slide-poster-review/releases)
   lists the new version with `slide-poster-review.zip` attached, and the download link in
   [Install](README.md#install) gets it (the link may take a minute to update).

