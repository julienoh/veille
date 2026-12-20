# Modèle de données — 001-pipeline-veille

Tout l'état tient dans des fichiers JSON versionnés (constitution I). Les écritures sont atomiques :
fichier temporaire, puis renommage.

## Source (lue depuis `sources.opml`, santé dans `state.json`)

| Champ | Type | Règle |
|---|---|---|
| `title`, `xmlUrl`, `category` | texte | Lus dans l'OPML ; `xmlUrl` sert de clé |
| `consecutive_failures` | entier ≥ 0 | +1 par run en erreur, remis à 0 au premier succès |
| `last_error` | texte | Cause masquée (R12) |
| `last_success_at`, `last_entry_at` | date ISO UTC | Dernier fetch réussi ; plus récente entrée vue |
| `failing_since` | date ISO UTC, absent si `ok` | Premier échec de la série en cours ; affiché dans la colonne « Depuis » du pied de bulletin et de `logs/sources-health.md` |

États dérivés : `ok`, `en_erreur` (≥ 1 échec), `defaillante` (≥ 5), `muette` (dernière entrée il y
a plus de 30 jours). Une source retirée de l'OPML est retirée de `state.json`.

## Article

| Champ | Type | Règle |
|---|---|---|
| `hash` | texte, 12 caractères hexadécimaux | SHA-1 de l'adresse, sinon du titre normalisé ; sans les deux, l'article est écarté |
| `title`, `link`, `summary`, `source`, `category` | texte | `summary` sans HTML, 800 caractères au plus ; `link` en `http(s)` sinon vide |
| `published_at` | date ISO UTC ou vide | Sans date : après les articles datés |
| `evaluation` | Évaluation ou absent | — |

Transitions :

```text
collecté ─► en_attente(plafond) ─► abandonné (72 h, runs non en échec)
   │               │
   ▼               ▼
 évalué ◄──── en_attente(evaluation_en_echec) ─► abandonné (3 échecs)
   │ score ≤ 2 ─► archivé ............................... état final → seen.json
   │ score ≥ 3
   ▼
 retenu ─► doublon (archivé) ............................ état final → seen.json
   │   ─► hors limite de 20 par catégorie (journalisé) .. état final → seen.json
   ▼
 synthèse en échec ─► en_attente(synthese_en_echec) ─► abandonné (3 échecs)
   │
   ▼
 publié ................................................. état final → seen.json
```

Un run en échec n'applique aucune transition.

## Évaluation

| Champ | Type | Règle |
|---|---|---|
| `score` | entier 1–5 | Hors bornes = réponse invalide |
| `decision` | `read_now`, `read_later`, `skim`, `archive` | Déduite du score : 5, 4, 3, ≤ 2 |
| `tags` | liste de 1 à 3 | Filtrés sur la liste autorisée, `autre` si vide |
| `raison` | texte | 300 caractères au plus |
| `score_phase1` | entier | Score avant déduplication, affiché dans le bulletin |

## Entrée en attente (`pending.json`)

`{hash: {article, reason, first_deferred_at, attempts, evaluation?}}`. `reason` vaut `plafond`,
`evaluation_en_echec` ou `synthese_en_echec`. `first_deferred_at` est fixé au premier report lors
d'un run non en échec. `attempts` compte les échecs lors de runs non en échec.

## Article traité (`seen.json`)

`{hash: date ISO}` : date de l'état final, purgée après 14 jours. Format inchangé.

## Run

| Champ | Règle |
|---|---|
| `started_at` | Date de début, UTC |
| `outcome` | `publie`, `rien_de_nouveau`, `rien_de_pertinent`, `degrade`, `echec` |
| `cause` | Obligatoire si `degrade` ou `echec` |
| compteurs | détectés, évalués, retenus, doublons, hors limite, reportés, abandonnés, échecs d'évaluation, échecs de synthèse, sources en erreur, appels LLM |
| `models` | Modèle de filtrage et modèle de synthèse |

Règle de résultat (FR-023), dans l'ordre :

1. `echec` si arrêt sur erreur fatale, si plus de la moitié des évaluations tentées échouent, si
   toutes les synthèses tentées échouent, si toutes les sources sont en erreur, ou en cas d'erreur
   interne ou d'écriture.
2. `rien_de_nouveau` si aucun article à évaluer.
3. `rien_de_pertinent` si aucun article retenu après déduplication.
4. `degrade` si un bulletin est publié avec au moins un échec d'évaluation ou de synthèse.
5. Sinon `publie`.

## Panne et état global (`state.json`)

```text
{
  "last_bulletin": {"id", "published_at", "title", "html"} | null,
  "outage": {"started_at", "cause", "last_cause", "runs_failed"} | null,
  "sources": {xmlUrl: Source.santé}
}
```

`cause` est celle du premier run en échec : elle titre l'alerte, dont l'identifiant reste stable
pendant toute la panne. `last_cause` est celle du dernier run en échec et figure dans le corps de
l'alerte.

`last_success.json` garde son format : son repère n'avance que hors échec (FR-027).
