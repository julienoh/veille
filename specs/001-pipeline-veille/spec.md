# Feature Specification: Pipeline de veille IA & Cyber (spec de référence)

**Feature Branch**: aucune (travail local sur `main`)

**Created**: 2026-12-20

**Status**: Draft

**Input**: User description: "Spec de référence unique pour l'ensemble du pipeline veille existant :
collecte des flux, plafonnement, scoring, déduplication, synthèse, publication, journaux d'audit.
Décrire le comportement voulu conformément à la constitution, et non recopier le comportement
actuel, afin que l'audit de convergence révèle les écarts."

> Cette spec décrit ce que le pipeline **doit** faire. Une partie est déjà en place, une autre non.
> Elle ne présume pas de l'état du code : l'écart se mesure avec `/speckit-converge`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Lire un digest pertinent chaque matin (Priority: P1)

Le lecteur, responsable sécurité ou technique, reçoit dans son lecteur RSS un bulletin en français
qui résume l'essentiel des sources suivies, sans avoir à les parcourir lui-même.

**Why this priority**: c'est la raison d'être du projet.

**Independent Test**: lancer un run sur un jeu de flux connus et vérifier que le bulletin obtenu
contient les articles attendus, classés par catégorie, avec des liens valides.

**Acceptance Scenarios**:

1. **Given** des articles récents dont certains sont pertinents, **When** un run se termine,
   **Then** un nouveau bulletin unique apparaît dans le lecteur RSS, organisé par catégorie.
2. **Given** un article retenu, **When** le lecteur consulte le bulletin, **Then** il y trouve une
   synthèse en français, le lien vers la source, le score et sa justification.
3. **Given** trois articles d'une même catégorie sur le même événement, **When** le bulletin est
   produit, **Then** l'événement est présenté une fois, à partir de l'article de référence.
4. **Given** des articles tous évalués mais aucun pertinent, **When** le run se termine, **Then** le
   bulletin précédent reste en place et le run est consigné comme « rien de pertinent ».
5. **Given** un run non en échec dans la journée, **When** un autre créneau démarre, **Then** il s'arrête
   sans collecte, sans appel LLM et sans rien modifier.
6. **Given** un premier créneau en échec ou jamais lancé, **When** le créneau suivant démarre, **Then** il
   produit le digest de la journée.

---

### User Story 2 - Être averti quand la veille ne fonctionne plus (Priority: P1)

Le mainteneur apprend rapidement que le pipeline ne remplit plus sa fonction, avec une cause
compréhensible, sans devoir consulter les journaux de sa propre initiative.

**Why this priority**: une veille muette est prise pour une actualité calme. Une panne de ce type a
duré du 7 novembre au 20 décembre 2026 sans être vue.

**Independent Test**: simuler un service LLM qui refuse tous les appels et vérifier que le run est en
échec, que la cause est indiquée et que le mainteneur est averti.

**Acceptance Scenarios**:

1. **Given** des crédits LLM épuisés, **When** un run s'exécute, **Then** il est signalé en échec
   avec la cause « crédits épuisés » et cesse d'appeler le service.
2. **Given** une source qui répond par une erreur ou un contenu illisible, **When** la collecte
   s'exécute, **Then** les autres sources sont traitées et l'erreur est journalisée avec sa cause.
3. **Given** une source en erreur sur plusieurs runs consécutifs, **When** le seuil d'alerte est
   atteint, **Then** elle est signalée comme durablement défaillante.
4. **Given** une panne qui touche plusieurs runs d'affilée, **When** le lecteur ouvre son lecteur RSS,
   **Then** il y trouve un seul message d'alerte avec la cause, et le dernier bulletin reste lisible.
5. **Given** un run où une minorité d'évaluations échoue, **When** il se termine, **Then** le bulletin
   est publié et le run est consigné comme « dégradé », avec le nombre d'échecs.

---

### User Story 3 - Ne perdre aucun article à cause d'un incident (Priority: P1)

Après une panne ou un pic de volume, le lecteur retrouve les articles concernés dans un bulletin
ultérieur, sans intervention sur les données.

**Why this priority**: un article marqué comme traité à tort disparaît sans laisser de trace.

**Independent Test**: faire échouer l'évaluation de dix articles, rétablir le service, relancer, et
vérifier que les dix articles sont évalués.

**Acceptance Scenarios**:

1. **Given** un article dont l'évaluation a échoué, **When** le run suivant s'exécute, **Then**
   l'article est de nouveau proposé à l'évaluation.
2. **Given** des articles retenus dont la synthèse a échoué, **When** le run suivant s'exécute,
   **Then** ils sont de nouveau candidats à la publication.
3. **Given** plusieurs runs manqués ou en échec, **When** le service est rétabli, **Then** la collecte
   couvre toute la période depuis le dernier run réussi, dans la limite de ce que publient encore
   les flux.
4. **Given** un article déjà évalué avec succès, **When** un run suivant le rencontre à nouveau,
   **Then** il n'est ni réévalué ni republié pendant la durée de mémorisation.

---

### User Story 4 - Maîtriser la dépense (Priority: P2)

Le mainteneur connaît à l'avance le nombre maximal d'appels payants d'un run, quel que soit le volume
d'actualité ou le nombre d'erreurs.

**Why this priority**: la dépense LLM est le seul coût du projet.

**Independent Test**: soumettre un volume très supérieur au plafond et vérifier que le nombre d'appels
ne le dépasse pas et que le sort des articles excédentaires est consigné.

**Acceptance Scenarios**:

1. **Given** 500 articles nouveaux et un plafond de 200, **When** un run s'exécute, **Then** au plus
   200 articles sont évalués, les plus récents d'abord.
2. **Given** une source très volumineuse, **When** elle dépasse son plafond propre, **Then** les
   autres sources conservent leur place dans le budget du run.
3. **Given** des articles reportés faute de budget, **When** un run suivant dispose de budget, **Then**
   ils sont évalués ; ceux qui attendent depuis plus de 72 heures sont abandonnés et journalisés.
4. **Given** un échec passager du service LLM, **When** l'appel est retenté, **Then** le nombre de
   tentatives reste borné et compris dans le budget du run.
5. **Given** un run qui publie un bulletin, **When** le lecteur arrive à la fin du bulletin, **Then** il
   y lit le coût du run en dollars, signalé partiel si le prix d'un appel manque.

---

### User Story 5 - Comprendre et ajuster la sélection (Priority: P2)

Le mainteneur comprend pourquoi un article a été retenu ou rejeté, puis ajuste les sources, les
critères ou les modèles sans modifier la logique du pipeline.

**Why this priority**: la qualité de la veille dépend d'ajustements réguliers.

**Independent Test**: prendre un article rejeté, retrouver son score et sa raison, puis changer de
modèle par configuration et relancer.

**Acceptance Scenarios**:

1. **Given** un run terminé, **When** le mainteneur consulte l'audit, **Then** il voit pour chaque
   article évalué son score, sa décision et sa raison.
2. **Given** une source ajoutée à la liste des sources, **When** le run suivant s'exécute, **Then**
   elle est prise en compte sans autre modification.
3. **Given** un autre modèle pris en charge, **When** la configuration est changée, **Then** le
   pipeline fonctionne sans autre modification.

### Edge Cases

- **Même article dans deux flux** : une même adresse rencontrée deux fois dans un run n'est évaluée
  qu'une fois.
- **Article sans date** : il est admis, mais passe après les articles datés dans le budget.
- **Article sans adresse ou sans titre** : il est identifié par l'information disponible ; sans
  aucune des deux, il est écarté et journalisé.
- **Article qui fait toujours échouer le LLM** : il est abandonné et journalisé après 3 échecs lors
  de runs non en échec, au lieu de consommer du budget à chaque run.
- **Source qui ne publie plus** : sans erreur technique, elle est signalée comme muette après
  30 jours sans nouvel article.
- **Réponse LLM invalide** (format illisible, score hors échelle, décision inconnue) : elle compte
  comme une évaluation en échec, jamais comme un rejet.
- **Score et décision contradictoires** : la décision est déduite du score.
- **Déduplication en échec** : tous les articles de la catégorie sont conservés et le run est dégradé.
- **Regroupement de doublons incohérent** (référence absente du groupe ou inconnue) : le groupe est
  ignoré, aucun article n'est retiré.
- **Toutes les synthèses en échec** : le bulletin précédent reste en place et le run est en échec.
- **État persistant absent ou illisible** : la collecte repart sur la fenêtre initiale, avec une
  erreur visible.
- **Échec de la publication ou de l'enregistrement de l'état** : le run est en échec et la période
  reste à couvrir.
- **Contenu hostile dans un flux** (balises, liens piégés, consignes adressées au LLM) : il ne modifie
  ni la structure du bulletin ni le traitement des autres articles.
- **Échec de la publication du message d'alerte** : la notification de l'outil d'exécution reste
  envoyée.
- **Aucun article nouveau** : le run réussit, sauf si toutes les sources sont en erreur.

## Requirements *(mandatory)*

### Functional Requirements

**Collecte**

- **FR-001**: Le système MUST lire la liste des sources et leurs catégories depuis un unique fichier
  de sources, importable dans un lecteur RSS standard.
- **FR-002**: Le système MUST collecter les articles publiés depuis le dernier run réussi, avec un
  chevauchement de 60 minutes, ou sur une fenêtre initiale de 14 heures sans état valide.
- **FR-003**: Le système MUST détecter et journaliser toute source inaccessible, hors délai, en erreur
  ou au contenu illisible, sans interrompre la collecte des autres.
- **FR-004**: Le système MUST borner le temps d'attente de chaque source.
- **FR-005**: Le système MUST n'évaluer qu'une fois un même article au sein d'un run et entre les runs,
  pendant une durée de mémorisation de 14 jours.

**Budget**

- **FR-006**: Le système MUST appliquer, avant tout appel payant, un plafond de 50 articles par source
  et de 200 articles par run, en priorité aux plus récents.
- **FR-007**: Le système MUST reporter aux runs suivants les articles au-delà du plafond, même s'ils ont
  quitté leur flux entre-temps. Un article encore en attente 72 heures après son premier report lors
  d'un run qui n'est pas en échec MUST être abandonné, et cet abandon journalisé individuellement.
- **FR-008**: Le système MUST borner la taille de chaque réponse LLM et le nombre de tentatives par
  appel, et compter ces tentatives dans le budget du run.
- **FR-009**: Le système MUST cesser tout appel LLM dès qu'une erreur condamne les appels suivants
  (crédits épuisés, clé refusée).

**Évaluation**

- **FR-010**: Le système MUST attribuer à chaque article un score de 1 à 5, un à trois thèmes et une
  raison, à partir de critères modifiables séparément de la logique du pipeline.
- **FR-011**: Le système MUST retenir les articles de score 3 ou plus et archiver les autres.
- **FR-012**: Le système MUST valider chaque réponse d'évaluation et traiter toute réponse invalide
  comme un échec.
- **FR-013**: Le système MUST marquer un article comme traité seulement après une évaluation réussie
  et, s'il est retenu, après sa publication ou son retrait motivé.
- **FR-014**: Le système MUST garder éligible au run suivant tout article dont l'évaluation ou la
  synthèse a échoué.

**Déduplication et synthèse**

- **FR-014a**: Le système MUST abandonner, et journaliser individuellement, un article dont
  l'évaluation ou la synthèse a échoué lors de 3 runs non en échec.
- **FR-015**: Le système MUST regrouper, au sein d'une catégorie, les articles retenus qui couvrent le
  même fait, et conserver un article de référence par groupe.
- **FR-016**: Le système MUST produire pour chaque catégorie une synthèse en français fondée
  uniquement sur les informations fournies par les articles, avec un lien vers chaque source citée.
- **FR-017**: Le système MUST limiter la synthèse à 20 articles par catégorie, par score décroissant,
  et journaliser les articles retenus mais non synthétisés.
- **FR-018**: Le système MUST afficher, pour chaque article transmis à la synthèse, son score initial
  et sa raison, sans dépendre du texte produit par le LLM.

**Publication**

- **FR-019**: Le système MUST publier un bulletin unique par run productif, dans un flux RSS valide, à
  une adresse stable, avec un identifiant propre à chaque bulletin.
- **FR-020**: Le système MUST neutraliser tout contenu issu des flux ou des LLM avant publication, et
  n'accepter que des liens web.
- **FR-021**: Le système MUST conserver le dernier bulletin valide quand aucun nouveau n'est produit, y
  compris quand un message d'alerte est ajouté au flux.
- **FR-036**: Le système MUST terminer chaque bulletin par le coût total des appels LLM de son run, en
  dollars, arrondi à trois décimales. Le prix de chaque appel MUST être celui que le fournisseur déclare
  avoir facturé, jamais une estimation. Si des prix manquent, le total MUST être signalé partiel, ou
  « inconnu » si aucun n'est déclaré.

**Résultat du run et alertes**

- **FR-022**: Le système MUST attribuer à chaque run un résultat unique : « publié », « rien de
  nouveau », « rien de pertinent », « dégradé » ou « échec ».
- **FR-023**: Le système MUST conclure à l'échec si les appels LLM sont interrompus au titre de
  FR-009, si plus de la moitié des évaluations échouent, si toutes les synthèses échouent, si toutes
  les sources sont en erreur, ou si l'état ou le bulletin ne peut être enregistré.
- **FR-024**: Le système MUST faire apparaître un run en échec comme tel dans l'outil qui l'exécute.
- **FR-025**: Le système MUST avertir le mainteneur d'un échec par la notification de l'outil
  d'exécution et par un message dans le flux RSS du digest, indiquant la cause et la date de début.
  Il MUST publier un seul message par panne, c'est-à-dire par suite ininterrompue de runs en échec.
- **FR-026**: Le système MUST signaler comme durablement défaillante toute source en erreur pendant 5
  runs consécutifs.
- **FR-026a**: Le système MUST signaler comme muette toute source sans nouvel article depuis 30 jours.
- **FR-027**: Le système MUST n'avancer le repère du dernier run réussi que si le run n'est pas en
  échec.

**Audit et exploitation**

- **FR-028**: Le système MUST consigner pour chaque run son résultat, les modèles utilisés, son coût
  (calculé selon FR-036), même sans bulletin, et le nombre d'articles détectés, évalués, retenus,
  dédupliqués, écartés, reportés, abandonnés et en échec.
- **FR-029**: Le système MUST rendre consultables le score, la décision et la raison de chaque article
  évalué pendant 30 jours.
- **FR-030**: Le système MUST consigner chaque erreur avec sa date, son étape, sa cible et sa cause.
- **FR-031**: Le système MUST supprimer les entrées d'audit de plus de 30 jours.
- **FR-032**: Le système MUST exclure tout secret des journaux et des fichiers publiés.
- **FR-033**: Le système MUST permettre de changer le modèle de filtrage ou de synthèse par la seule
  configuration.
- **FR-034**: Le système MUST produire un digest planifié par jour, attendu le matin, ou plus tard si
  l'outil d'exécution prend du retard. Il MUST prévoir quatre créneaux entre 6 h et 12 h, heure de Paris ;
  un créneau MUST s'arrêter sans rien modifier si un run non en échec a déjà eu lieu dans la journée,
  comptée de 6 h à 6 h. Un run à la demande s'exécute toujours. Une modification du dépôt lance les tests,
  pas un digest. Deux runs MUST NOT modifier l'état en même temps.
- **FR-035**: Le système MUST refuser de s'exécuter en production si ses tests automatisés échouent.

### Key Entities

- **Source** : flux suivi ; nom, adresse, catégorie, état de santé (dernier succès, échecs consécutifs).
- **Article** : élément issu d'une source ; identifiant stable, titre, adresse, résumé, date, catégorie,
  état (en attente, reporté, évalué, publié, écarté, abandonné, en échec), date du premier report.
- **Évaluation** : score, thèmes, raison et décision attachés à un article.
- **Groupe de doublons** : articles d'une catégorie couvrant le même fait, avec un article de référence.
- **Bulletin** : publication d'un run ; identifiant, date, synthèses par catégorie, détail des scores.
- **Alerte** : message publié dans le flux pour une panne ; cause, date de début.
- **Run** : exécution du pipeline ; début, résultat, compteurs, modèles, erreurs.
- **État persistant** : articles déjà traités, articles en attente et repère du dernier run réussi.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Une panne complète du service LLM est signalée au mainteneur dès le premier run touché,
  contre 44 jours sans signalement lors de l'incident de fin 2026.
- **SC-002**: 100 % des articles détectés ont un état consigné à la fin de chaque run.
- **SC-003**: Après une panne de 24 heures, 100 % des articles encore présents dans les flux et non
  évalués pendant la panne sont pris en charge par les runs suivants.
- **SC-004**: Aucun run ne dépasse son nombre maximal d'appels payants, même avec dix fois le volume
  habituel d'articles ou une panne du service.
- **SC-005**: En cas de crédits épuisés, un run effectue au plus 3 appels refusés avant de s'arrêter.
- **SC-006**: 100 % des sources en erreur lors d'un run figurent dans son journal.
- **SC-007**: Le mainteneur identifie la cause d'un run en échec en moins de 2 minutes.
- **SC-008**: Changer de modèle pris en charge ne demande de modifier que des valeurs de configuration.
- **SC-009**: Aucune entrée d'audit de plus de 30 jours ne subsiste après un run.
- **SC-010**: Une panne, quelle que soit sa durée, produit exactement un message d'alerte dans le flux.

## Assumptions

- Il y a un seul lecteur, qui est aussi le mainteneur. Le flux reste néanmoins public.
- Les valeurs de collecte, de plafond, de mémorisation et de rétention reprennent les réglages actuels.
- Les seuils « plus de la moitié des évaluations », « 5 runs consécutifs » et « 3 appels refusés » sont
  validés par le propriétaire le 2026-12-20, de même que le report de 72 heures, le double canal
  d'alerte, l'abandon après 3 échecs techniques et le signalement des sources muettes à 30 jours.
- L'heure exacte des runs n'est pas garantie par le service d'exécution : retards et runs sautés sont
  absorbés par la fenêtre de collecte.
- Un article retiré d'un flux avant d'avoir été collecté ne peut pas être récupéré.
- La déduplication reste limitée à une catégorie.
- **Hors périmètre** : enrichissement du contenu des articles, déduplication entre catégories, mémoire
  des sujets, retour de pertinence par le lecteur, récupération des articles perdus depuis le
  7 novembre 2026.
- **Dépendances** : disponibilité du service d'exécution et de publication, d'au moins un fournisseur
  LLM crédité, et des flux tiers.
