"""Résultat d'un run : compteurs et règle de décision (data-model.md : Run).

Fonction pure, sans effet de bord : testable sans réseau ni fichier.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

PUBLIE = "publie"
RIEN_DE_NOUVEAU = "rien_de_nouveau"
RIEN_DE_PERTINENT = "rien_de_pertinent"
DEGRADE = "degrade"
ECHEC = "echec"


@dataclass
class Run:
    started_at: datetime
    detected: int = 0
    evaluations_attempted: int = 0
    evaluation_failures: int = 0
    evaluated: int = 0
    retained: int = 0
    duplicates: int = 0
    over_limit: int = 0
    deferred: int = 0
    abandoned: int = 0
    synth_attempted: int = 0
    synth_failures: int = 0
    dedup_failures: int = 0
    sources_total: int = 0
    sources_failed: int = 0
    llm_calls: int = 0
    published: bool = False
    fatal_cause: str | None = None
    internal_cause: str | None = None
    outcome: str | None = None
    cause: str | None = None
    models: dict = field(default_factory=dict)


def evaluation_failure_ratio_exceeded(run: Run, ratio: float) -> bool:
    """Vrai si plus de `ratio` des évaluations tentées ont échoué."""
    return run.evaluations_attempted > 0 and run.evaluation_failures > ratio * run.evaluations_attempted


def compute_outcome(run: Run, failure_ratio: float = 0.5) -> tuple[str, str | None]:
    """Applique, dans l'ordre, la règle de résultat de data-model.md : Run.outcome."""
    if run.internal_cause:
        return ECHEC, run.internal_cause
    if run.fatal_cause:
        return ECHEC, run.fatal_cause
    if run.sources_total > 0 and run.sources_failed == run.sources_total:
        return ECHEC, "toutes les sources sont en erreur"
    if evaluation_failure_ratio_exceeded(run, failure_ratio):
        return ECHEC, (
            f"{run.evaluation_failures} évaluation(s) en échec sur "
            f"{run.evaluations_attempted}"
        )
    if run.synth_attempted > 0 and run.synth_failures == run.synth_attempted:
        return ECHEC, "toutes les synthèses ont échoué"
    if run.evaluations_attempted == 0 and run.retained == 0:
        return RIEN_DE_NOUVEAU, None
    if run.retained == 0 or not run.published:
        return RIEN_DE_PERTINENT, None
    if run.evaluation_failures or run.synth_failures or run.dedup_failures:
        return DEGRADE, (
            f"{run.evaluation_failures} évaluation(s), {run.dedup_failures} "
            f"déduplication(s) et {run.synth_failures} synthèse(s) en échec"
        )
    return PUBLIE, None


def exit_code(outcome: str) -> int:
    """Code de sortie du processus (contracts/run-outcome.md)."""
    return 1 if outcome == ECHEC else 0
