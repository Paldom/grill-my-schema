# Changelog

All notable changes to this repository's skills are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org) on the plugin manifest
(breaking skill-interface change → major, new skill → minor, fix → patch).

## [Unreleased]

## [0.3.1] - 2026-12-09

### Added
- `assets/social-preview.png`, the repository's link preview, compiled from a spec in the
  same theme as the README's demo. Uploading it is a manual step in the repository settings.

### Changed
- README: opens with a one-line flow and draws "How it works" as a Mermaid
  diagram. The overview picture that 0.3.0 shipped is gone.

## [0.3.0] - 2026-12-07

### Changed
- `grill-my-schema`: a reply is now one round of three to six questions - one
  sentence and one question mark each, each followed by what breaks if the answer
  is weak - and then it stops. On a six-line plan the previous version returned 20
  or more questions in about a thousand words. Answers are recorded as a decision, a
  gap with an owner, or a risk; a "yes" with nothing behind it is unverified. The
  question bank gains four axes (grain and the unit of action; time, calendars and
  plans; unknowns and placeholders; numbers and their definitions) and questions
  on who moves each state, retired adjustments, concurrent first inserts and
  issued references.
- `serving-schema-review`: bundles `scripts/ddl_tool.py` - `lint` for mechanical
  defects in SQL files (inexact measures, placeholder defaults, key recipes with no
  separator, broad grants, nulls turned into zero, a lock on a row that may not
  exist) and `diff` for column-level differences between two versions, used to say
  which sign-offs a change resets. The rubric gains a section on numbers and their
  meaning (stored totals beside their parts, averages of ratios, ratios without
  parts), the evidence a verdict needs and the sign-off rule; tables are now read
  together with the views and queries that use them.
- README rewritten as a landing page: an overview picture of what goes in and what
  comes out (replaced after this release, see Unreleased), a hook and a pitch that say who the skills are for, a `What you get`
  block, the mocked terminal demo after the first command (`assets/demo.json`,
  nothing executed) and a Limitations section. `assets/demo/` now holds a sample:
  the test plan and schema with the reply and the review that recorded runs
  produced. The measurement note now says that `evidence.jsonl` holds each gate's
  verdict and run count, not the per-case counts. The demo and that picture share one theme;
  `assets/README.md` has the commands that re-render them. No skill changed.

### Fixed
- `serving-layer-facts.md` (both skills), the rubric and the question bank said
  that views and materialized views fall back to snapshot-only syncs on Databricks
  Lakebase. The vendor page, read on 2026-12-05, lists them as supported sources
  and says only that the Triggered and Continuous modes need a change data feed.
  The text now says that, and adds the documented type mapping and the limit on
  row-level security.

### Added
- Three quality cases with deterministic checks - the first gradable cases in this
  repo - and `evals/evidence.jsonl` for both skills. Each edit above went through
  `live_evals.py compare` (the committed version against the edited one, run with
  the harness from Paldom/data-discovery-skills): `grill-my-schema` on Claude Opus
  5.5, 0 of 5 before and 5 of 5 after on the one-round case; `serving-schema-review`
  on Claude Haiku 5.5, 4 of 10 before and 9 of 10 after on finding all eleven
  planted defects, and 10 of 10 on both versions on the sign-off diff. Routing and
  lift against no skill are not measured in this repo yet.

## [0.2.0] - 2026-08-31

### Added
- Adopted the current skillskit gate: executed trigger evals scoring every trigger
  prompt against every skill description (rank-1 routing accuracy 95.0%), a security
  scan over skill content and bundled scripts, ruff lint and format, README-shape
  validation, pre-commit hooks and a write-time lint hook.

### Changed
- Skill descriptions sharpened where the eval gate showed a sibling outranking a
  skill on its own trigger prompts, or a stated non-trigger matching better than any
  trigger. Fixes changed the scope boundary, not just the wording.

### Fixed
- Findings the new lint gate surfaced in this repo's own scripts, fixed at the
  source; where a rule was wrong for a line it is suppressed there with its reason.


### Added
- `grill-my-schema` skill: interrogates the design of an application-serving
  schema built on an analytics gold layer — prioritized challenging questions
  (ten fatal-flaw questions + twelve axes), decision log, gap list, and risk
  register, before DDL exists. Platform-independent; primary-source-verified
  references.
- `serving-schema-review` skill: reviews a concrete app-serving schema (DDL,
  ERD, table definitions, or data contract) against a ten-section rubric with
  severity calibration, separate evidence-gap reporting, and untrusted-artifact
  handling.
- `docs/setup-prompt.md`: paste-ready session prompt composing the two skills
  into a grill → design → review loop.
- Repository scaffolded from the skills template.
