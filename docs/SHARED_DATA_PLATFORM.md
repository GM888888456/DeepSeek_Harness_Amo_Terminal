# Shared PostgreSQL memory gateway

Terminal remains the only runtime owner of conversation memory orchestration. The local AKC is a low-latency cache/fallback; the shared PostgreSQL data platform is the cross-session/cross-plugin long-term store. The gateway is opt-in and does not open database connections itself.

## Configuration

| Variable | Purpose |
|---|---|
| `AMO_DATA_API_URL` | Base URL of the shared Amo data API |
| `AMO_DATA_API_TOKEN` | API credential with the required read/write/private scopes |
| `AMO_DATA_OWNER_ENTITY_ID` | UUID of the canonical person entity (沈心沫) |
| `AMO_DATA_GROUP_ENTITY_MAP` | JSON object mapping chat group IDs (e.g. QQ group number) to registered group-entity UUIDs |
| `AMO_DATA_TIMEOUT` | General SDK timeout in seconds; interactive recall uses a shorter 1.2-second cap and background sync uses 2 seconds |
| `AMO_DATA_RELATIONSHIP_UID` | Exact chat user ID authorized to read/write private and relationship-scoped shared memories |

Example group mapping (replace with IDs created in the data platform):

```json
{
  "123456789": "00000000-0000-4000-8000-000000000001"
}
```

Do not put API tokens in Git, plugin JSON committed to the repository, or log output. Configure them in the runtime's secret/environment management.

## Read path

1. The current local memory provider is queried first.
2. If the recall policy allows this turn, Terminal performs a bounded shared-store retrieval and merges only non-duplicate results.
3. Retrieval is topic-routed to relevant life-history/persona domains. Proposed records are excluded.
4. Private recall is anchored to the owner entity and returns PUBLIC records by default; only the configured spouse UID may retrieve PRIVATE and RELATIONSHIP records. Group recall is anchored only to the mapped group entity and may return GROUP/PUBLIC records. Group recall never requests PRIVATE or RELATIONSHIP data.
5. The remote request has a 1.2-second timeout. Failures leave local recall untouched.

## Write path

Only memories that have already been committed by the existing memory writer and originate from the configured spouse UID are eligible for private background mirroring. Other private users are not merged into the shared owner memory. Raw chat-message observations are not mirrored as long-term memories. The existing queue/thread keeps HTTP latency off the live reply path. Writes use stable idempotency keys, preserve scope, and start as UNCONFIRMED Growth memories. Optional structured metadata from the memory writer (domain, life stage, life track, event category, age-month bounds, event precision, timestamp and source reference) is carried through. Without a grounded timestamp, precision remains UNKNOWN; post-25 events with an exact date use DAY. A failed remote write does not roll back the local committed memory.

Undated memories use UNKNOWN temporal precision. DAY/DATETIME precision is sent only with a grounded timezone-aware timestamp. A group memory is skipped if its group ID has no valid entity mapping; it is never silently reclassified as private.

## Rollout and safety

- Leave all gateway variables unset to keep the shared platform disabled.
- Configure a least-privilege API token; private and group scopes are enforced again by the data API.
- Test private and group recall separately before enabling the bridge in production.
- Local AKC remains available as a fallback; this gateway does not migrate or delete local SQLite data.
- No production credentials, migration, or deployment are included in this branch.


Relationship visibility is opt-in for the configured spouse UID. Generic private recall defaults to PUBLIC only; the configured spouse UID can additionally retrieve PRIVATE and RELATIONSHIP. Group recall remains GROUP + PUBLIC only. When the configured spouse's committed private memory is mirrored, it is tagged RELATIONSHIP; other private users are not mirrored into the shared owner store. Do not configure this variable for multiple users unless each is explicitly authorized.
