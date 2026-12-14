"""Offline replacement decision model. No credentials, account access or write adapter."""
from dataclasses import dataclass
from enum import Enum


class Phase(Enum):
    PREFLIGHT = 'preflight'
    AFTER_DELETE = 'after_delete'
    AFTER_IMPORT = 'after_import'
    AFTER_RESTORE = 'after_restore'


class Decision(Enum):
    STOP_REVIEW = 'stop_review'
    CONFIRM_DELETE = 'confirm_delete'
    CONFIRM_IMPORT = 'confirm_import'
    CONFIRM_RESTORE = 'confirm_restore'
    IMPORT_VERIFIED = 'import_verified'
    ORIGINAL_RESTORED = 'original_restored'


@dataclass(frozen=True)
class Evidence:
    """Synthetic evidence only; counts denote exact FIT matches for this ride.

    A complete observation must account for other possibly matching activities.
    Metadata similarity alone is not exact identity. None denotes unknown.
    """
    original_count: int | None
    merged_count: int | None
    other_candidates: int | None
    complete: bool = False
    backups_valid: bool = False
    sdk_passed: bool = False
    same_ride: bool = False


def decide(phase: Phase, evidence: Evidence) -> Decision:
    """Return a proposed next step, never execute one.

    Each phase needs fresh evidence. Ambiguity, incomplete observations, failed
    validation and missing backups always stop. Confirmation is not execution.
    """
    if not isinstance(phase, Phase):
        return Decision.STOP_REVIEW
    if not all(flag is True for flag in (
            evidence.complete, evidence.backups_valid, evidence.sdk_passed,
            evidence.same_ride)):
        return Decision.STOP_REVIEW
    counts = (evidence.original_count, evidence.merged_count,
              evidence.other_candidates)
    if any(type(n) is not int or n < 0 for n in counts):
        return Decision.STOP_REVIEW
    original, merged, other = counts
    if other or original > 1 or merged > 1 or (original and merged):
        return Decision.STOP_REVIEW
    if phase is Phase.PREFLIGHT:
        if (original, merged) == (0, 1):
            return Decision.IMPORT_VERIFIED
        if (original, merged) == (1, 0):
            return Decision.CONFIRM_DELETE
    elif phase is Phase.AFTER_DELETE:
        if (original, merged) == (0, 0):
            return Decision.CONFIRM_IMPORT
        if (original, merged) == (0, 1):
            return Decision.IMPORT_VERIFIED
    elif phase is Phase.AFTER_IMPORT:
        if (original, merged) == (0, 1):
            return Decision.IMPORT_VERIFIED
        # Only a complete observation of both absent can propose recovery.
        # An upload timeout alone is not evidence that an upload failed.
        if (original, merged) == (0, 0):
            return Decision.CONFIRM_RESTORE
    elif phase is Phase.AFTER_RESTORE:
        if (original, merged) == (1, 0):
            return Decision.ORIGINAL_RESTORED
    return Decision.STOP_REVIEW


if __name__ == '__main__':
    # Entirely fabricated scenario: no filesystem or network access.
    for phase, counts in (
            (Phase.PREFLIGHT, (1, 0)),
            (Phase.AFTER_DELETE, (0, 0)),
            (Phase.AFTER_IMPORT, (0, 1))):
        evidence = Evidence(*counts, 0, True, True, True, True)
        print(f'{phase.value}: {decide(phase, evidence).value}')
