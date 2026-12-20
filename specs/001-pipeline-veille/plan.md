# Implementation Plan: Pipeline de veille IA & Cyber (spec de référence)

**Branch**: aucune (travail local sur `main`) | **Date**: 2026-12-20 | **Spec**: [spec.md](./spec.md)

## Summary

Mettre le pipeline existant en conformité avec la spec et la constitution, sans refonte. L'ordre et
le découpage des phases restent ceux d'aujourd'hui ; le plan ajoute ce qui manque :

1. arrêt immédiat sur erreur LLM fatale et budget comprenant les nouvelles tentatives ;
2. résultat de run explicite, avec échec visible dans GitHub et alerte unique dans le flux ;
3. articles en attente : plus aucun article marqué comme traité avant son état final ;
4. collecte avec délai borné, détection des sources en erreur ou muettes ;
5. validation des réponses LLM, échappement du contenu publié, purge des journaux réparée.

Décisions détaillées : [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.12 (exécution GitHub Actions)

**Primary Dependencies**: `feedparser`, `feedgen`, `httpx`, SDK `anthropic` et `openai` (déjà
présents) ; aucune nouvelle dépendance

**Storage**: fichiers JSON et Markdown versionnés : `seen.json`, `pending.json` (nouveau),
`last_success.json`, `state.json` (nouveau), `logs/`

**Testing**: `unittest` de la bibliothèque standard, doublures pour LLM et HTTP, sans réseau

**Target Platform**: GitHub Actions (`ubuntu-latest`), publication GitHub Pages

**Project Type**: traitement par lots planifié (script)

**Performance Goals**: un run de 200 évaluations tient en moins de 15 minutes (constaté : 9 min)

**Constraints**: au plus 200 évaluations, 2 appels par catégorie et 20 nouvelles tentatives par run ;
délais de 15 s par flux et 60 s par appel LLM ; job limité à 30 minutes

**Scale/Scope**: 44 sources, 7 catégories, 3 runs par jour, environ 100 articles par run

## Constitution Check

*Vérifié avant la phase 0, puis après la conception.*

| Principe | Avant | Après conception |
|---|---|---|
| I. Zéro infrastructure | ✅ Actions et Pages uniquement | ✅ État en fichiers versionnés, aucun service ajouté |
| II. Indépendance du LLM | ⚠ Classement d'erreurs absent ; réponses peu validées | ✅ Classement par fournisseur dans `llm_client.py`, validation par contrat (R3, R8) |
| III. Coût plafonné | ❌ Nouvelles tentatives des SDK hors budget ; aucun arrêt sur 402 | ✅ Budget global, `max_retries=0`, arrêt au premier refus fatal (R3) |
| IV. Aucune panne silencieuse | ❌ 76 runs en succès sans rien produire ; flux en erreur invisibles | ✅ Résultat de run, code de sortie, alerte dans le flux, santé des sources (R1, R2, R4, R10) |
| V. Aucun article perdu | ❌ Marquage avant succès ; fenêtre qui avance malgré l'échec | ✅ `pending.json`, fenêtre figée en échec, marquage à l'état final (R5 à R7) |
| Contraintes (contenu non fiable, secrets) | ❌ HTML non échappé, liens non filtrés | ✅ Échappement, liens limités aux sources fournies, masquage (R9, R12) |
| Flux de travail (tests, docs) | ⚠ Tests de collecte seulement ; docs incohérentes | ✅ Tests III, IV, V sans réseau ; mise à jour de README, CHANGELOG, MEMORY (R13, R14) |

Les ❌ décrivent l'état du code actuel, que ce plan corrige ; aucune dérogation n'est demandée.

**Compléments validés par le propriétaire le 2026-12-20**, ajoutés à la spec (FR-014a, FR-026a) :

- abandon d'un article après 3 échecs techniques lors de runs non en échec (R6) ;
- signalement d'une source sans nouvelle entrée depuis 30 jours (R2, constitution IV).

## Project Structure

### Documentation (this feature)

```text
specs/001-pipeline-veille/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── rss-feed.md
│   ├── run-outcome.md
│   └── state-and-logs.md
├── checklists/requirements.md
└── tasks.md             # créé par /speckit-tasks
```

### Source Code (repository root)

```text
digest.py              # orchestration ; calcule le résultat du run, code de sortie (modifié)
collection.py          # fenêtre, plafonds, file d'attente, fetch avec délai, santé des sources (modifié)
llm_client.py          # classement des erreurs, nouvelles tentatives bornées, budget (modifié)
state.py               # lecture et écriture atomique de seen, pending, last_success, state (nouveau)
outcome.py             # règle de résultat du run, fonction pure (nouveau)
publish.py             # flux RSS, échappement, alerte ; reprend write_rss et md_to_html (nouveau)
score_details.py       # annexe des scores (inchangé)
audit.py               # purge réparée, nouvelles colonnes, sources-health.md (modifié)
prompt.py              # contenus d'articles délimités comme données (modifié)
.github/workflows/digest.yml   # continue-on-error, étape d'échec, timeout, nouveaux fichiers (modifié)
tests/
├── test_collection.py # existant, complété
├── test_score_details.py
├── test_llm_client.py
├── test_state.py
├── test_outcome.py
├── test_publish.py
├── test_audit.py
└── test_pipeline.py   # bout en bout avec doublures
```

**Structure Decision**: structure plate existante conservée. Trois modules nouveaux isolent la
logique testable sans réseau (`state.py`, `outcome.py`, `publish.py`) ; `digest.py` reste le point
d'entrée et le lieu de la configuration.

## Ordre de mise en œuvre conseillé

1. **Arrêt de l'hémorragie** : `llm_client.py` (R3), résultat de run et workflow (R4, R5). Cette
   étape suffit à rendre visible et sans perte une panne comme celle de novembre.
2. **Aucun article perdu** : `state.py`, `pending.json`, marquage à l'état final (R6, R7).
3. **Visibilité** : alerte dans le flux, santé des sources, purge et colonnes d'audit (R1, R2, R10,
   R11).
4. **Robustesse** : validation des réponses, échappement, masquage (R8, R9, R12).
5. **Documentation** : README, CHANGELOG, MEMORY (R14).

## Complexity Tracking

Aucune violation de la constitution à justifier.
