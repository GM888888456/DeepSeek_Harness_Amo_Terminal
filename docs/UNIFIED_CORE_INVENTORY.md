# Unified Core Refactor — Repository Inventory

Snapshot date: 2026-12-05 (UTC+8). This is a source-repository inventory, not a live-server inspection.

## Repository baseline

| Component | Repository | Default branch | Purpose observed |
|---|---|---|---|
| Runtime | `GM888888456/DeepSeek_Harness_Amo_Terminal` | `main` | Main AstrBot plugin, current LLM/event pipeline, WebUI, behavior and state |
| Finance | `GM888888456/DeepSeek_Harness_Amo_Finance` | `main` | Ledger, payroll, fixed expenses, portfolio, futures, finance UI |
| Relationship | `GM888888456/DeepSeek_Harness_Amo_Relationship` | `main` (README also identifies `amo-refactor-20261128` as a development branch) | Relationship store and relationship UI |
| Medical | `GM888888456/DeepSeek_Harness_Amo_Medical` | `main` | Health simulation, treatment, period/endocrine workflows |
| Market | `GM888888456/DeepSeek_Harness_Amo_Market` | `main` | Pricing, market/catalog data and UI |
| Cognitive data | `GM888888456/DeepSeek_Harness_Amo_data` | `main` (private) | Shared PostgreSQL/API/SDK for canonical memory, facts, relationships, timeline, schedules, jobs and audit |

Terminal main baseline observed at commit `d310b30333280ee7e614573dba6b9dfe7a71e1dc` (2026-12-04 03:41:44 UTC). The refactor is isolated on `unified-terminal-core-20261205`; main has not been changed.

## Existing Terminal state-related implementations

The repository already contains a partially unified state tree. It is not yet the only state representation.

| Implementation | Files / package | Responsibility indicated by source |
|---|---|---|
| AmoState tree | `amo_core/state/model.py`, `engine.py`, `event.py`, `reducer.py`, `snapshot.py`, `store.py`, `transition.py`, `domains/*` | Aggregate state, event bus, reducer and KV persistence |
| State wiring | `amo_core/state_wiring.py` | AstrBot hooks, signal refresh, behavior judge integration and state facade |
| HumanState | `amo_core/human_state.py` | Legacy physical/mental/person state and snapshots |
| Mental state | `amo_core/mental_state.py` | Additional internal state/emotion logic |
| Heartflow | `heartflow.py` | Emotion/desire vector and per-message changes |
| Inner-state transition | `amo_core/inner_state_compiler.py`, `inner_state_events.py`, `inner_state_transition.py` | Another event/transition representation for inner state |
| Context working state | `context_state/state.py`, `checker.py`, `extractor.py`, `resolver.py`, `renderer.py`, `temporal.py` | Past/current/future separation, source confidence, commitments and TTL |
| Behavior arbitration | `amo_core/behavior/*` | Opportunity bus, judge, priority, deferred work, signals and behavior memory |
| Scheduling | `schedule_engine.py`, `schedule_*segments.py`, `amo_core/knowledge/scheduler.py`, `amo_social/scheduler/*` | Daily schedule generation, segments, knowledge scheduling and social autonomous decisions |
| Memory/knowledge | `amo_core/memory_state.py`, `memory_ops.py`, `memory_fact_resolver.py`, `knowledge_bridge.py`, `amo_core/knowledge/*`, `mem/*`, `memory_guard.py`, `memory_hooks.py`, `memory_scope.py` | Multiple memory, learning, retrieval, guard and bridge layers |

### Concrete architectural risk

The source currently has multiple overlapping representations for:
- current physical/mental/emotional state;
- historical/current/future facts and commitments;
- state transitions and event processing;
- schedules and autonomous behavior;
- memory capture, resolution, local knowledge and external knowledge.

AmoState's own module docstring explicitly describes one state tree, but its current schema is narrower than the full cognitive state and its reducer only handles a defined event set. The other modules still exist and are referenced by runtime code. Therefore it would be unsafe to declare the state-machine merge complete or simply delete the older modules.

The target is not to delete all these files in one commit. It is to identify each field and event's canonical owner, add adapters, route all reads/writes through one aggregate and one arbitration path, prove parity, then remove obsolete implementations.

## Domain repository inventory

### Finance
Observed source modules: `bank.py`, `bank_live.py`, `futures.py`, `groceries.py`, `idempotency.py`, `ledger.py`, `market.py`, `money.py`, `portfolio.py`, `main.py`. Existing tests cover bank/money, fixed expenses, idempotency, investment money, payroll and WebUI guards.

**Migration guard:** preserve account balances, ledger history, positions, futures margin/debt, payroll, fixed expenses and idempotency keys. Reconcile totals and per-entry IDs before any cutover.

### Relationship
Observed source modules: `relationship_store.py`, `main.py`, `knowledge_link.py`, plus relationship WebUI and tests. Its README says the module owns social identity/edges/interactions/events, while Terminal owns chat, persona, schedule, heartflow, private intimacy and media. The cognitive data platform separately defines canonical relationship records.

**Migration guard:** this is an ownership conflict that must be resolved explicitly. The target relationship graph belongs to the cognitive data platform; Terminal owns relationship runtime/UI adapters. Do not migrate Relationship's SQLite store into a second Terminal graph. Import legacy rows through the data platform's supported API/import path with stable IDs and provenance.

### Medical
Observed source modules: `catalog.py`, `endocrine_data.py`, `endocrine_engine.py`, `event_marks.py`, `hospital.py`, `hospital_live.py`, `period.py`, `main.py`. Tests cover event marks, medical state and WebUI guards.

**Migration guard:** preserve active condition, onset/progression, treatment history, medication/catalog revisions, period settings and event idempotency. Treatment remains a proposed action requiring the finance/payment contract before it can complete.

### Market
Observed source modules: `company.py`, `company_live.py`, `daily.py`, `doc_value.py`, `nexus.py`, `ops.py`, `pricing.py`, `quant.py`, `main.py`. Its README describes one market data/catalog surface for drugs, groceries, takeout, clothing, jewelry, cosmetics, hotels, tickets, scenic attractions and subscriptions.

**Migration guard:** preserve catalog item IDs, generated catalog version, price source, currency, effective time and cache freshness. External prices are observations, never confirmed personal memories.

## Cognitive data platform boundary

The private data repository explicitly defines itself as an independently deployed shared data platform, not a sixth plugin and not a Terminal-owned submodule. It provides PostgreSQL, authenticated API, SDK, scheduler and durable jobs. Its docs explicitly state that full update/supersession workflows, complete persona/context retrieval, five-plugin integration, outbox delivery and backup/restore remain incomplete.

**Decision for this refactor:** merge the four domain *plugins and runtime capabilities* into Terminal, but retain the independent data platform as the canonical storage/retrieval service. This is required to avoid recreating a duplicate memory database inside Terminal and to keep one source of truth.

## Current verified vs unverified

Verified from repository metadata/source:
- all six repositories exist and are accessible to the linked GitHub connection;
- Terminal main latest commit and default branch identified;
- Terminal already contains AmoState, behavior arbitration, media, social, knowledge and schedule code;
- the four domain plugin source inventories and top-level test files identified;
- private data platform docs define the canonical data boundary and list unfinished production gates.

Not verified in this session:
- live server branch/worktree state, running container image or deployed plugin versions;
- live database schema/data counts, migrations applied on production or backup freshness;
- current plugin runtime cross-calls and full import graph;
- tests on the new branch (the GitHub source connector can read/write repository files but does not provide a checked-out Python runtime here);
- actual migration parity or production behavior.

No production server, database, plugin installation, live config or user data has been changed.


## Current implementation status — canonical state convergence

The refactor branch now has a single `AmoState` persistence owner for:
- Soul and live-state vectors, including per-axis provenance.
- MentalState snapshots (legacy KV is read-only after import).
- Heartflow current values and drive-dimension provenance (legacy KV is read-only after import; event log remains legacy).
- Schedule day/full snapshots, context, profile and version (legacy KV/SQL are migration sources; SQL retains its existing fade/purge policy).

The shared KV adapter is installed during unified-state setup and forwards non-migrated AmoDB methods. Schema-1 state is upgraded in memory to schema 2. No legacy rows or keys are deleted in this phase.

Still outstanding: scheduler algorithm consolidation, memory lifecycle and Cognitive Data Platform integration, relationship/finance/medical/market runtime migration, backup/restore parity checks, and formal legacy-store retirement.


### New work after the initial inventory

- State persistence: `AmoState` schema 2 now owns soul/live vectors, MentalState, Heartflow snapshots and schedule data. The adapter routes old KV/SQL access into the aggregate.
- Schedule behavior: `schedule_policy.py` adds deterministic per-day timing variation and probabilistic social evenings. The schedule cache version was bumped to `backbone-v14` so existing plans are regenerated.
- Knowledge initialization: manifest writes now use unique temporary files plus atomic replace, fixing a race when multiple KnowledgeManager instances initialize concurrently.
- Remaining schedule work: convert fixed segment templates into profile-driven wake/work/meal/commute windows with hard constraints; the current timing policy is intentionally only the first adaptive layer.
