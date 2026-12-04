# Terminal Unified Core Refactor

Status: P0 architecture and migration contract. This document is not evidence that code migration is complete.

## Goal

Make Terminal the only installed Amo runtime plugin. Merge the executable capabilities currently split across Finance, Relationship, Medical and Market into Terminal's `amo_core`, while preserving one shared cognitive data platform as an independent service/repository. The data platform is not a sixth AstrBot plugin and must not be copied into Terminal or replaced by a second local memory database.

The final runtime shape is:

- **Terminal**: sole AstrBot plugin, event ingress, conversation orchestration, LLM boundary, tools, scheduling trigger, output safety, WebUI and all domain executors.
- **amo_core**: one in-process core with explicit domain services and one lifecycle.
- **Cognitive Data Platform** (`DeepSeek_Harness_Amo_data`): canonical durable facts, identity, relationships, timeline, memory, knowledge, schedules, jobs, provenance, verification and audit. Access only through its authenticated API/SDK; never import its service internals or open PostgreSQL from the plugin.
- **LLM**: interpretation, reasoning and language generation. It is not a database, scheduler, authorization authority or source of truth.

## Non-negotiable invariants

1. No production data deletion during migration. Existing plugin databases, JSON files, media and configuration remain read-only migration sources until parity and restore are proven.
2. No destructive plugin removal until Terminal has passed domain parity, data reconciliation, restart/recovery, WebUI and integration gates.
3. One canonical owner per fact. Runtime caches are disposable projections, never competing truth stores.
4. No domain imports another domain's private implementation. Cross-domain work goes through typed core services/events or the cognitive data API.
5. No second scheduler, emotion system, relationship graph, memory store or state machine may be introduced during consolidation.
6. Every migration is idempotent, resumable, checksummed, observable and reversible. A repeated run must not duplicate rows, ledger entries, events, jobs or media.
7. Every LLM context item is bounded and carries source/verification/temporal/visibility metadata. Missing retrieval is represented as missing; never fill gaps with guesses.
8. User-facing behavior and existing Terminal WebUI visual language remain stable unless a separately verified UI change is required.

## Target package layout

Names below are target boundaries; implementation must first inventory existing files and reuse existing abstractions rather than blindly moving directories.

```text
amo_core/
  runtime/          # lifecycle, dependency graph, event bus, health, shutdown
  state/            # canonical aggregate, reducers, snapshots, projections
  cognition/        # context assembly, retrieval policy, memory curation
  behavior/         # unified decision/action arbitration
  schedule/         # schedule adapter + trigger coordination (schedule data stays in data platform)
  domains/
    finance/        # ledger, portfolio, trading tools, finance workflows
    relationship/   # people/edges/interactions adapters; no duplicate graph
    medical/        # health simulation, treatment workflow, billing proposals
    market/         # price/catalog provider and cache
    media/          # image, voice and asset adapters already owned by Terminal
  integrations/
    cognitive_data/ # shared SDK adapter, auth, retries, circuit breaker
    astrbot/        # platform boundary
  webui/            # existing dashboard API adapters; existing views preserved
  migrations/       # local legacy import checkpoints only, not a second canonical DB
```

## Single state model

The state aggregate is the only runtime snapshot exposed to the LLM and WebUI. It is assembled from authoritative domain stores and the cognitive data platform, with explicit freshness and source markers.

Required top-level projections:

- `identity`: character identity and current presentation, sourced from approved persona records.
- `world`: current place, people present, environment and known world facts.
- `body`: sleep, energy, hunger, health and other physical signals; medical facts remain in the medical domain/data platform.
- `affect`: the unified emotion/desire vector; no parallel mood or legacy emotion vector.
- `relationship`: current actor and relevant relationship facts; graph authority remains the cognitive data platform.
- `activity`: observed current activity plus schedule expectation and divergence.
- `schedule`: current/next relevant schedule records and due opportunities.
- `behavior`: pending/ignored/deferred opportunities, action history and arbitration metadata.
- `finance`: bounded financial snapshot from the finance domain.
- `environment`: relevant market/weather/context observations.
- `media`: current outfit/media references and pending media jobs, not binary assets.
- `meta`: timestamps, source revisions, freshness, correlation ID and degraded-mode flags.

State transitions must be event-driven and deterministic where possible. A reducer updates the aggregate from validated domain events. LLM output is a proposal; it cannot directly mutate protected state. Persist only authoritative facts/events, then rebuild projections. Derived values are explicitly marked and may be recomputed.

## Unified behavior arbitration

All reply, continue, proactive, schedule, social, emotional, health, finance and deferred opportunities enter one arbitration pipeline. The pipeline has:

1. **Evidence**: current message, conversation context, identity, permissions and relevant retrieved facts.
2. **Candidate actions**: reply, continue, proactive message, defer, tool execution, media task, no-op.
3. **Hard constraints**: authorization, safety, channel capability, user boundaries, duplicate/idempotency checks.
4. **Scoring**: address relevance, concrete value, relationship, affect/desire, timing, urgency and opportunity expiry.
5. **Conflict resolution**: one explicit winner or a compatible ordered set; no subsystem independently sends a competing action.
6. **Execution**: typed command through the owning domain adapter.
7. **Outcome**: success/failure/defer persisted with correlation and idempotency key; state projection refreshed.

No fixed per-feature polling timers or independent cooldown implementations. Operational scheduler polling is separate from personal behavior; behavior opportunities are evaluated from events, due timestamps, expiry and current state.

## Memory and knowledge contract

Memory is a first-class data lifecycle, not a prompt appendage and not a local ad-hoc text list.

Every candidate memory must carry:
- stable record ID and deduplication key;
- subject/entity and relevant relationship IDs;
- content plus typed category (episodic, semantic, preference, commitment, boundary, identity, style example, correction);
- source event/reference and source actor;
- valid time and recorded time, including explicit time precision;
- confidence and verification state (`CONFIRMED_BY_USER`, `CONFIRMED_BY_ADMIN`, `OBSERVED`, `PROPOSED`, `UNCONFIRMED`, `INFERRED`, `DISPUTED`, `SUPERSEDED`, `REJECTED`);
- visibility and allowed-use policy;
- sensitivity and retention policy;
- revision/supersession links and audit history.

Lifecycle:

1. **Capture**: record an event or candidate only when useful; do not store every chat turn as a memory.
2. **Normalize**: resolve actor/entity IDs, time, category and source; preserve original evidence.
3. **Deduplicate**: exact idempotency first, then semantic candidate matching; never merge merely similar people or events.
4. **Validate**: distinguish explicit user facts from inference, fiction, model-generated proposals and tool observations.
5. **Conflict check**: compare active facts for the same subject/predicate/time. Preserve both sides as DISPUTED until an authorized resolution; do not silently choose the newest.
6. **Verify**: only an explicit authorized confirmation action can promote a candidate to user/admin-confirmed. Runtime callers cannot self-assert trust.
7. **Retrieve**: exact entity/time and structured filters first, then full-text, then optional vector search. Rank by task relevance, confidence, recency/validity and relationship relevance; return evidence and citations, not invented narrative.
8. **Inject**: assemble only the minimum useful evidence under a token budget; include provenance, verification and temporal qualifiers.
9. **Correct/supersede**: append a new revision and link the prior one; preserve audit history.
10. **Forget/delete**: apply visibility, retention and deletion policy consistently to content, metadata, embeddings, indexes, caches, exports and backups according to the platform's documented deletion semantics. Never claim a deletion succeeded until every required layer reports completion.

Memory retrieval must distinguish: "the user said", "directly observed", "inferred", "proposed", "fictional world fact", and "unknown". A preference is not a current fact; a historical alias is not a current name; a promise by one party is not a promise by the other; an unconfirmed family relation is never stated as certain.

The cognitive data platform remains the canonical store for memory, identity, relationship graph, timeline, knowledge and schedules. Terminal may keep short-lived caches and UI projections only.

## Domain consolidation map

- **Finance**: merge executable ledger/portfolio/quote/trade workflows into `amo_core/domains/finance`. Preserve transaction IDs, idempotency, audit and existing finance database until reconciliation proves a canonical migration. No silent balances or positions reset.
- **Relationship**: merge runtime/API/UI capability into Terminal, but do not create a competing relationship graph. Migrate legacy records to the cognitive data platform through its supported API/import path; stable person/entity IDs are mandatory.
- **Medical**: merge treatment and health-simulation execution into `amo_core/domains/medical`. Treatment must remain a proposal → authorization/payment → execution → receipt workflow. Do not let Medical write directly to Finance storage.
- **Market**: merge catalog/pricing adapters and cache into `amo_core/domains/market`. Market data is observed external data with source/time/freshness, not personal memory.
- **Image/voice**: retain existing Terminal media implementation and route long operations through durable jobs; binary assets remain in object storage and metadata in the data platform.

## Compatibility and migration sequence

### P0 — Inventory and freeze
- Record exact main commit, working branch, all open feature branches, plugin versions, config schemas, routes, commands, tools, tables, migrations, data directories and test commands.
- Build a dependency map of every cross-plugin import/API call and every scheduled/background task.
- Snapshot current Terminal WebUI routes and screenshots; preserve the existing panel shell and controls.
- Identify production data locations and backup/restore procedure. Do not touch live deployment.

### P1 — Core contracts
- Define typed domain interfaces, event envelope, state aggregate schema, action proposal schema and error taxonomy.
- Define canonical ownership for every field/table/key. Any ambiguous owner blocks migration of that field.
- Add architecture/contract tests to prevent new duplicate state, scheduler, memory or relationship stores.

### P2 — Terminal runtime foundation
- Add one lifecycle/container that constructs all domain services exactly once and closes them cleanly.
- Route existing Terminal features through the core interfaces without behavior changes.
- Build state aggregate and unified arbitration as shadow mode first; compare decisions against current runtime without sending duplicate messages.

### P3 — Domain migration
- Port one domain at a time, preserving public command/tool/API behavior and using compatibility adapters.
- Start with read-only parity, then controlled writes, then disable old runtime ownership.
- Reconcile record counts, stable IDs, monetary totals, positions, medical histories, schedules, relationships, media references and idempotency keys.
- Keep old databases/backups intact through the full rollback window.

### P4 — WebUI consolidation
- Reuse Terminal's existing top bar, page navigation, controls, theme and responsive behavior.
- Add only the requested domain panels and two side-by-side adaptive radar visualizations (soul and current state) using the existing chart conventions.
- UI reads the unified state API; it does not calculate or own domain truth.
- Verify desktop and mobile, dark/light theme, navigation, save/refresh and empty/degraded states.

### P5 — Cutover and retirement
- Run full unit, integration, migration, restart, duplicate-delivery, concurrency, permission and UI tests.
- Run shadow comparison for a defined observation period.
- Switch one domain at a time to Terminal ownership.
- Verify production health and data parity before disabling the corresponding standalone plugin.
- Archive old plugin repositories/releases only after rollback window and user data backup are verified. Do not delete the cognitive data platform.
- Remove compatibility adapters only in a later cleanup release after logs show no callers.

## Release gates

A phase is complete only with recorded evidence:
- all existing tests plus new contract tests pass;
- no duplicate schedulers, state owners, memory stores or relationship graphs;
- data reconciliation has zero unexplained loss/duplication;
- every write is authorized, idempotent and auditable;
- all API routes/tools/commands retain expected behavior;
- startup, shutdown, reload and database/API outage degrade safely;
- WebUI parity and mobile checks pass;
- backup restore and rollback are demonstrated.

## Current execution boundary

The current branch is isolated from `main`. This initial commit establishes the migration contract only. No production plugin, database, configuration, live service or legacy data has been deleted or modified.


## Execution update — 2026-12-05

The cognitive data repository has received and merged the first implementation slice:
- migration `011_memory_revision_idempotency.sql` adds revision lineage and idempotency fields/indexes to `memory_items`;
- `POST /v1/memories` now creates audited, GROWTH-only, append-only memory records and safely handles idempotent retries;
- reuse of an idempotency key with a different payload is rejected;
- the PostgreSQL 16 CI migration, compile and test job passed on merged commit `1e6bbc19d9a2068741b61ed1c15301b4001fd5a2`.

This is a database/API source-code milestone only. Migration 011 has **not** been applied to the live database. Memory correction/supersession API, full provenance completion, retention/deletion semantics, backup/restore, and Terminal SDK integration remain open. The wider Terminal state/behavior/domain consolidation has not yet been implemented. No standalone plugin has been removed.


## Implementation slice A — canonical dual radar (2026-12-05)

Implemented on `unified-terminal-core-20261205`:

- Added `amo_core/state/vectors.py` as the single definition for two nine-axis vectors:
  - Soul baseline: identity, autonomy, attachment, empathy, curiosity, responsibility, morality, lawfulness, sociality.
  - Live state: joy, anger, sadness, fear, energy, fatigue, intimacy, libido, reproduction.
- Added `SOUL_PROFILE_CHANGED` and `STATE_VECTOR_CHANGED` events. Updates are partial, reject non-finite/bool values, clamp to 0..1, and ignore unknown keys.
- Added both vectors and initialization/provenance metadata to the existing `AmoState` aggregate without changing its KV key or removing legacy fields.
- Added both radar payloads to the read-only state snapshot and exposed that snapshot through the lightweight `/mental` API.
- Replaced the dashboard's three legacy radar plots with two responsive side-by-side plots. Uninitialized vectors are displayed as uncalibrated/awaiting data rather than presenting defaults as measured values.
- Added `tests/test_state_vectors.py`; CI now runs the isolated state-machine/vector contract tests before the repository-wide suite.

Validation:
- The isolated state contract step passed on commit `dfd7b40e498d7c22431a19b28c0745b98b115d7a`.
- The full repository test step remains blocked during collection because the GitHub Actions environment does not install the host-provided `astrbot` package; 11 pre-existing test modules fail import with `ModuleNotFoundError: astrbot`. This is an environment/CI dependency gap, not a passing full-suite result.
- No production database, live plugin, legacy KV, or standalone plugin has been changed or removed.

Important boundary: this slice establishes the canonical data contract and UI/API path. It does **not** yet migrate the legacy Heartflow/MentalState/HumanState writers into these vectors, nor does it complete scheduler, memory, relationship, finance, medical, or market consolidation. Those require explicit adapters and parity tests before cutover.


### Follow-up — live Heartflow adapter

The dual-radar slice now also has a live-state adapter:

- Heartflow models `desire_libido` and `desire_reproduction` as distinct dimensions; neither is inferred from ordinary physical intimacy.
- `state_from_heartflow()` maps the complete 0..100 Heartflow snapshot to the normalized nine-axis live-state vector.
- The adapter refuses to mark the vector initialized unless Heartflow explicitly supplies both new drives and the other required axes.
- `state_wiring` synchronizes the vector during world sync and after user/bot conversation turns.
- Partial soul/state updates track which dimensions have actually been supplied. The dashboard renders only evidenced dimensions, reports coverage, and treats missing axes as unknown/empty rather than inventing neutral 0.5 values.

This is still an adapter, not the final cognitive model: the Heartflow engine remains a legacy producer until the later single-owner migration is complete.


### Implementation slice B — provenance-safe Heartflow migration (2026-12-05)

- Heartflow persists a dimension-provenance record alongside its legacy values.
- Existing databases infer provenance only from keys that were actually stored. Missing `desire_libido` and `desire_reproduction` are not treated as real measurements merely because `load()` supplies fallback values.
- A fresh installation starts from an explicit model baseline; an existing database migrates incrementally as real events update the two new drives.
- The canonical adapter emits partial state-vector patches. Existing values remain intact, and the canonical vector becomes initialized only after all nine axes have genuine provenance.
- Tests cover fresh install, old database, explicit drive events, and incremental migration into `AmoState`.

No production KV data was read or changed. The migration runs lazily when the updated plugin is deployed and processes its own existing Heartflow record without deleting it.

### Implementation slice C — per-dimension provenance

The canonical state aggregate now records provenance for every calibrated soul/state axis, not merely a single last-updated source:

- Each axis records the producer/source and its update timestamp.
- Partial patches retain the provenance of untouched dimensions.
- The aggregate initialization flag is derived from complete axis coverage.
- Read-only snapshots expose per-axis provenance to the dashboard/API without exposing raw chat text.

This is the audit trail required before merging multiple legacy producers. It lets us identify which subsystem supplied each value and prevents an adapter from silently overwriting unrelated dimensions.


Validation update for implementation slices B/C:

- GitHub Actions run `47429158562` executed the isolated state contract suite: **39 passed**.
- The subsequent repository-wide test collection still stops on 11 existing modules that import the host-only `astrbot` package; the workflow installs only `requirements-dev.txt` (pytest/pyflakes). This is an environment setup gap and is not counted as a full-suite pass.
- No production deployment or live database migration has been performed.


### Implementation slice D — MentalState persistence enters AmoState

- Added a KV compatibility adapter for `MentalState`.
- On first access, it prefers the canonical `AmoState` snapshot; if absent, it imports the old `mental_state` KV record into the aggregate without deleting or overwriting the legacy record.
- Subsequent `MentalState` saves emit a canonical state event and persist through the existing `AmoState` store. The legacy KV is now a read-only migration source for this path.
- The read model exposes a deliberately limited summary (emotion label/intensity/trend, inner axes, physiology and schema version); it does not expose the full raw state object to the dashboard.
- Added adapter tests for one-time import, canonical writes, legacy preservation and snapshot visibility. CI's isolated state-contract command now includes these tests.

Cutover boundary: this changes the persistence path only when the unified state engine is enabled. If that engine is disabled or unavailable, the existing DB-backed MentalState path remains as a compatibility fallback. The legacy record is intentionally retained pending later backup/parity verification.


### Implementation slice E — Heartflow shares the canonical KV aggregate

- `StateBackedKV` now intercepts both `mental_state` and Heartflow's current-value/provenance keys.
- On first access, the old Heartflow record and its dimension-provenance metadata are imported into `AmoState`; subsequent value/provenance writes update the canonical aggregate.
- `heartflow_log` remains in the legacy KV for now because it is an event history rather than the current state snapshot.
- During unified-state setup, the plugin's Heartflow instance and MentalState instance receive the same adapter. When unified state is disabled, both retain the old DB-backed fallback.
- The original Heartflow KV records are not deleted or overwritten. The canonical state vector continues to receive only explicitly sourced dimensions.

This completes the first persistence convergence of the two largest state producers. It does not yet remove their internal calculations or retire their legacy history tables.


### Implementation slice F — schedule persistence converges into AmoState

- Added the canonical schedule domain: day snapshots, full-day detail snapshots, context, profile, version and migration metadata.
- The one-time migration merges the old KV schedule snapshot with the old SQL schedule table. SQL rows are loaded first; the KV snapshot wins for duplicate dates.
- `AmoDB.list_schedules()` provides a read-only enumeration for migration.
- The shared adapter now handles `get_schedule`, `save_schedule`, `list_schedules`, `fade_schedules`, `purge_schedules`, `schedule_full_<day>`, and `schedule_version`.
- `HumanState.db`, the plugin DB facade and Heartflow now share the adapter. Unhandled AmoDB methods are forwarded to the original DB object.
- Retention operations now update the canonical schedule aggregate. The original SQL/KV records are retained as migration backup and are not deleted by this adapter.
- The state schema was raised to version 2; loading a schema-1 aggregate adds the new domains while preserving unknown legacy fields.

This consolidates schedule persistence and access, not the scheduling algorithms. The legacy ScheduleEngine and its segment/decision logic still need a separate behavior-level unification pass.


Validation after schedule persistence convergence:

- GitHub Actions run `47432514575`: isolated state contract **50 passed**; repository-wide suite **914 passed**, 17 subtests passed, 2 warnings.
- This run includes the canonical schedule adapter, SQL/KV import, schedule full-day keys, schedule version, and retention operations.
- A subsequent test-only commit adds an assertion that `HumanState` is rebound to the canonical schedule during setup; its CI run is pending.


### Implementation slice G — first adaptive schedule policy

- Added `schedule_policy.py` as a separate, deterministic policy layer.
- The profile now persists a `routine` object. By default, daily timing gets a stable per-date offset in the range -20 to +30 minutes; repeated generation for the same day/seed produces the same plan.
- Social evenings no longer use a fixed Tuesday/Thursday rule. They use a profile probability (default 0.28), or an explicit `social_days` override.
- The policy is applied before hourly expansion, so it changes the actual skeleton rather than only the generated text.
- Invalid ranges, non-finite probabilities and malformed controls are normalized safely.

Scope boundary: this is the first adaptive layer, not a full constraint solver. Work, meal, sleep and commute windows are still based on existing segment templates; the next scheduling pass should turn those into profile-driven time windows and explicit hard constraints.


### Implementation slice D — MentalState becomes the affect/physiology authority

The canonical live-state vector now has explicit producer ownership:

- `MentalState.physiology` supplies energy and fatigue.
- `MentalState.inner.affiliation/attachment` supplies the intimacy-needs projection; these are relationship-affinity signals, not libido.
- The discrete `MentalState.emotion.state + intensity` pair supplies only its explicit dominant joy, sadness or anger label. The adapter clears the other mutually exclusive dominant axes to prevent stale Heartflow values from lingering.
- MentalState has no independent fear axis. Low security is not treated as fear, and stress is not treated as anger. Fear remains sourced from Heartflow when explicitly present.
- Heartflow continues to supply separately tracked libido and reproduction drives, and its legacy affect values remain a compatibility fallback for dimensions MentalState does not explicitly own.
- Synchronization order is deliberate: Heartflow imports legacy coverage first, then MentalState overwrites only the dimensions it explicitly owns. Per-axis provenance therefore identifies the winning producer.

The adapter accepts partial snapshots and rejects malformed/non-finite values without discarding other valid dimensions. This is a staged ownership boundary; the legacy Heartflow engine has not yet been deleted.


### Implementation slice H — explicit emotion semantics and partial radar coverage

- Replaced inverse projections (`sadness = 1 - pleasure`, `fear = 1 - security`) with explicit dominant-emotion mapping from MentalState's discrete label and intensity.
- Low pleasure, low security and stress are not used as substitutes for sadness, fear and anger. Fear remains a Heartflow-owned dimension until a genuine fear signal exists in the canonical mental model.
- The dashboard now distinguishes `has_data`, `complete` and per-vector coverage. Partial vectors are visible without marking the entire nine-axis model initialized.
- Snapshot values contain only dimensions with actual provenance. Missing radar dimensions render as empty/zero geometry and are explicitly marked as partial, not as neutral 0.5 measurements.
- Soul defaults remain storage placeholders only. The dashboard and snapshot do not present those placeholders as an established personality.

Validation note:
- The first CI run for the explicit emotion mapping found two stale test expectations (62 passed, 2 failed); the assertions have since been aligned with the intentional zeroing of mutually exclusive dominant-emotion axes.
- Subsequent partial-coverage and dashboard changes are committed on the feature branch. A CI run covering the final branch head is still required; do not treat this slice as fully validated until that run passes.


### Soul calibration contract — evidence before scoring

The soul radar is not a personality quiz and must not be initialized by filling nine neutral-looking numbers.

- A soul value may be stored as a candidate, but it is visible in the calibrated radar only when that dimension has a traceable evidence reference, an allowed evidence method, and confidence at or above 0.60.
- Supported evidence methods are `explicit`, `user_confirmed`, `observed` and `derived`. A free-form LLM impression without a stable evidence reference is not sufficient.
- Per-dimension provenance records source, timestamp, evidence reference, method and confidence. Raw chat text is not copied into the radar snapshot.
- A value-only update invalidates that dimension's verified marker; changing a score without re-attaching its evidence cannot silently retain old verification.
- Coverage counts verified dimensions, not merely dimensions with a stored numeric placeholder. The radar remains partial until all nine dimensions are supported.
- Evidence confidence is separate from the dimension value: confidence says how well-supported the estimate is, not how strong the personality trait is.

This is the storage and audit contract. The actual source adapters that translate persona, long-term memories, relationships and observed behavior into dimension-specific evidence remain a separate implementation step; no numeric soul profile is fabricated in this slice.


### Shared memory visibility boundary (2026-12-05)

- Private retrieval uses the owner entity and explicitly excludes GROUP visibility.
- Group retrieval requires a registered group entity UUID. The gateway sends `scope_type=GROUP` and `scope_entity_id`; it does not append the owner entity as a group anchor.
- Group retrieval is restricted to GROUP/PUBLIC visibility. The data API independently enforces this and ignores caller-supplied `entity_ids` for GROUP scope, anchoring only to the group entity.
- Group memory writes include both owner and group entity participants. If the external QQ group ID has not been mapped to a registered group entity UUID, the gateway fails closed rather than storing a broadly retrievable GROUP memory.
- This prevents cross-group matching caused by overlap queries against a shared owner entity. Group entity provisioning and runtime mapping remain an integration task; production group-memory traffic must remain disabled until that mapping exists.
