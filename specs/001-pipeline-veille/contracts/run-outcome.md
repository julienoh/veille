# Contrat — résultat d'un run et workflow

## Sortie de `python digest.py`

| Résultat | Code de sortie | Fichiers modifiés |
|---|---|---|
| `publie`, `degrade` | 0 | flux, `state.json`, `seen.json`, `pending.json`, `last_success.json`, journaux |
| `rien_de_nouveau`, `rien_de_pertinent` | 0 | les mêmes, sauf le bulletin |
| `echec` | 1 | `state.json` (panne, santé des sources), flux (alerte), journaux |

Dernière ligne de la sortie standard : `RESULTAT=<resultat> CAUSE=<cause ou ->`.

## Workflow `.github/workflows/digest.yml`

1. Les tests s'exécutent ; un échec arrête le job avant tout appel LLM (FR-035).
2. `Run digest` s'exécute avec `continue-on-error: true`.
3. Le commit des fichiers générés et le déploiement Pages s'exécutent quel que soit le résultat.
4. Une dernière étape échoue si `Run digest` a échoué, et GitHub signale le run en échec (FR-024).
5. Le job est limité à 30 minutes ; les runs restent sérialisés par `concurrency` (FR-034).
