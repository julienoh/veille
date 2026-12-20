import unittest
from datetime import datetime, timezone

from outcome import (
    DEGRADE, ECHEC, PUBLIE, RIEN_DE_NOUVEAU, RIEN_DE_PERTINENT, Run, compute_outcome, exit_code,
)


def make(**kw) -> Run:
    base = dict(sources_total=3, sources_failed=0)
    base.update(kw)
    return Run(started_at=datetime(2026, 12, 20, tzinfo=timezone.utc), **base)


class OutcomeTests(unittest.TestCase):
    def test_internal_error_wins(self):
        out, cause = compute_outcome(make(internal_cause="erreur interne (KeyError)", fatal_cause="x"))
        self.assertEqual((out, cause), (ECHEC, "erreur interne (KeyError)"))

    def test_fatal_llm_error(self):
        out, cause = compute_outcome(make(fatal_cause="crédits LLM épuisés"))
        self.assertEqual((out, cause), (ECHEC, "crédits LLM épuisés"))

    def test_all_sources_failed(self):
        out, _ = compute_outcome(make(sources_total=3, sources_failed=3))
        self.assertEqual(out, ECHEC)

    def test_more_than_half_evaluations_failed(self):
        out, _ = compute_outcome(make(evaluations_attempted=10, evaluation_failures=6))
        self.assertEqual(out, ECHEC)

    def test_exactly_half_is_not_a_failure(self):
        out, _ = compute_outcome(make(evaluations_attempted=10, evaluation_failures=5,
                                      retained=2, published=True))
        self.assertEqual(out, DEGRADE)

    def test_all_syntheses_failed(self):
        out, _ = compute_outcome(make(evaluations_attempted=4, retained=2,
                                      synth_attempted=2, synth_failures=2))
        self.assertEqual(out, ECHEC)

    def test_nothing_new(self):
        self.assertEqual(compute_outcome(make())[0], RIEN_DE_NOUVEAU)

    def test_nothing_relevant(self):
        self.assertEqual(compute_outcome(make(evaluations_attempted=5, retained=0))[0], RIEN_DE_PERTINENT)

    def test_degraded_with_partial_failures(self):
        out, cause = compute_outcome(make(evaluations_attempted=5, evaluation_failures=1,
                                          retained=2, synth_attempted=2, synth_failures=1,
                                          published=True))
        self.assertEqual(out, DEGRADE)
        self.assertIn("1 évaluation(s)", cause)

    def test_published(self):
        out, cause = compute_outcome(make(evaluations_attempted=5, retained=2,
                                          synth_attempted=1, published=True))
        self.assertEqual((out, cause), (PUBLIE, None))

    def test_exit_codes(self):
        self.assertEqual(exit_code(ECHEC), 1)
        for out in (PUBLIE, DEGRADE, RIEN_DE_NOUVEAU, RIEN_DE_PERTINENT):
            self.assertEqual(exit_code(out), 0)


if __name__ == "__main__":
    unittest.main()
