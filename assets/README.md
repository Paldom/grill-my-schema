# README visuals

Every visual in the root README is rendered from a source file in this folder, in
one theme: `studio`, the default look of
[Paldom/diagram-skills](https://github.com/Paldom/diagram-skills). It is the same
theme and the same pipeline as
[Paldom/data-discovery-skills](https://github.com/Paldom/data-discovery-skills),
so the two READMEs read as one set.
Change the source, then re-render; never edit the GIF by hand.

The page follows `readme-author` from
[Paldom/github-skills](https://github.com/Paldom/github-skills): text first. A
one-line flow opens it, "How it works" is a Mermaid diagram (the form
diagram-skills routes a README to: written to `mermaid-draw`'s rules, with the
studio accent on its highlighted node), numbers are tables, and the demo sits after the
first command and is the only image that moves. The one compiled illustration is
the social card, which a README cannot carry as text.

| Asset | Source | Made with |
| --- | --- | --- |
| `demo.gif` (and `demo.cast`) | `demo.json` | `cast-storyboard`, then `cast-render` ([Paldom/terminaltor](https://github.com/Paldom/terminaltor)) |
| `social-preview.png` | `social-preview.spec.json` | `illustration-draw` ([Paldom/diagram-skills](https://github.com/Paldom/diagram-skills)) |
| `icon.svg` | itself | [Paldom/icon-designer-skills](https://github.com/Paldom/icon-designer-skills) |

`demo/` is a sample of what each skill returns, with its inputs:

| File | What it is |
| --- | --- |
| `demo/plan.md` | the six-line plan from `grill-my-schema`'s test case |
| `demo/grill-reply.md` | the reply a recorded run of `grill-my-schema` gave to that plan (Opus 5.5), unedited |
| `demo/db/schema.sql`, `demo/api/routes.sql` | the schema with eleven planted defects and the queries that use it, from `serving-schema-review`'s test case |
| `demo/review.md` | the review a recorded run of `serving-schema-review` wrote for those two files (Haiku 5.5), unedited |

The inputs are copies of the `files` in each skill's `evals/evals.json`; when a
test case changes, copy them again and replace the outputs from a new run. The
demo is a mocked session: nothing runs when it is rendered, and its two questions
are shortened from `demo/grill-reply.md`. Never write demo lines from scratch.

## Re-render

`$TERMINALTOR` and `$DIAGRAMS` are the `skills/` folders of the two repos above,
or wherever your agent installed them. Needs `agg` and `rsvg-convert`. Run from the repo root.

```bash
python3 "$TERMINALTOR/cast-storyboard/scripts/storyboard_cast.py" assets/demo.json assets/demo.cast --screens
agg --theme EEEFF4,232F3E,232F3E,E8563F,2E7A3F,B7791F,2F5FA8,5B4AAE,2F5FA8,5B6472,5B6472,E8563F,2E7A3F,B7791F,2F5FA8,5B4AAE,2F5FA8,232F3E \
  --font-size 20 --fps-cap 24 --idle-time-limit 2 --last-frame-duration 3 assets/demo.cast assets/demo.gif

python3 "$DIAGRAMS/illustration-draw/scripts/build_svg.py" assets/social-preview.spec.json --out /tmp/social-preview.svg
rsvg-convert -w 1280 /tmp/social-preview.svg -o assets/social-preview.png
```

The long `--theme` value is the studio palette as a terminal theme: the theme's
canvas (`EEEFF4`) and ink (`232F3E`), with its amber (`B7791F`) for the highlight.
The diagram and the social card use the theme's yellow accent (`FFE27A`) as a fill
behind ink; as text on the light canvas it would be unreadable, hence the amber.

Lint the Mermaid block after changing it:

```bash
python3 "$DIAGRAMS/diagram-review/scripts/mermaid_lint.py" README.md
```

Its one warning, a missing `config:` block, is expected: `readme-author` keeps pinned
colours out of a README so the diagram follows GitHub's light or dark theme.

## The social card

`social-preview.png` is the repository's link preview: a three-card `flow` at 1280 by
640 pixels, the size GitHub asks for, in the same theme as the demo. It is the one
marketing asset the repo carries, and it comes from the same pipeline as the rest.
GitHub has no API for it: after rendering, upload the file by hand under Settings,
General, Social preview.

The repo has no other marketing automation: no launch video, landing page or render
workflow existed before these files, and none was added. If one arrives, feed it from
these sources (the storyboard for clips, the spec for cards) and keep this theme, so
there is one set of visuals and not two.

## Other formats from the same sources

Not rendered into the repo: the command for when a video is wanted, so that it
matches the README.

```bash
# the demo as an exact-size video segment on the same canvas colour, for an editor or Remotion
python3 "$TERMINALTOR/cast-render/scripts/render_clip.py" assets/demo.cast /tmp/demo.mp4 --size 1920x1080 --fps 30 \
  --theme EEEFF4,232F3E,232F3E,E8563F,2E7A3F,B7791F,2F5FA8,5B4AAE,2F5FA8,5B6472,5B6472,E8563F,2E7A3F,B7791F,2F5FA8,5B4AAE,2F5FA8,232F3E
```

Add `--select marker:<a>..marker:<b>` to cut one beat; the storyboard's cue marks
are `ask` and `questions`.
