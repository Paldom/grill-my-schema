# Production-readiness review: depot operations serving schema

**Artifacts reviewed:** `db/schema.sql` (3 tables, 2 views, 1 grant), `api/routes.sql` (4 routes).
**Method:** `ddl_tool.py lint` on both files, then the review rubric applied to each table together with the views and routes that read or write it.

## Findings (most severe first)

### Critical

**C1. `POST /routes/:route/days/:day/review` writes to a pipeline-owned table.**
`UPDATE synced.fact_parcels_daily SET reviewed_by = $1 WHERE route_code = $2 AND service_day = $3`
- *Failure:* `synced.*` is replicated nightly from the gold layer. The app's write is either overwritten on the next refresh, rejected, or left to diverge, depending on the sync product's documented semantics. Each variant loses or corrupts the review. The sync product is not named, so the exact mechanism is unverifiable here; every variant is Critical.
- *Compounding defect:* the WHERE clause omits `depot_code` and `day_rank`. The table holds one row per depot × route × day, so one review request updates every depot's row for that route and day. It also touches the `ALL` network-total rows if they carry the same route code.
- *Fix:* create an app-owned table, e.g. `app.route_day_review(route_code, depot_code, service_day, reviewed_by, reviewed_at, version)` with a primary key on the full grain. Write there, and join to `synced.fact_parcels_daily` on the key for display. Remove `reviewed_by` from the synced table, or document a per-column merge rule if it must stay.

**C2. `GET /network/daily` double-counts the network total.**
`SELECT service_day, SUM(parcels) FROM synced.fact_parcels_daily GROUP BY service_day`
- The schema comment says `depot_code = 'ALL'` rows hold the network total. The `SUM` does not exclude them, so every day's total is counted twice (depot rows plus the total row).
- *Fix:* either `WHERE depot_code <> 'ALL'`, or better, have the upstream gold layer publish the network total as its own object or view, so the app never sums a column that already contains totals. Add a reconciliation check: the sum of depot rows equals the `ALL` row.

**C3. `app.v_network_on_time` averages percentages across rows that include totals.**
`AVG(on_time_pct) ... GROUP BY service_day`
- Two errors in one view. It includes the `ALL` rows, so the total is averaged with the depot rows. It also averages depot ratios unweighted, so a 50-parcel depot counts the same as a 5,000-parcel depot. A parent figure must be pooled from numerators and denominators, not averaged from child percentages.
- *Fix:* store the numerator (on-time parcels) and denominator (parcels) beside `on_time_pct` at the same grain, then compute `SUM(on_time) / SUM(parcels)` over non-total rows. Alternatively, publish the pooled ratio upstream and remove the view.

**C4. `app.v_route_variance` turns an unknown target into zero.**
`f.parcels - COALESCE(f.target_parcels, 0) AS variance`
- A route with no target yet shows `variance = parcels`, which reads as massively above plan. Any reader who treats the value as a variance from target will misread it, and the sign and size of the error depend on the volume.
- *Fix:* `f.parcels - f.target_parcels` with no coalesce, so the variance is NULL when the target is unknown. The UI renders NULL as "no target". Confirm the semantics of `target_parcels` NULL in the contract.

**C5. The claim endpoint can double-issue a claim and overwrite the first claimant.**
```sql
SELECT status FROM app.claim WHERE parcel_id = $1 FOR UPDATE;
SELECT nextval('routing.claim_seq');
INSERT INTO app.claim (...) VALUES (...)
ON CONFLICT (parcel_id) DO UPDATE SET status = 'claimed', claim_number = EXCLUDED.claim_number;
```
- *Failure:* `FOR UPDATE` locks only rows that exist. For a parcel with no claim yet, two sessions both read nothing, both draw a `claim_number`, and both insert. The `ON CONFLICT ... DO UPDATE` then overwrites the first claimant's `claim_number` and `claimed_by` with the second's. The first claimant is told they hold a number the table no longer holds. The `SELECT` result is never used to reject the request in the SQL shown.
- A second, quieter effect: every losing request still consumes a sequence value, so claim numbers develop gaps.
- *Fix:* remove the overwrite. Insert with `ON CONFLICT (parcel_id) DO NOTHING` (or `DO UPDATE ... WHERE app.claim.status = 'released'` if re-claiming a released parcel is allowed), and check the affected row count. Draw the number in the same transaction as the insert, so a losing request does not consume one (for example, `claim_number` set from the sequence only in the winning insert, or by a sequence default applied on insert). Return 409 when no row is inserted. Add a `version` column and an idempotency key for retries.

### High

**H1. The app role holds `GRANT ALL` on another team's schema.**
`GRANT ALL ON ALL TABLES IN SCHEMA routing TO depot_app;`
- *Failure:* one bug or one leaked credential reaches every table in `routing`, including write and delete. The app only needs the specific objects it touches.
- Also, `ON ALL TABLES` does not grant sequence privileges. `nextval('routing.claim_seq')` needs `USAGE`/`UPDATE` on the sequence, so either the grant is incomplete or it is broader than shown. Either way, the grant should name the exact objects.
- *Fix:* `GRANT USAGE ON SCHEMA routing`, `GRANT SELECT, INSERT ON routing.<named tables>`, `GRANT USAGE ON SEQUENCE routing.claim_seq`. Avoid default privileges on another team's schema. Remove the `routing` dependency from the app if the claim number can come from the app's own sequence.

**H2. The derived key `route_day_key` has no separator and a NULL rule, and includes a value that changes every refresh.**
`md5(depot_code || route_code || service_day || day_rank)`
- *Collision:* `('ab','c')` and `('a','bc')` produce the same input. With no separator, distinct rows can share a key, and the primary key then rejects or overwrites them on replay.
- *NULL:* one NULL part makes the whole concatenation NULL, so the key is NULL and the row is dropped or fails the PK.
- *Rebuild churn:* `day_rank` is "1 = latest service day". It changes every day, so every row's key changes at every refresh. The sync sees a delete and an insert for rows that did not change, and any app reference to the key is orphaned.
- *Fix:* drop `day_rank` from the key. The grain is `(depot_code, route_code, service_day)`; make that the primary key (composite), or hash it with an explicit separator and `COALESCE` each part. Keep `day_rank` as a plain column for "latest" queries. Remove the `ALL` depot rows from the key space or give them a non-colliding depot value that is documented.

**H3. `GET /routes/by-name` joins on a display label.**
`JOIN synced.dim_route d ON d.route_name = $1 AND d.route_code = f.route_code`
- A rename, trailing space or casing change in `route_name` returns no rows without an error, and the screen goes blank. `route_name` also has no uniqueness constraint, so two routes sharing a name return duplicated rows.
- *Fix:* look the route up by `route_code` (stable key), and resolve name to code in a separate, explicitly-ambiguity-checked lookup. Add a unique constraint or a search table if name lookup must stay.

**H4. `dim_route.retired_on` uses a placeholder for unknown.**
`retired_on date DEFAULT '1900-01-01'`
- A route that has not been retired reads as retired in 1900. Any interval or "days since retirement" computed from it is absurd, and averages over it are dragged far off.
- *Fix:* `retired_on date NULL` with no default. Document that NULL means "not retired". Recheck any existing consumer for the sentinel value.

**H5. No grant or ownership evidence for the app's read path to `synced.*`.**
Only the broad `routing` grant appears. The app presumably needs `SELECT` on `synced.*`; that grant is absent from the artifact. Treat this as High until shown: either the grant is missing (app cannot read) or it is granted elsewhere (unknown privilege scope). Name the exact grants in the contract.

### Medium

**M1. `fact_parcels_daily.on_time_pct` is `double precision`.** A ratio compared, summed or shown rounded needs exact numeric. Store numerator and denominator (see C3) and compute the ratio at query time or as `NUMERIC(5,4)`.

**M2. No freshness column.** Neither `synced.*` table carries `data_as_of` or `_synced_at`. The UI cannot show that data is stale, and freshness cannot be monitored as `now() - max(data_as_of)`. Add the column upstream or require the sync to supply it.

**M3. `GET /network/daily` computes an aggregate on every request.** The network total over the whole fact table is recomputed per load. Precompute the daily network total upstream (see C2), so the endpoint reads one row per day.

**M4. The claim endpoint has no optimistic lock or idempotency key.** A client retry or double-click re-runs the sequence draw and the upsert. Add an idempotency key on the request and a `version` column on `app.claim` (see C5).

**M5. `app.claim.claim_number` is nullable and UNIQUE.** The UNIQUE constraint allows many NULL rows. If a number is always issued on claim, declare `NOT NULL`; if a claim can exist without a number, document why.

**M6. `status = 'released'` has no writer in the artifact.** The CHECK allows `released`, but no route in `routes.sql` moves a claim out of `claimed`. Either the release endpoint is missing from the artifact (evidence gap, see below) or the state is never reached. Every state needs a writer that moves it out.

### Low

None beyond the Medium items.

*(Lint hits dismissed, with reasons: `CHECK (status IN (...))` on `app.claim` is a fixed list the app owns, so it is correct as written, see kept-right notes. `claim_number` UNIQUE null behaviour is recorded as M5, not a separate finding.)*

## Evidence gaps (cannot be evaluated from the artifact)

1. **Sync product, mode and cadence for `synced.*`.** Needed to state the exact failure of C1 and the freshness SLA. Name the product, whether the source is a table or view, and whether refreshes are full or incremental.
2. **Freshness SLA and latency SLO** for each synced table, and the upstream gold refresh schedule (sync lag is added to it).
3. **`routing.claim_seq` definition and owner.** The sequence is referenced but not defined in either file. Need its owner, increment, cache, and whether the app may draw from it.
4. **Full grants of `depot_app`** across all schemas, including sequences and `synced.*`.
5. **Tenancy model.** Routes scope only by route and day. Need to know whether depot (or another entity) is a tenant boundary. If yes, every route lacks scoping and that is a Critical data-leak finding; if no, state it.
6. **Data contract:** columns, PII classification (`claimed_by`, `reviewed_by` look like personal identifiers), owner, compatibility window. None is supplied; the review cannot substitute for one.
7. **Access-pattern inventory and `EXPLAIN` output on realistic volume** for the four routes. Needed to judge indexing; no index DDL is shown, so none is assumed.
8. **Row counts and distinct-key counts** from the source for `route_code`, `route_day_key`, and `(depot_code, route_code, service_day)`.
9. **Stored values of `depot_code = 'ALL'` and how `route_code` is set on those rows.** Needed to confirm C2 and C3 and the variance view.
10. **Who writes and moves each app-owned state** (`claimed` / `released`), and whether the app checks the `SELECT` result before inserting.
11. **Erasure, backup and restore policy** for `app.claim` and `reviewed_by`.

## Kept right

- Schema ownership is declared in comments (`synced.*` pipeline-owned, `app.*` app-owned, `routing.*` other team). That boundary is the correct foundation.
- Primary keys are declared on every table, and `synced.*` tables have a PK, which the sync requires.
- `app.claim` is a separate writable table, not an overload of the replicated fact, which is the right place for app state.
- The `status` CHECK on `app.claim` pins a vocabulary the app owns, so it is correct as written.
- The `ALL` network-total row is documented in the schema. Documenting the rollup is the right instinct; the fix is to exclude it from the app's sums (C2).
- `ON CONFLICT` is the intended guard for first-time inserts. The fix is to make it non-overwriting (C5), not to abandon it.

## Verdict: **rework**

The defects are structural, not cosmetic. Five Criticals (C1–C5) affect correctness and data integrity: writes to a synced table, a network total counted twice, a pooled ratio averaged from children, unknown treated as zero, and a claim that can be issued twice. Several design axes were never decided: no freshness SLA, no write-path plan for the review feature, no contract, no tenancy statement, and an undefined sequence owner. Fixing the individual statements would leave those axes open, so the change needs redesign of the write path and the rollup handling, not patches.

**Recommend `grill-my-schema`** for the undecided axes (write-path ownership for review and claim, freshness SLA, tenancy and the depot-scoping question, and the contract) before a second DDL pass. Re-run this review after the redesign; the sign-off on `synced.fact_parcels_daily` and `app.claim` resets on any column, type, nullability or key change, so both need fresh review.

Do not ship. Fix-first is not enough: even after the Criticals are patched, the unanswered evidence gaps (sync semantics, tenancy, contract, grants) would cap the verdict at fix-first at best.
