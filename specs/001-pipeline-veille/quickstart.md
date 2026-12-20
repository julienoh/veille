# Guide de validation — 001-pipeline-veille

## Prérequis

```bash
cd ~/veille
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

Aucune clé API n'est nécessaire pour les scénarios 1 à 5 : les appels LLM et HTTP sont simulés.

## Scénarios

1. **Tests unitaires** : `python -m unittest discover -s tests -v` → tous les tests passent, sans
   accès réseau.
2. **Crédits épuisés** (US2/AC1, SC-001, SC-005) : test de bout en bout où le LLM simulé répond 402 →
   résultat `echec`, code de sortie 1, un seul appel refusé, `seen.json` et `last_success.json`
   inchangés, alerte présente dans le flux.
3. **Panne sur trois runs, puis reprise** (US2/AC4, US3/AC1, SC-010) → un seul `guid` d'alerte sur
   les trois runs ; au quatrième run, les articles sont évalués, l'alerte disparaît et un bulletin
   est publié.
4. **Pic de volume** (US4, SC-004) : 500 articles simulés → 200 évalués au plus, 300 dans
   `pending.json` ; un run simulé 73 h plus tard abandonne et journalise ceux qui restent.
5. **Source cassée** (US2/AC2-3, SC-006) : une source simulée répond 404 cinq fois → elle figure
   dans `audit-errors.md` à chaque run, puis dans `sources-health.md` et le pied du bulletin.
6. **Notification GitHub** (FR-024, à faire une fois) : lancer le workflow manuellement avec une clé
   volontairement invalide (secret de test) → le run apparaît en rouge et une notification est
   reçue. Vérifier dans GitHub : Settings → Notifications → Actions.
7. **Production** : après rechargement des crédits, déclencher le workflow → résultat `publie` ou
   `rien_de_pertinent`, `Retenue%` non nul sur la journée, aucune ligne `402` dans `audit-errors.md`.
8. **Purge** (SC-009) : après un run, `audit-summary.md` ne contient aucune ligne de plus de
   30 jours.
