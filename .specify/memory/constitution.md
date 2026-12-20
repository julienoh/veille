# Constitution du projet Veille IA & Cyber

## Core Principles

### I. Zéro infrastructure (NON NÉGOCIABLE)

- Le pipeline MUST fonctionner uniquement avec les services gérés de GitHub (Actions et Pages) et
  des API appelées à la demande.
- Aucune évolution ne MUST exiger un serveur, une base de données ou un service permanent à
  administrer.
- L'état nécessaire entre deux runs MUST tenir dans des fichiers versionnés dans le dépôt.

**Raison** : le projet est maintenu par une seule personne, sans temps d'administration.

### II. Indépendance du LLM (NON NÉGOCIABLE)

- Le code et les prompts MUST raisonner en rôles (filtrage, synthèse), jamais en fournisseur.
- Changer de modèle ou de fournisseur pris en charge MUST se faire par la seule configuration.
- Tout appel à un LLM MUST passer par un point d'entrée unique.
- Une réponse de LLM MUST être validée avant usage : elle est une donnée non fiable.

**Raison** : les modèles et leurs tarifs changent plus vite que le pipeline.

### III. Coût plafonné (NON NÉGOCIABLE)

- Le nombre d'appels LLM et la taille de chaque sortie MUST être bornés par run.
- Les plafonds MUST s'appliquer avant le premier appel payant.
- Les nouvelles tentatives MUST être bornées et comptées dans le plafond.
- Une erreur qui condamne tous les appels suivants (crédits épuisés, clé invalide) MUST
  interrompre les appels au lieu de les répéter pour chaque article.

**Raison** : un pic de volume ou une boucle d'erreurs ne doit jamais produire de facture imprévue.

### IV. Aucune panne silencieuse (NON NÉGOCIABLE)

- Un run qui n'a pas rempli sa fonction pour une raison technique MUST être signalé en échec.
- « Rien de pertinent » et « rien n'a pu être évalué » MUST être deux résultats distincts, dans
  les journaux comme dans le statut du run.
- Une source inaccessible, invalide ou durablement muette MUST être visible.
- Toute erreur absorbée pour laisser le run continuer MUST être journalisée avec sa cause.

**Raison** : du 7 novembre au 20 décembre 2026, 76 runs affichés en succès n'ont rien produit,
faute de crédits LLM, sans aucune alerte.

### V. Aucun article perdu (NON NÉGOCIABLE)

- Tout article détecté MUST aboutir à un état final explicite : évalué, ou écarté par une règle
  documentée et journalisée.
- Un échec technique n'est pas un état final : l'article MUST rester éligible au run suivant.
- Un article MUST NOT être marqué comme traité avant la réussite de son évaluation.
- La fenêtre de collecte MUST NOT dépasser un article encore en attente.

**Raison** : marquer un article comme vu malgré un échec le fait disparaître définitivement.

**Articulation avec le principe III** : le plafond limite ce qui est traité pendant un run, pas ce
qui finit par l'être. Les articles au-delà du plafond MUST être reportés, ou écartés par une règle
documentée et journalisée.

## Contraintes du projet

- Le digest MUST rester un flux RSS lisible par un lecteur standard, à une adresse stable.
- `sources.opml` MUST rester l'unique source de vérité des flux suivis.
- Le dépôt est public : aucun secret ni donnée personnelle ne MUST y figurer, journaux compris.
- Les contenus issus des flux et des LLM MUST être traités comme non fiables avant publication.
- Les prompts MUST rester isolés du code d'orchestration.
- Toute nouvelle dépendance SHOULD être évitée ; si elle est retenue, le plan MUST la justifier.

## Flux de travail et contrôles qualité

- Toute évolution de comportement MUST partir d'une spécification. Une correction mineure, une
  mise à jour de source ou un ajustement de prompt peut s'en dispenser.
- Chaque plan MUST vérifier sa conformité aux cinq principes.
- Les règles liées aux principes III, IV et V MUST être couvertes par des tests automatisés, sans
  appel réseau ni LLM réel.
- Les tests MUST réussir avant l'exécution du digest en production.
- `README.md`, `CHANGELOG.md` et `MEMORY.md` MUST rester cohérents avec le comportement réel.

## Governance

- Cette constitution prévaut sur les autres documents du projet.
- Un amendement MUST être validé par le propriétaire du dépôt et motivé dans `CHANGELOG.md`.
- Le versionnement est sémantique : MAJOR pour un principe retiré ou redéfini, MINOR pour un
  principe ou une section ajoutés, PATCH pour une clarification.
- La conformité MUST être vérifiée à chaque plan et à chaque audit de convergence.
- Une dérogation MUST être écrite dans le plan concerné, avec sa justification et sa durée.

**Version**: 1.0.0 | **Ratified**: 2026-12-20 | **Last Amended**: 2026-12-20
