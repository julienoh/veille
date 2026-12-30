# Contrat — flux RSS publié

Adresse stable : `https://julienoh.github.io/veille/digest.xml` (RSS 2.0, langue `fr`).

## Éléments du flux

Le flux contient au plus deux éléments, l'alerte en premier.

| Élément | Présent si | `guid` | Titre |
|---|---|---|---|
| Alerte | une panne est ouverte | `…/digest.xml#alerte-AAAAMMJJ-HHMM` (début de panne, fixe) | `⚠ Veille en panne depuis le JJ/MM — <cause>` |
| Bulletin | au moins un bulletin a été publié | `…/digest.xml#AAAAMMJJ-HHMM` (run qui l'a produit) | `Digest — JJ/MM HHh` |

## Contenu d'un bulletin

1. Une section par catégorie : synthèse, puis « Évaluation du scoring » (score initial, titre lié,
   source, raison).
2. Si une source est défaillante ou muette, un pied « Sources à vérifier » : nom, état, depuis quand.
3. Si le run est `degrade`, une mention du nombre d'articles reportés au run suivant.
4. En dernière ligne, le coût du run (FR-036) : `Coût du run : 0,031 $`, suivi de
   `(partiel : N appel(s) sans prix déclaré)` si des prix manquent, ou `inconnu`.

## Contenu de l'alerte

Cause en clair (par exemple « crédits LLM épuisés »), date de début, nombre de runs en échec, action
attendue et lien vers l'exécution GitHub Actions.

## Garanties

- Tout texte issu d'un flux ou d'un LLM est échappé ; seuls des liens `http(s)` sont émis.
- Les liens d'une synthèse appartiennent tous aux articles fournis à cette synthèse.
- Un run en échec ne modifie jamais le bulletin ; une panne ne produit qu'un `guid` d'alerte.
