<p align="center">
  <img src="assets/icon.svg" alt="grill-my-schema icon" width="96"/>
</p>

# Grill My Schema

**Two skills that have your coding agent question a serving schema before the DDL exists and review it before it goes live.**

[What you get](#what-you-get) · [Quick start](#quick-start) · [Skills](#skills) · [How it works](#how-it-works) · [What was measured](#what-was-measured) · [Limitations](#limitations)

[![CI](https://github.com/Paldom/grill-my-schema/actions/workflows/ci.yml/badge.svg)](https://github.com/Paldom/grill-my-schema/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![skills.sh](https://skills.sh/b/Paldom/grill-my-schema)](https://skills.sh/Paldom/grill-my-schema)

> 📝 **Your plan** → 🔥 **`grill-my-schema`: one round of hard questions** → 🗄️ **the schema you write** → 🧾 **`serving-schema-review`: findings and a verdict**

These [Agent Skills](https://agentskills.io) are for teams that serve an application from tables replicated out of an analytics gold layer; neither is tied to one database vendor. `grill-my-schema` asks one short round of hard questions about the plan, each with what breaks if the answer is weak; `serving-schema-review` returns findings by severity, the evidence it lacks and a verdict. Install them below, then type `/grill-my-schema` in your agent.

## What you get

- 🔥 **Hard questions before the DDL exists.** Three to six a round, each with what breaks · [sample](assets/demo/grill-reply.md)
- 📝 **Answers that stay answered.** By design, each is recorded as a decision, a gap with an owner, or a risk
- 🧾 **A verdict you can act on.** Findings by severity, each with a failure and a fix · [sample](assets/demo/review.md)
- 🔗 **Wrong numbers caught where they are computed.** Tables are read with the queries that use them
- ♻️ **The approvals a change undoes.** A column diff names the tables to sign off again · [measured](#what-was-measured)
- 🧭 **No vendor assumed.** Lakebase, Fabric and Postgres with CDC are examples

## Quick start

You need Node.js for `npx`, a coding agent that loads Agent Skills ([Claude Code](https://code.claude.com/docs/en/skills) or any compatible tool), and a plan or a schema to point it at.

```bash
npx skills add Paldom/grill-my-schema
```

Then, in your agent:

```text
/grill-my-schema plan.md
/serving-schema-review db/schema.sql api/routes.sql
```

![A mocked agent session: /grill-my-schema reads a plan and asks about pallets that cannot be split and two dispatchers accepting at once](assets/demo.gif)

<sub>Illustrative session compiled from <a href="assets/demo.json">assets/demo.json</a>; nothing was executed. The two questions are shortened from <a href="assets/demo/grill-reply.md">a recorded reply</a>.</sub>

The first asks its questions and waits for your answers. The second writes a review. [assets/demo/](assets/demo/) holds a sample of each:

- a six-line plan, with [the reply](assets/demo/grill-reply.md) a recorded run gave
- a schema with eleven planted defects and the queries that use it, with [the review](assets/demo/review.md) a recorded run on Haiku 5.5 wrote

That review's verdict is **rework**, and its Critical findings are:

| | Finding, as the review titles it |
| --- | --- |
| C1 | `POST /routes/:route/days/:day/review` writes to a pipeline-owned table |
| C2 | `GET /network/daily` double-counts the network total |
| C3 | `app.v_network_on_time` averages percentages across rows that include totals |
| C4 | `app.v_route_variance` turns an unknown target into zero |
| C5 | The claim endpoint can double-issue a claim and overwrite the first claimant |

Five High and six Medium findings, 11 evidence gaps and six things to keep follow in the same file, each finding with its failure and its fix.

Both skills are also written to load from a plain request, such as "grill my schema plan" or "review this DDL", as well as from `/<skill-name>`. How reliably they do is not measured yet.

The [skills CLI](https://skills.sh) detects the agents you have installed: Claude Code, Codex, Cursor and more than 70 others.

| Other ways to install | Command |
| --- | --- |
| skills CLI, chosen agents | `npx skills add Paldom/grill-my-schema -a codex -a pi` |
| [GitHub CLI](https://cli.github.com/manual/gh_skill_install) 2.90 or later | `gh skill install Paldom/grill-my-schema` |
| GitHub CLI, one skill pinned to a release | `gh skill install Paldom/grill-my-schema <skill> --pin <tag>` |
| Claude Code plugin | `/plugin marketplace add Paldom/grill-my-schema`, then `/plugin install grill-my-schema@grill-my-schema` |
| Copy one skill into a project | `git clone https://github.com/Paldom/grill-my-schema.git`, then `cp -r grill-my-schema/skills/<skill-name> your-project/.claude/skills/` |

## Skills

| Skill | Ask it when | You get |
| --- | --- | --- |
| [grill-my-schema](skills/grill-my-schema/) | You have a plan for a serving schema and want it challenged, ideally before DDL exists | Prioritized hard questions on access patterns, modeling, sync and freshness, writes, tenancy and evolution, one short round at a time; your answers recorded as decisions, gaps with an owner, and risks |
| [serving-schema-review](skills/serving-schema-review/) | A concrete schema exists: DDL, an ERD, table definitions or a data contract | Severity-ranked findings with a fix each, a separate list of evidence gaps, and a verdict: ship, fix-first or rework. Bundles a static DDL lint and a column-level diff that says which sign-offs (earlier approvals) a change resets |

## How it works

```mermaid
flowchart LR
    accTitle: A plan gets questions, the schema you write gets a verdict
    accDescr: Your plan goes to grill-my-schema, which asks its questions and records your answers as decisions, gaps and risks. The schema you write goes to serving-schema-review, which returns findings and a verdict and, after a change, the sign-offs to redo.
    plan(["Your plan"]) -- "1 grill" --> grill["grill-my-schema"]:::focus
    grill -- "your answers" --> log(["Decisions, gaps, risks"])
    schema(["Schema you write"]) -- "2 review" --> review["serving-schema-review"]
    review --> verdict(["Findings, verdict"])
    review -. "3 after a change" .-> signoff(["Sign-offs to redo"])
    classDef focus fill:#FFE27A,stroke:#232F3E,color:#232F3E
```

The numbers on the arrows are the steps below. The two compose: grill the design until the big questions are answered, then review the concrete schema before go-live. You write the schema in between. [docs/setup-prompt.md](docs/setup-prompt.md) has a paste-ready session prompt that runs the full loop with a gate after each phase.

What you do, in order:

1. **[Required]** Have the plan questioned — `/grill-my-schema <plan or context>`
2. **[Required]** Have the schema reviewed once you have written it — `/serving-schema-review <artifact>`
3. **[Afterward]** After a change, ask `serving-schema-review` which sign-offs it resets

Both skills start from facts when you have them: [`discovery`](https://github.com/Paldom/data-discovery-skills) writes down what the UI needs and what the source tables prove, and the two skills here take that pack as context.

## What was measured

Both skills were edited on 2026-12-05 through a gate that runs the previous version
against the edited one on the same cases, graded by deterministic checks (Claude
Code 2.1.322, with the live harness from Paldom/data-discovery-skills).

| Skill | Case | Previous version | Edited version | Model |
| --- | --- | --- | --- | --- |
| `grill-my-schema` | a short round on a six-line plan: 3 to 12 question marks in the reply | 0 of 5 | **5 of 5** | Opus 5.5 |
| `serving-schema-review` | all eleven planted defects found in a schema and its queries | 4 of 10 | **9 of 10** | Haiku 5.5 |
| `serving-schema-review` | the exact set of tables whose sign-off a change resets, 32 tables | 10 of 10 | 10 of 10 | Haiku 5.5 |

On Opus 5.5 the previous `serving-schema-review` already found 10 or 11 of the
eleven defects in three unrecorded probe runs, so the gain there is small. Whether
either skill is loaded on the right prompts, and how each compares with no skill at
all, has not been measured in this repo.

Each skill's `evals/evidence.jsonl` records its gate's verdict and run count. The
counts, the model and the harness version above were printed by the harness during
those runs and are not in that file, and the raw transcripts are not committed.

## Limitations

| Use it when | Look elsewhere when |
| --- | --- |
| The schema serves an application from tables replicated out of an analytics layer | It is an ordinary application database that is its own system of record, or a star schema for BI |
| You want questions about a plan, or a verdict on a schema | You want the schema written for you: `grill-my-schema` refuses to author one, and `serving-schema-review` returns findings and fixes |

- The sample stops at the first round of questions. Recording your answers as decisions, gaps and risks is specified in the skill and is neither shown nor measured here.
- The lint is static. A clean run says nothing about grain, meaning or freshness.
- The diff does not apply `ALTER TABLE`. It lists such a table as unverified, for you to compare by hand.
- Neither skill quotes capacity, pricing or throughput figures. Both point to the vendor's current documentation.

## Contributing and support

Working on this repo with an agent: it is agent-native. Canonical agent instructions live in [AGENTS.md](AGENTS.md) (CLAUDE.md imports it), hooks validate every `SKILL.md` on write, `make check` runs the full validator, and CI enforces the same gate on every PR. Each skill is a folder under [`skills/`](skills/) with a single-purpose `SKILL.md`, trigger evals, and optional scripts and references. Maintainers drive sessions with their own gitignored `.local/PROMPT.md` goal prompt.

### Repository structure

```
skills/                  # distributed skills, one folder per skill (SKILL.md + evals/ + scripts/)
assets/                  # icon, demo and overview with their sources, sample inputs and outputs
docs/                    # skill-authoring guide, eval methodology, deployment guide
scripts/                 # deterministic validator used by hooks and CI
skills.sh.json           # skills.sh repo-page customization (groupings)
.claude/                 # agentic dev setup: hooks + bundled add-skill / publish-repo skills
.claude-plugin/          # plugin + marketplace manifests (makes this repo installable)
.local/                  # gitignored working area: sources, research, PROMPT.md
```

| To | Start with |
| --- | --- |
| Propose or change a skill | [CONTRIBUTING.md](CONTRIBUTING.md): the skill-proposal process and the PR checklist. The bundled `add-skill` skill walks the eval-first workflow in [docs/skill-authoring.md](docs/skill-authoring.md) |
| Change this README or its visuals | [docs/readme-standard.md](docs/readme-standard.md) for the shape, [assets/README.md](assets/README.md) to re-render |
| Ask a question or report a bug | [SUPPORT.md](SUPPORT.md) and the [issue templates](../../issues/new/choose) |
| Report a security concern | [SECURITY.md](SECURITY.md), never a public issue |
| Know the ground rules | [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) |

## License

[MIT](LICENSE) © 2026 Paldom
