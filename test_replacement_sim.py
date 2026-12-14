from dataclasses import replace
import unittest

from replacement_sim import Decision, Evidence, Phase, decide


class ReplacementSimulationTests(unittest.TestCase):
    def evidence(self, original=1, merged=0, other=0):
        return Evidence(original, merged, other, True, True, True, True)

    def test_happy_path(self):
        self.assertIs(decide(Phase.PREFLIGHT, self.evidence()), Decision.CONFIRM_DELETE)
        self.assertIs(decide(Phase.AFTER_DELETE, self.evidence(0, 0)), Decision.CONFIRM_IMPORT)
        self.assertIs(decide(Phase.AFTER_IMPORT, self.evidence(0, 1)), Decision.IMPORT_VERIFIED)

    def test_already_imported_never_delete_again(self):
        self.assertIs(decide(Phase.PREFLIGHT, self.evidence(0, 1)), Decision.IMPORT_VERIFIED)

    def test_ambiguity_and_unknown_stop(self):
        for phase in Phase:
            for evidence in (self.evidence(1, 1), self.evidence(2, 0),
                             self.evidence(0, 2), self.evidence(1, 0, 1),
                             self.evidence(None, 0), self.evidence(0, None),
                             self.evidence(True, 0), self.evidence(-1, 0)):
                self.assertIs(decide(phase, evidence), Decision.STOP_REVIEW)

    def test_preconditions_are_required(self):
        for phase in Phase:
            for field in ('complete', 'backups_valid', 'sdk_passed', 'same_ride'):
                self.assertIs(decide(phase, replace(self.evidence(), **{field: False})),
                              Decision.STOP_REVIEW)

    def test_failed_or_uncertain_deletion_does_not_retry(self):
        self.assertIs(decide(Phase.AFTER_DELETE, self.evidence()), Decision.STOP_REVIEW)
        self.assertIs(decide(Phase.AFTER_DELETE, self.evidence(None, None)), Decision.STOP_REVIEW)

    def test_recovery_requires_known_absence_and_confirmation(self):
        self.assertIs(decide(Phase.AFTER_IMPORT, self.evidence(None, None)), Decision.STOP_REVIEW)
        self.assertIs(decide(Phase.AFTER_IMPORT, self.evidence(0, 0)), Decision.CONFIRM_RESTORE)
        self.assertIs(decide(Phase.AFTER_RESTORE, self.evidence()), Decision.ORIGINAL_RESTORED)
        self.assertIs(decide(Phase.AFTER_RESTORE, self.evidence(0, 0)), Decision.STOP_REVIEW)


if __name__ == '__main__':
    unittest.main()
