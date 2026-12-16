# slide-poster-review

An [Agent Skill](https://agentskills.io) that reviews slide decks and posters. It measures text size, contrast, color use, readability, layout, and accessibility, judges content and format against a rubric, and gives you a scorecard and a marked-up copy of your file. It reports issues; it never rewrites your content.

**Status:** early version, used and tested by its author. How each item is rated is in [docs/ratings.md](docs/ratings.md).

## Contents

- [slide-poster-review](#slide-poster-review)
  - [Contents](#contents)
  - [What you get](#what-you-get)
  - [Before you start](#before-you-start)
  - [Install](#install)
  - [Run a review](#run-a-review)
  - [What you can give it](#what-you-can-give-it)
  - [Learn more](#learn-more)

## What you get

Two files, saved next to the file you reviewed:

- **`DECK-review.md`, the scorecard.** A table of scores from 1 to 4 (4 is best) for each section and item, then the issues, worst first, each with the slides it affects. An excerpt:

  | Section and item                | Score (1–4) |
  |---------------------------------|-------------|
  | **Overall**                     | **2.8**     |
  | **Text size**                   | **2.0**     |
  | &emsp;Body text size            | 2           |
  | **Content** (judged)            | **2.8**     |
  | &emsp;Claims match what's shown | 2           |

  > 1. **Alt text for graphics** (1 of 4, high confidence): 1 of 1 pictures, charts, or other graphics have no alt text.

- **`DECK-marked.pdf`, a marked-up copy.**
  - One page per slide, so page numbers match your deck.
  - A numbered box at each measured issue: red for Level 1, orange for Level 2, amber for Level 3.
  - Below each marked slide, notes in plain black text: what each box is, plus issues for the
    whole slide and the agent's judgments about it.
  - "Review notes" pages after the last slide list everything again, slide by slide, with links.
  - The boxes are a PDF layer, "Review marks", that you can hide in viewers with a layers panel.

  Keep it open beside your deck while you fix things.

If you review the same file again, both files are replaced, and the new scorecard starts with
**Changes since the last review**: scores before and after, and issues fixed, new, or still open.
For a file with several posters, each poster gets its own pair of files in a `reviews/` folder.

## Before you start

The computer that runs the review needs:
- **Python 3.10 or later.**
- **PowerPoint (Windows) or LibreOffice** to review .pptx files. Without either, export a PDF and review that.
- **Windows** to read text inside pictures (OCR). Elsewhere that step is skipped with a note.

In a cloud sandbox, such as the Claude apps, this may mean PDF input only and no OCR.

## Install

1. **Download [slide-poster-review.zip](https://github.com/kussmaul/slide-poster-review/releases/latest/download/slide-poster-review.zip)**
   (the latest release; earlier versions are on the
   [releases page](https://github.com/kussmaul/slide-poster-review/releases)).
2. **Put it where your agent finds skills.** The zip holds one folder, `slide-poster-review`.
   Unzip it into the skills folder in the table, so that you get
   `…/skills/slide-poster-review/SKILL.md`. (Windows' "Extract All" suggests a folder named after
   the zip; remove that last part of the path, or you get `slide-poster-review` twice.)

   | Agent | For all your projects | For one project |
   |---|---|---|
   | Claude Code | `~/.claude/skills/` (skills uploaded to your claude.ai account also load) | `.claude/skills/` in the project |
   | Claude apps (claude.ai, desktop) | Don't unzip: upload the zip as a skill in Settings. Code execution must be on. | |
   | Other agents, e.g. GitHub Copilot in VS Code | `~/.agents/skills/` | `.agents/skills/` in the project |

   `~` is your home folder (`C:\Users\you` on Windows). Many agents look in `.agents/skills/`,
   the shared convention described at [agentskills.io](https://agentskills.io); if yours doesn't,
   its documentation names its skills folder. Agents that support skills are listed in the
   [Client Showcase](https://agentskills.io/clients).
3. **Install the Python packages** (optional). If you skip this, the agent installs them the first
   time a script needs them, into the Python it runs. To install them yourself, use that same
   Python, e.g. for Claude Code's folder:

   | Shell                | Command                                                                                    |
   |----------------------|--------------------------------------------------------------------------------------------|
   | Windows, cmd         | `py -m pip install -r "%USERPROFILE%\.claude\skills\slide-poster-review\requirements.txt"` |
   | Windows, PowerShell  | `py -m pip install -r         "$HOME\.claude\skills\slide-poster-review\requirements.txt"` |
   | macOS, Linux         | `python3 -m pip install -r         ~/.claude/skills/slide-poster-review/requirements.txt`  |

   A virtual environment works too, if your agent runs Python from it. If a script says a package
   isn't installed, it prints the command to install it for the Python that ran it.
4. **Start a new session** of your agent, so it finds the new skill.

## Run a review

Ask in plain words and name the file, e.g. "Review the slides in talk.pptx" or "Check my poster,
poster.pdf, for accessibility". In Claude Code you can also type `/slide-poster-review talk.pptx`;
put quotes around a path with spaces.

The agent asks only what it doesn't already know:
- the print size (posters), and whether the room is large (slides);
- the audience: general, readers of English as a second language, or experts;
- a rubric from your organization, conference, course, or lab. Without one, it may offer an
  example rubric that fits, e.g. a course presentation, which uses your talk's time limit;
- an abstract or learning objectives, if you have them;
- for a PDF from Google Slides, which slides you skip when presenting.

A review takes a few minutes: a minute or two for the scripts, then the agent's judging. Working
files (page images, measurements) go to `./slide-review/` in the folder where you started the
agent; you can delete them afterwards.

## What you can give it

- **PowerPoint (.pptx)** gives the most complete review: it includes hidden slides, titles, and alt text.
  Rendering needs PowerPoint (Windows) or LibreOffice.
- **Google Slides:** download it as .pptx (File > Download > Microsoft PowerPoint) or as PDF.
- **PDF**, with one slide or poster per page. Handouts with several slides per page are not supported yet.

Each format shows something different, so the review tells you what your file can't show and which
format would be better. Some examples:
- A PDF from Google Slides includes skipped slides but doesn't mark them.
- A .pptx that uses fonts not installed on the reviewing computer may lay out differently from what
  your audience will see.

## Learn more

- [docs/ratings.md](docs/ratings.md): how each item is measured or judged, the thresholds, and
  their sources.
- [rubrics/default.md](skill/slide-poster-review/rubrics/default.md): every item's levels.
  [rubrics/examples/](skill/slide-poster-review/rubrics/examples/) has example context rubrics for
  a POGIL-style class session, a conference poster, and a course presentation.
- [DEVELOPING.md](DEVELOPING.md): repository layout, tests, and releases.
- [QUEUE.md](QUEUE.md): planned work.
