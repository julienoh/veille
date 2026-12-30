# Contrat — fichiers d'état et journaux

## État versionné (racine du dépôt)

| Fichier | Contenu | Écrit quand |
|---|---|---|
| `seen.json` | `{hash: date}` des articles en état final, 14 jours | Run non en échec |
| `pending.json` | Articles en attente, voir data-model | Run non en échec |
| `last_success.json` | `{"last_success_at": date}` | Run non en échec |
| `state.json` | Dernier bulletin, panne ouverte, santé des sources | Chaque run |

Écriture atomique. Un fichier absent ou illisible déclenche une erreur journalisée (`state`) et la
valeur par défaut : vide, ou fenêtre de 14 h.

## Journaux (`logs/`)

| Fichier | Versionné | Une entrée = | Rétention |
|---|---|---|---|
| `audit-summary.md` | oui | un run | 30 jours |
| `audit-errors.md` | oui | une erreur : date, étape, cible, cause | 30 jours |
| `sources-health.md` | oui | une source à vérifier (régénéré à chaque run) | instantané |
| `audit-details.md` | non (artefact Actions) | un article évalué, reporté ou abandonné, avec score, décision, raison ou motif | 30 jours |

Colonnes du résumé : Date UTC · Résultat · Filtrage · Synthèse · Trouvés · RN · RL · Skim · Arch ·
Dédup · Reportés · Abandonnés · Échecs · Sources KO · Err · Retenue% · Coût.

Étapes d'erreur : `state`, `fetch`, `budget`, `scoring`, `dedup`, `synthese`, `publication`,
`interne`. Aucun secret dans les messages (motifs de clé masqués).
