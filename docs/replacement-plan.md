# Controlled replacement: offline simulation only

The official Garmin Personal API provides activity retrieval, not activity
upload or deletion. A supported write interface and permission for this
use case have not been established. No real write adapter is implemented.
Keep the existing manual import and read-only verification workflow.

Run the purely synthetic decision model:

```bash
python replacement_sim.py
python -m unittest -v test_replacement_sim
```

The model proposes a next step, not an actual operation. It does not read
files, credentials or account data, and cannot contact Garmin.

## Future assisted workflow

- Confirm a unique original recording and the same underlying genuine ride;
  verify both source backups and merged output, including independent SDK checks.
- Obtain fresh remote evidence. An exact FIT hash match confirms file identity
  at the time checked, not the absence of duplicates. A bounded recent activity
  list or a metadata mismatch is insufficient to establish absence.
- If the merged recording already exists without the original or other
  candidates, do nothing. If both exist, stop for manual review.
- Before any destructive step, require explicit operator confirmation tied
  to the exact original, output, account and observed state. Recheck the state.
- After deletion, verify what happened before proposing import. If uncertain,
  stop; never blindly repeat a deletion or upload.
- After import, verify the exact remote FIT hash via the official API and
  inspect other matching activities. Never equate a transport timeout with
  absence. If both recordings are conclusively absent, propose restoration of
  the original backup, with explicit confirmation; verify recovery afterwards.

## Remaining work before enabling real writes

Obtain supported access, design durable per-job transaction state and a lock,
implement fresh remote observations, verify authentication and account identity,
and test interrupted requests, delayed consistency, concurrent edits and
recovery in an authorized test environment. Determine whether import-first is
supported without duplicate side effects before selecting the real ordering.
The current simulation models a delete-first proposal, not a recommendation to
delete before the supported platform behavior is established. Restoring a FIT
does not guarantee recovery of activity IDs, comments, badges, records, challenge
credit or training-status effects. Do not promise transactional rollback.

Only after these prerequisites and manual acceptance tests should an assisted
write mode be considered. Unattended replacement is a later milestone.
