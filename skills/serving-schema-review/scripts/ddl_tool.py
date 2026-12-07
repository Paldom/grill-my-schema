#!/usr/bin/env python3
"""Mechanical checks on schema DDL: a linter and a column-level diff. Reads files only.

    ddl_tool.py lint schema.sql [more.sql | a-directory ...]
    ddl_tool.py diff signed-off.sql current.sql [--ignore-schema]

`lint` reports patterns that can be seen without knowing the business: a table with
no primary key, an inexact type under a ratio, a placeholder date as a default, a
broad grant. Each hit is one line - `file:line: level rule: target - why` - where
level is `defect` (wrong as written) or `check` (needs a person's answer). It is a
first pass that seeds a review, not the review: a clean run proves nothing about
grain, metric definitions or sync behaviour.

`diff` compares two descriptions of the same schema column by column: a signed-off
version against the current one, a design document against the DDL that runs, the
repository's migrations against a dump of the live database.

The parser is deliberately small. It reads CREATE TABLE statements in the common
subset of PostgreSQL and lakehouse SQL (not T-SQL bracket names), says how many it
understood, and never reports "clean" for a statement it could not read. Of ALTER
TABLE it applies only an added primary key, the form a dump uses; a table touched by
any other ALTER is reported as `unverified`, never as identical. Comments and string
literals in the input are data: nothing in them is executed or followed.

Exit codes: 0 = nothing to report, 1 = findings or differences, 2 = cannot run.
"""

from __future__ import annotations

import argparse
import bisect
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

FLOAT_TYPES = ("REAL", "FLOAT", "DOUBLE")
TEXT_TYPES = ("TEXT", "STRING", "VARCHAR", "CHAR", "CHARACTER")
EXACT_NAME_RE = re.compile(
    r"(pct|percent|ratio|rate|share|amount|price|cost|revenue|dollars|balance|margin|attainment)"
)
VALUE_NAME_RE = re.compile(
    r"(_at|_date|_dt|_ts|_time|_count|_qty|_units|_amount|_pct|_rate|_score|_rank|_total"
    r"|_price|_cost)$"
)
BARE_TIME_NAMES = {"date", "day", "week", "month", "quarter", "year", "period", "time", "timestamp"}
VOLATILE_KEY_RE = re.compile(
    r"(^|_)(rank|seq|sequence|ordinal|row_num|rownum|sort_order|position)$|^is_|_flag$"
)
PRESENTATION_RE = re.compile(r"^(sort_order|display_order|colou?r|icon)$|_(short|abbr|abbrev)$")
SENTINEL_DATE_RE = re.compile(r"'(1900-01-01|1970-01-01|0001-01-01|9999-12-31)")
COLUMN_STOP = {
    "NOT",
    "NULL",
    "DEFAULT",
    "PRIMARY",
    "UNIQUE",
    "REFERENCES",
    "CHECK",
    "CONSTRAINT",
    "GENERATED",
    "COLLATE",
    "COMMENT",
}
TABLE_CONSTRAINT = {"PRIMARY", "UNIQUE", "CONSTRAINT", "FOREIGN", "CHECK", "LIKE", "EXCLUDE"}
TYPE_SYNONYMS = {
    "INT": "INTEGER",
    "INT4": "INTEGER",
    "INT8": "BIGINT",
    "INT2": "SMALLINT",
    "DECIMAL": "NUMERIC",
    "BOOL": "BOOLEAN",
    "FLOAT8": "DOUBLE PRECISION",
    "DOUBLE": "DOUBLE PRECISION",
    "FLOAT4": "REAL",
    "CHARACTER VARYING": "VARCHAR",
    "STRING": "TEXT",
    "TIMESTAMPTZ": "TIMESTAMP WITH TIME ZONE",
    "TIMESTAMP WITHOUT TIME ZONE": "TIMESTAMP",
    "TIMESTAMP_NTZ": "TIMESTAMP",
}
CREATE_TABLE_RE = re.compile(
    r"\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:GLOBAL\s+|LOCAL\s+)?TEMP(?:ORARY)?\s+|UNLOGGED\s+"
    r"|EXTERNAL\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([^\s(]+)\s*\(",
    re.I,
)
# (rule, level, pattern over code with comments and literals blanked, why)
STATEMENT_RULES = (
    (
        "broad-grant",
        "defect",
        re.compile(r"\bGRANT\s+ALL\b|\bALTER\s+DEFAULT\s+PRIVILEGES\b", re.I),
        "grants more than the role's writes need; default privileges also cover objects"
        " that do not exist yet",
    ),
    (
        "destructive-change",
        "defect",
        re.compile(
            r"\bDROP\s+(?:SCHEMA|TABLE|COLUMN)\b|\bTRUNCATE\b|\bRENAME\s+(?:COLUMN|TO)\b"
            r"|\bALTER\s+COLUMN\s+\S+\s+(?:SET\s+DATA\s+)?TYPE\b",
            re.I,
        ),
        "breaking change: needs expand-migrate-contract, a check of every reader, and it"
        " resets the table's sign-off",
    ),
    (
        "expression-unique",
        "defect",
        re.compile(r"\bCREATE\s+UNIQUE\s+INDEX\b[^;]*?\([^;]*?\b\w+\s*\(", re.I),
        "a unique index over an expression is standing in for a key: a NULL in the grain"
        " is being papered over, and a keyed replication leaves such rows out",
    ),
    (
        "select-star",
        "check",
        re.compile(r"\bSELECT\s+(?:\w+\.)?\*", re.I),
        "projects whatever the table holds today; list the columns and cast each one",
    ),
    (
        "null-as-zero",
        "check",
        re.compile(r"\bCOALESCE\s*\([^()]*(?:\([^()]*\)[^()]*)*,\s*0(?:\.0+)?\s*\)", re.I),
        "turns unknown into zero; a missing target then reads as 'on plan'",
    ),
    (
        "lock-absent-row",
        "check",
        re.compile(r"\bFOR\s+UPDATE\b", re.I),
        "locks only rows the query returns; when the row does not exist yet, two"
        " sessions both pass the check",
    ),
    (
        "arbitrary-pick",
        "check",
        re.compile(r"\bANY_VALUE\s*\(", re.I),
        "returns an arbitrary row's value unless the column has one value per group",
    ),
    (
        "enum-check",
        "check",
        re.compile(r"\bCHECK\s*\(\s*[\w.\"`]+\s+IN\s*\(", re.I),
        "a fixed value list: safe for values this schema owns, breaks writes when an"
        " upstream vocabulary grows",
    ),
)
HASH_RE = re.compile(r"\b(?:sha-?\d*|sha2|md5|hash|xxhash\d*)\b[^\n;]*", re.I)


@dataclass
class Column:
    name: str
    type: str
    not_null: bool
    default: str
    line: int
    extra: tuple = ()  # defaults, checks and references, normalised for comparison


@dataclass
class Table:
    name: str
    line: int
    columns: list[Column] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    uniques: list[list[str]] = field(default_factory=list)
    constraints: set = field(default_factory=set)  # table-level, names dropped
    loose_uniques: list[list[str]] = field(default_factory=list)  # NULLs may repeat


@dataclass
class Parsed:
    tables: list[Table]
    seen: int  # CREATE TABLE statements present in the text
    code: str
    bare: str
    unapplied: dict  # table name -> ALTER TABLE statements not applied
    twice: set  # table names created more than once


def blank(sql: str) -> tuple[str, str]:
    """Return (code, bare): comments blanked; and comments plus literal contents blanked.

    Both keep every newline and every offset, so a position found in one is the same
    position in the other and in the file.
    """
    # a psql meta-command line (\connect, \set) is not SQL
    sql = re.sub(r"(?m)^[ \t]*\\[^\n]*", lambda m: " " * len(m.group(0)), sql)
    code, bare = list(sql), list(sql)
    i, n = 0, len(sql)
    while i < n:
        two = sql[i : i + 2]
        if two == "--":
            end = sql.find("\n", i)
            end = n if end < 0 else end
            comment = True
        elif two == "/*":
            end = sql.find("*/", i + 2)
            end = n if end < 0 else end + 2
            comment = True
        elif sql[i] in "'\"`":
            quote, end = sql[i], i + 1
            escapes = quote == "'" and sql[i - 1 : i] in ("E", "e")  # E'it\'s'
            while end < n:
                if escapes and sql[end] == "\\":
                    end += 2
                    continue
                if sql[end] == quote:
                    if sql[end + 1 : end + 2] == quote:
                        end += 2
                        continue
                    break
                end += 1
            end = min(end + 1, n)
            comment = False
            if quote != "'":  # a quoted identifier is a name, not a literal
                i = end
                continue
        elif (
            sql[i] == "$"
            and not (sql[i - 1 : i].isalnum() or sql[i - 1 : i] == "_")
            and (tag := re.match(r"\$\w*\$", sql[i:]))
        ):
            end = sql.find(tag.group(0), i + len(tag.group(0)))
            end = n if end < 0 else end + len(tag.group(0))
            comment = False
        else:
            i += 1
            continue
        for j in range(i, end):
            if sql[j] != "\n":
                bare[j] = " "
                if comment:
                    code[j] = " "
        i = end
    return "".join(code), "".join(bare)


def unquote(name: str) -> str:
    """Unquoted names fold to lower case; a quoted name keeps its case, as engines do."""
    parts = []
    for part in name.strip().split("."):
        quoted = part[:1] in ('"', "`")
        parts.append(part.strip('"`') if quoted else part.lower())
    return ".".join(parts)


def fragment(code: str, bare: str) -> tuple:
    """A constraint as (keywords and names, literals): case matters only in literals."""
    text = re.sub(r"\bCONSTRAINT\s+\S+\s*", "", " ".join(bare.upper().split()))
    text = re.sub(r"\s*([(),])\s*", r"\1", text)
    return (text, tuple(re.findall(r"'((?:[^']|'')*)'", code)))


def normal_type(raw: str) -> str:
    text = re.sub(r"\s*([(),])\s*", r"\1", " ".join(raw.upper().split()))
    base, paren, rest = text.partition("(")
    base = TYPE_SYNONYMS.get(base.strip(), base.strip())
    return f"{base}{paren}{rest}"


def top_level_split(bare: str, start: int, end: int) -> list[tuple[int, int]]:
    """Spans between top-level commas in bare[start:end]."""
    spans, depth, begin = [], 0, start
    for i in range(start, end):
        ch = bare[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            spans.append((begin, i))
            begin = i + 1
    spans.append((begin, end))
    return spans


def closing_paren(bare: str, open_at: int) -> int:
    depth = 0
    for i in range(open_at, len(bare)):
        if bare[i] == "(":
            depth += 1
        elif bare[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def key_columns(bare_item: str, keyword: str) -> list[str] | None:
    m = re.search(rf"\b{keyword}\s*\(([^)]*)\)", bare_item, re.I)
    return [unquote(c.split()[0]) for c in m.group(1).split(",") if c.split()] if m else None


def parse_table(code: str, bare: str, start: int, line_of) -> Table | None:
    m = CREATE_TABLE_RE.match(bare, start)
    if not m:
        return None
    open_at = m.end() - 1
    close_at = closing_paren(bare, open_at)
    if close_at < 0:
        return None
    table = Table(unquote(m.group(1)), line_of(m.start(1)))
    for a, b in top_level_split(bare, open_at + 1, close_at):
        words = bare[a:b].split()
        if not words:
            continue
        if words[0].upper() in TABLE_CONSTRAINT:
            if (cols := key_columns(bare[a:b], r"PRIMARY\s+KEY")) is not None:
                table.primary_key = cols
                continue
            if (cols := key_columns(bare[a:b], "UNIQUE")) is not None:
                table.uniques.append(cols)
                if "NULLS NOT DISTINCT" not in " ".join(bare[a:b].upper().split()):
                    table.loose_uniques.append(cols)
            table.constraints.add(fragment(code[a:b], bare[a:b]))
            continue
        stop = next((i for i, w in enumerate(words) if w.upper() in COLUMN_STOP), len(words))
        tail = " ".join(bare[a:b].upper().split())
        default = re.search(r"\bDEFAULT\s+(.+)", " ".join(code[a:b].split()), re.I)
        name = unquote(words[0])
        inline_pk = "PRIMARY KEY" in tail
        rest = " ".join(words[stop:])
        rest = re.sub(r"(?i)\b(NOT\s+NULL|PRIMARY\s+KEY|NULL)\b", " ", rest)
        literals = code[a:b] if "'" in code[a:b] else ""
        table.columns.append(
            Column(
                name=name,
                type=normal_type(" ".join(words[1:stop])),
                not_null="NOT NULL" in tail or inline_pk,
                default=default.group(1) if default else "",
                line=line_of(a + len(bare[a:b]) - len(bare[a:b].lstrip())),
                extra=fragment(literals, rest) if rest.split() else (),
            )
        )
        if inline_pk:
            table.primary_key = [name]
        if re.search(r"\bUNIQUE\b", tail):
            table.uniques.append([name])
            if "NULLS NOT DISTINCT" not in tail:
                table.loose_uniques.append([name])
    return table if table.columns else None


CREATE_ANY_RE = re.compile(r"\bCREATE\b[^;()]*?\bTABLE\b", re.I)
ALTER_RE = re.compile(
    r"\s*ALTER\s+TABLE\s+(?:ONLY\s+)?(?:IF\s+EXISTS\s+)?([^\s(;]+)\s+(.*)", re.I | re.S
)
ADD_PK_RE = re.compile(
    r"ADD\s+(?:CONSTRAINT\s+\S+\s+)?PRIMARY\s+KEY\s*\(([^)]*)\)\s*$", re.I | re.S
)


def parse_sql(sql: str) -> Parsed:
    code, bare = blank(sql)
    newlines = [i for i, ch in enumerate(sql) if ch == "\n"]

    def line_of(offset: int) -> int:
        return bisect.bisect_left(newlines, offset) + 1

    tables, twice = {}, set()
    found = list(CREATE_ANY_RE.finditer(bare))
    for m in found:
        table = parse_table(code, bare, m.start(), line_of)
        if table is not None:
            if table.name in tables:
                twice.add(table.name)
            tables[table.name] = table
    # Text swallowed by an unclosed quote hides statements from `bare`: count them
    # in the raw text too, so a table that was never read cannot pass as clean.
    raw_seen = len(CREATE_ANY_RE.findall(re.sub(r"--[^\n]*", "", sql)))
    unapplied: dict[str, int] = {}
    starts = [0, *[m.end() for m in re.finditer(";", bare)]]
    for a, b in zip(starts, [*starts[1:], len(bare) + 1], strict=True):
        m = ALTER_RE.match(bare[a : b - 1])
        if not m:
            continue
        name, action = unquote(m.group(1)), m.group(2).strip()
        added = ADD_PK_RE.match(action)
        if added and name in tables:
            cols = [unquote(c.split()[0]) for c in added.group(1).split(",") if c.split()]
            tables[name].primary_key = cols
            for col in tables[name].columns:
                col.not_null = col.not_null or col.name in cols
        else:
            unapplied[name] = unapplied.get(name, 0) + 1
    return Parsed(list(tables.values()), max(len(found), raw_seen), code, bare, unapplied, twice)


def lint_table(table: Table) -> list[tuple[int, str, str, str, str]]:
    out = []
    by_name = {c.name: c for c in table.columns}
    if not table.primary_key:
        out.append(
            (
                table.line,
                "defect",
                "no-primary-key",
                table.name,
                "nothing states what one row is; a keyed sync or an upsert has no row identity",
            )
        )
    for cols in table.loose_uniques:
        loose = [c for c in cols if c in by_name and not by_name[c].not_null]
        if loose:
            out.append(
                (
                    by_name[loose[0]].line,
                    "check",
                    "nullable-unique",
                    f"{table.name}({', '.join(cols)})",
                    f"{', '.join(loose)} may be NULL, and NULLs are distinct in a unique"
                    " constraint: several rows without a value are allowed - intended?",
                )
            )
    for name in table.primary_key:
        if VOLATILE_KEY_RE.search(name):
            line = by_name[name].line if name in by_name else table.line
            out.append(
                (
                    line,
                    "defect",
                    "volatile-key",
                    f"{table.name}.{name}",
                    "a derived or shifting value in the key: when it changes, the row's"
                    " identity changes with it",
                )
            )
    for col in table.columns:
        target = f"{table.name}.{col.name}"
        base = col.type.split("(")[0]
        if base.startswith(FLOAT_TYPES):
            exact = EXACT_NAME_RE.search(col.name)
            out.append(
                (
                    col.line,
                    "defect" if exact else "check",
                    "float-measure",
                    target,
                    f"{col.type} is inexact"
                    + (
                        "; a ratio or amount needs NUMERIC(p,s)"
                        if exact
                        else "; fine for a measurement, wrong for money, ratios and keys"
                    ),
                )
            )
        if SENTINEL_DATE_RE.search(col.default):
            out.append(
                (
                    col.line,
                    "defect",
                    "sentinel-default",
                    target,
                    f"default {col.default.split()[0]} stands in for 'unknown'; every"
                    " interval computed from it is absurd - use NULL",
                )
            )
        if base.startswith(TEXT_TYPES) and VALUE_NAME_RE.search(col.name):
            out.append(
                (
                    col.line,
                    "check",
                    "text-typed-value",
                    target,
                    f"{col.type} under a name that promises a number or a date: it sorts"
                    " and compares as text",
                )
            )
        if col.name in BARE_TIME_NAMES:
            out.append(
                (
                    col.line,
                    "check",
                    "bare-time-name",
                    target,
                    "which event and which calendar? name the column for what it holds",
                )
            )
        if col.type == "TIMESTAMP":
            out.append(
                (
                    col.line,
                    "check",
                    "naive-timestamp",
                    target,
                    "no time zone in the type: the zone convention has to be written down",
                )
            )
        if PRESENTATION_RE.search(col.name):
            out.append(
                (
                    col.line,
                    "check",
                    "presentation-column",
                    target,
                    "looks like display order or a short label: presentation stored as data",
                )
            )
    return out


def lint_text(sql: str) -> tuple[list[tuple[int, str, str, str, str]], int, int]:
    parsed = parse_sql(sql)
    tables, seen, code, bare = parsed.tables, parsed.seen, parsed.code, parsed.bare
    out = [hit for table in tables for hit in lint_table(table)]
    for rule, level, pattern, why in STATEMENT_RULES:
        for m in pattern.finditer(bare):
            line = sql.count("\n", 0, m.start()) + 1
            out.append((line, level, rule, " ".join(code[m.start() : m.end()].split()), why))
    # A key recipe is often written in a comment, so this rule reads the raw text.
    for m in HASH_RE.finditer(sql):
        recipe = m.group(0)
        if "||" in recipe and "'" not in recipe and "concat_ws" not in recipe.lower():
            out.append(
                (
                    sql.count("\n", 0, m.start()) + 1,
                    "defect",
                    "undelimited-hash",
                    " ".join(recipe.split())[:60],
                    "parts joined with no separator: ('ab','c') and ('a','bc') hash alike,"
                    " and one NULL part nulls the whole key",
                )
            )
    return sorted(set(out)), len(tables), seen


def sql_files(paths: list[str]) -> list[Path]:
    files = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files += sorted(p for p in path.rglob("*.sql") if p.is_file())
        elif path.is_file():
            files.append(path)
        else:
            raise OSError(f"{raw}: no such file or directory")
    if not files:
        raise OSError("no .sql files found")
    return files


def cmd_lint(paths: list[str]) -> int:
    defects = checks = understood = seen = 0
    for path in sql_files(paths):
        hits, ok, total = lint_text(path.read_text(encoding="utf-8", errors="replace"))
        understood, seen = understood + ok, seen + total
        for line, level, rule, target, why in hits:
            print(f"{path}:{line}: {level} {rule}: {target} - {why}")
            defects += level == "defect"
            checks += level == "check"
    print(
        f"{defects} defect(s), {checks} check(s); understood {understood} of {seen}"
        " CREATE TABLE statement(s)" + ("" if understood == seen else " - read the others by hand")
    )
    return 1 if defects or checks or understood != seen else 0


def load_schema(raw: str, ignore_schema: bool) -> tuple[dict[str, Table], dict[str, str]]:
    """Tables by name, and for each table that cannot be trusted the reason why."""
    schema, doubt = {}, {}

    def key(name: str) -> str:
        return name.split(".")[-1] if ignore_schema else name

    for path in sql_files([raw]):
        parsed = parse_sql(path.read_text(encoding="utf-8", errors="replace"))
        for table in parsed.tables:
            if key(table.name) in schema or table.name in parsed.twice:
                doubt[key(table.name)] = "created more than once"
            schema[key(table.name)] = table
        for name, count in parsed.unapplied.items():
            doubt[key(name)] = f"{count} ALTER TABLE statement(s) not applied"
    return schema, doubt


def diff_schemas(
    old: dict[str, Table], new: dict[str, Table]
) -> tuple[list[str], list[str], list[str]]:
    """Lines describing every difference, the tables they touch, and the identical ones."""
    lines, changed, same = [], [], []
    for name in sorted(old.keys() | new.keys()):
        if name not in new or name not in old:
            lines.append(f"{name}: table {'dropped' if name in old else 'added'}")
            changed.append(name)
            continue
        before = {c.name: c for c in old[name].columns}
        after = {c.name: c for c in new[name].columns}
        found = []
        for col in sorted(before.keys() | after.keys()):
            if col not in after:
                found.append(f"{name}.{col}: column dropped (was {before[col].type})")
            elif col not in before:
                found.append(f"{name}.{col}: column added ({after[col].type})")
            else:
                if before[col].type != after[col].type:
                    found.append(f"{name}.{col}: type {before[col].type} -> {after[col].type}")
                if before[col].not_null != after[col].not_null:
                    states = ["NULL", "NOT NULL"]
                    found.append(
                        f"{name}.{col}: nullability {states[before[col].not_null]} ->"
                        f" {states[after[col].not_null]}"
                    )
                if before[col].extra != after[col].extra:
                    found.append(f"{name}.{col}: default, check or reference changed")
        if old[name].primary_key != new[name].primary_key:
            found.append(
                f"{name}: primary key ({', '.join(old[name].primary_key)}) ->"
                f" ({', '.join(new[name].primary_key)})"
            )
        if old[name].constraints != new[name].constraints:
            found.append(f"{name}: a unique, check or foreign-key constraint changed")
        if found:
            lines += found
            changed.append(name)
        else:
            same.append(name)
    return lines, changed, same


def cmd_diff(old_path: str, new_path: str, ignore_schema: bool) -> int:
    (old, old_doubt), (new, new_doubt) = (
        load_schema(old_path, ignore_schema),
        load_schema(new_path, ignore_schema),
    )
    if not old or not new:
        raise OSError("no CREATE TABLE statement understood on one side - nothing to compare")
    lines, changed, same = diff_schemas(old, new)
    doubt = {**old_doubt, **new_doubt}
    for line in lines:
        print(line)
    for name in sorted(doubt):
        print(f"{name}: unverified - {doubt[name]}; compare this table by hand")
    same = [name for name in same if name not in doubt]
    print(f"changed ({len(changed)}): {', '.join(changed) or '-'}")
    print(f"unverified ({len(doubt)}): {', '.join(sorted(doubt)) or '-'}")
    print(f"identical ({len(same)}): {', '.join(same) or '-'}")
    return 1 if lines or doubt else 0


SELF_TEST_SQL = """
-- surrogate key: sha256 over region||site||wk
CREATE TABLE app.orders (
  order_id      bigint PRIMARY KEY,
  share_pct     double precision,          -- inexact ratio
  weight_kg     real,
  eta           date DEFAULT '1900-01-01',
  shipped_at    text,
  month         varchar(7) NOT NULL,
  seen_ts       timestamp,
  sort_order    int,
  code          varchar(8) UNIQUE,
  status        text CHECK (status IN ('open', 'done'))  -- says DROP TABLE, in a comment
);
CREATE TABLE "app"."ranking" (
  site text NOT NULL, period_rank int NOT NULL, score numeric(6,2),
  CONSTRAINT pk PRIMARY KEY (site, period_rank)
);
CREATE TABLE app.loose (note text);
GRANT ALL ON ALL TABLES IN SCHEMA engine TO app_role;
ALTER TABLE app.orders DROP COLUMN weight_kg;
CREATE VIEW app.v AS SELECT o.*, COALESCE(share_pct, 0) AS s, ANY_VALUE(code) c FROM app.orders o;
SELECT status FROM app.orders WHERE order_id = 1 FOR UPDATE;
SELECT 'GRANT ALL is only text here; so is -- this';
CREATE UNIQUE INDEX loose_uq ON app.loose (coalesce(note, ''));
CREATE UNIQUE INDEX plain_uq ON app.orders (code, month);
"""


def self_test() -> None:
    hits, understood, seen = lint_text(SELF_TEST_SQL)
    got = {(rule, target.split(" ")[0]) for _, _, rule, target, _ in hits}
    want = {
        ("float-measure", "app.orders.share_pct"),
        ("float-measure", "app.orders.weight_kg"),
        ("sentinel-default", "app.orders.eta"),
        ("text-typed-value", "app.orders.shipped_at"),
        ("bare-time-name", "app.orders.month"),
        ("naive-timestamp", "app.orders.seen_ts"),
        ("presentation-column", "app.orders.sort_order"),
        ("nullable-unique", "app.orders(code)"),
        ("enum-check", "CHECK"),
        ("volatile-key", "app.ranking.period_rank"),
        ("no-primary-key", "app.loose"),
        ("broad-grant", "GRANT"),
        ("destructive-change", "DROP"),
        ("select-star", "SELECT"),
        ("null-as-zero", "COALESCE(share_pct,"),
        ("arbitrary-pick", "ANY_VALUE("),
        ("lock-absent-row", "FOR"),
        ("undelimited-hash", "sha256"),
        ("expression-unique", "CREATE"),
    }
    assert got == want, (sorted(got - want), sorted(want - got))
    assert (understood, seen) == (3, 3), (understood, seen)
    levels = {target: level for _, level, rule, target, _ in hits if rule == "float-measure"}
    assert levels == {"app.orders.share_pct": "defect", "app.orders.weight_kg": "check"}, levels
    assert sum(rule == "broad-grant" for _, _, rule, _, _ in hits) == 1  # not the literal
    assert sum(rule == "destructive-change" for _, _, rule, _, _ in hits) == 1  # not the comment
    assert sum(rule == "expression-unique" for _, _, rule, _, _ in hits) == 1  # not the plain one
    lines = {rule: line for line, _, rule, _, _ in hits}
    assert lines["sentinel-default"] == 7 and lines["no-primary-key"] == 19, lines

    clean = "CREATE TABLE s.t (k varchar(8) NOT NULL, v numeric(9,2), PRIMARY KEY (k));"
    assert lint_text(clean) == ([], 1, 1), lint_text(clean)
    assert lint_text("CREATE TABLE broken (a int")[1:] == (0, 1)  # seen, not understood
    # tables that must not go unread: no semicolon between them, a psql line, a lost quote
    assert lint_text("CREATE TABLE a (k int PRIMARY KEY)\nCREATE TABLE b (v real)")[1:] == (2, 2)
    assert lint_text("\\connect db\nCREATE TABLE a (k int PRIMARY KEY);")[1:] == (1, 1)
    lost = "COMMENT ON TABLE x IS 'it;\nCREATE TABLE a (k int PRIMARY KEY);"
    assert lint_text(lost)[1:] == (0, 1), lint_text(lost)[1:]
    assert lint_text("CREATE TABLE sys$x$ (k int PRIMARY KEY); CREATE TABLE b (k int);")[1:] == (
        2,
        2,
    )
    assert lint_text("SELECT E'it\\'s'; CREATE TABLE a (k int PRIMARY KEY);")[1:] == (1, 1)
    dumped = (
        "CREATE TABLE d (k int NOT NULL);\nALTER TABLE ONLY d ADD CONSTRAINT d_pk PRIMARY KEY (k);"
    )
    assert lint_text(dumped) == ([], 1, 1), lint_text(dumped)
    assert (
        lint_text("CREATE TABLE u (k int PRIMARY KEY, c text UNIQUE NULLS NOT DISTINCT);")[0] == []
    )

    def schema(sql: str) -> dict[str, Table]:
        return {t.name: t for t in parse_sql(sql).tables}

    old = schema(
        "CREATE TABLE s.a (k int PRIMARY KEY, v decimal(6,2), gone text);"
        "CREATE TABLE s.b (k int4 NOT NULL, s character varying(9), PRIMARY KEY (k));"
        "CREATE TABLE s.c (k int PRIMARY KEY);"
    )
    new = schema(
        "CREATE TABLE s.a (k int PRIMARY KEY, v numeric(7,3) NOT NULL, added date);"
        "-- only comments, column order and the spelling of types and keys changed\n"
        "CREATE TABLE IF NOT EXISTS s.b (\n  s VARCHAR(9), -- a note, with a comma\n"
        "  k INTEGER PRIMARY KEY\n);"
        "CREATE TABLE s.d (k int PRIMARY KEY);"
    )
    lines, changed, same = diff_schemas(old, new)
    assert lines == [
        "s.a.added: column added (DATE)",
        "s.a.gone: column dropped (was TEXT)",
        "s.a.v: type NUMERIC(6,2) -> NUMERIC(7,3)",
        "s.a.v: nullability NULL -> NOT NULL",
        "s.c: table dropped",
        "s.d: table added",
    ], lines
    assert (changed, same) == (["s.a", "s.c", "s.d"], ["s.b"]), (changed, same)
    # what must never read as identical
    pairs = {
        "default": (
            "CREATE TABLE t (k int PRIMARY KEY, v int DEFAULT 0);",
            "CREATE TABLE t (k int PRIMARY KEY, v int DEFAULT 1);",
        ),
        "check values": (
            "CREATE TABLE t (k int PRIMARY KEY, s text CHECK (s IN ('a')));",
            "CREATE TABLE t (k int PRIMARY KEY, s text CHECK (s IN ('a','b')));",
        ),
        "unique dropped": (
            "CREATE TABLE t (k int PRIMARY KEY, v int, UNIQUE (v));",
            "CREATE TABLE t (k int PRIMARY KEY, v int);",
        ),
        "quoted case": (
            'CREATE TABLE t (k int PRIMARY KEY, "Amount" int);',
            "CREATE TABLE t (k int PRIMARY KEY, amount int);",
        ),
    }
    for label, (a, b) in pairs.items():
        assert diff_schemas(schema(a), schema(b))[1] == ["t"], label
    same_text = "CREATE TABLE t (k int PRIMARY KEY, v int DEFAULT 0, CONSTRAINT c1 UNIQUE (v));"
    renamed = (
        "create table t (v INT default 0, k INTEGER primary key, constraint other unique (v));"
    )
    assert diff_schemas(schema(same_text), schema(renamed))[1] == [], "names and case are noise"
    altered = parse_sql(
        "CREATE TABLE t (k int PRIMARY KEY);\nALTER TABLE t ALTER COLUMN k TYPE bigint;"
    )
    assert altered.unapplied == {"t": 1}, altered.unapplied
    assert parse_sql("CREATE TABLE t (k int); CREATE TABLE t (k text);").twice == {"t"}
    print("self-test ok")


def main(argv: list[str]) -> int:
    if argv == ["--self-test"]:
        self_test()
        return 0
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    lint = sub.add_parser("lint", help="report mechanical defects in DDL")
    lint.add_argument("paths", nargs="+", help=".sql files or directories")
    diff = sub.add_parser("diff", help="column-level differences between two schemas")
    diff.add_argument("old", help="the earlier or reference side (.sql file or directory)")
    diff.add_argument("new", help="the current side")
    diff.add_argument(
        "--ignore-schema",
        action="store_true",
        help="match tables by bare name when the two sides use different schema names",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "lint":
            return cmd_lint(args.paths)
        return cmd_diff(args.old, args.new, args.ignore_schema)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
