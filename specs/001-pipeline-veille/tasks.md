---

description: "Liste des tâches — mise en conformité du pipeline veille avec la spec 001"
---

# Tasks: Pipeline de veille IA & Cyber (spec de référence)

**Input**: Design documents from `specs/001-pipeline-veille/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: inclus. La constitution impose des tests automatisés, sans réseau ni LLM réel, pour les
règles des principes III, IV et V. Les écrire avant le code et vérifier qu'ils échouent.

**Organization**: une phase par user story. Les trois stories P1 sont ordonnées US2 → US3 → US1,
comme dans l'ordre de mise en œuvre du plan : rendre une panne visible et sans perte passe avant la
qualité du bulletin.

**Projet brownfield** : chaque tâche modifie un fichier existant, sauf mention « nouveau ».
Les citations `data-model.md : Entité.champ` renvoient aux règles canoniques des champs.

## Format: `[ID] [P?] [Story] Description`

- **[P]** : parallélisable (fichiers différents, aucune dépendance sur une tâche non terminée)
- **[Story]** : user story de rattachement (US1 à US5)

---

## Phase 1: Setup

**Purpose**: environnement local et paramètres partagés

- [X] T001 Ajouter `.venv/` et `__pycache__/` à `.gitignore`
- [X] T002 Ajouter dans la section Configuration de `digest.py` les paramètres du plan, avec leur commentaire : `FETCH_TIMEOUT_SECONDS = 15`, `LLM_TIMEOUT_SECONDS = 60`, `LLM_TRANSIENT_RETRIES = 2`, `MAX_LLM_RETRIES_PER_RUN = 20`, `PENDING_MAX_AGE_HOURS = 72`, `MAX_TECHNICAL_FAILURES = 3`, `SOURCE_FAILURE_THRESHOLD = 5`, `SOURCE_SILENT_DAYS = 30`, `EVALUATION_FAILURE_RATIO = 0.5`
- [X] T003 [P] Créer `tests/fakes.py` (nouveau) : faux client LLM programmable (réponses, exceptions 402, 429, 5xx, délai dépassé) et faux téléchargeur HTTP (statut, contenu, délai dépassé), sans accès réseau

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: briques partagées par toutes les stories

**⚠️ CRITICAL**: aucune story ne commence avant la fin de cette phase

- [X] T004 [P] Écrire `tests/test_state.py` (nouveau) : écriture atomique, fichier absent ou illisible → valeur par défaut et erreur `state`, aller-retour de chaque fichier de `contracts/state-and-logs.md`
- [X] T005 [P] Écrire `tests/test_outcome.py` (nouveau) : chaque branche de la règle de résultat, dans l'ordre de `data-model.md : Run.outcome`, y compris le seuil `EVALUATION_FAILURE_RATIO`
- [X] T006 [P] Écrire `tests/test_llm_client.py` (nouveau) : 402 et 401 → `LLMFatalError` après un seul appel ; 429 et 5xx → au plus 2 nouvelles tentatives ; réponse vide → `LLMInvalidResponse` sans nouvelle tentative ; budget épuisé → `LLMBudgetExhausted`
- [X] T007 [P] Créer `state.py` (nouveau) : lecture et écriture atomiques de `seen.json`, `pending.json`, `last_success.json` et `state.json` selon `contracts/state-and-logs.md` ; structures `data-model.md : Entrée en attente` et `data-model.md : Panne et état global` ; déplacer `load_seen`, `save_seen`, `load_last_success`, `save_last_success` depuis `digest.py`
- [X] T008 [P] Créer `outcome.py` (nouveau) : fonction pure qui calcule `data-model.md : Run.outcome` et `data-model.md : Run.cause` à partir des compteurs de `data-model.md : Run`
- [X] T009 Réécrire `llm_client.py` selon research R3 : `max_retries=0` et délai `LLM_TIMEOUT_SECONDS` sur les deux SDK ; exceptions `LLMFatalError`, `LLMTransientError`, `LLMInvalidResponse`, `LLMBudgetExhausted` ; nouvelles tentatives bornées avec attente de 2 puis 8 s ; classe `LLMBudget` qui compte chaque tentative et cesse tout appel après une erreur fatale
- [X] T010 Restructurer `digest.py` : `main()` délègue à `run_pipeline(now, deps)`, où `deps` injecte téléchargeur, client LLM et horloge ; `run_pipeline` renvoie un objet Run (`data-model.md : Run.started_at`, compteurs, `data-model.md : Run.outcome`)

**Checkpoint**: `python -m unittest discover -s tests` passe sur T004 à T006

---

## Phase 3: User Story 2 - Être averti quand la veille ne fonctionne plus (Priority: P1) 🎯 MVP

**Goal**: une panne est signalée dès le premier run touché, avec sa cause, dans GitHub et dans Reeder.

**Independent Test**: quickstart, scénarios 2, 3 et 5. Un LLM simulé qui répond 402 donne un run en
échec, un seul appel refusé et une seule alerte dans le flux.

### Tests for User Story 2

- [X] T011 [P] [US2] Ajouter à `tests/test_collection.py` les tests de collecte : 404, délai dépassé, exception réseau, contenu illisible → source en erreur ; `bozo` avec entrées → avertissement seulement ; les autres sources sont traitées
- [X] T012 [P] [US2] Écrire `tests/test_publish.py` (nouveau) : alerte présente si panne ouverte, `guid` fixe d'une exécution à l'autre, alerte placée avant le bulletin, bulletin précédent intact (`contracts/rss-feed.md`)
- [X] T013 [P] [US2] Écrire `tests/test_pipeline.py` (nouveau) : 402 → `echec`, code de sortie 1, un seul appel ; trois runs en panne → un seul `guid` d'alerte ; reprise → alerte retirée ; toutes les sources en erreur → `echec` ; minorité d'échecs → `degrade`

### Implementation for User Story 2

- [X] T014 [US2] Implémenter dans `collection.py` le téléchargement avec `httpx` et délai `FETCH_TIMEOUT_SECONDS`, puis l'analyse `feedparser` et le classement d'erreur de research R1 ; remplacer l'appel direct dans `fetch_recent_articles` de `digest.py`
- [X] T015 [US2] Tenir la santé des sources dans `collection.py` et `state.py` : `data-model.md : Source.consecutive_failures`, `data-model.md : Source.last_error`, `data-model.md : Source.last_success_at`, `data-model.md : Source.last_entry_at` ; états dérivés `defaillante` et `muette` (FR-026a, `SOURCE_SILENT_DAYS`) ; retrait des sources absentes de l'OPML
- [X] T016 [US2] Dans `digest.py`, intercepter `LLMFatalError` : arrêt de tous les appels du run, cause en clair (« crédits LLM épuisés », « clé API refusée ») et résultat `echec` calculé par `outcome.py`
- [X] T017 [US2] Dans `digest.py`, convertir toute exception imprévue en `echec` de cause « erreur interne », écrire la dernière ligne `RESULTAT=… CAUSE=…` et sortir avec le code de `contracts/run-outcome.md`
- [X] T018 [US2] Gérer la panne dans `state.py` et `digest.py` : ouverture au premier échec (`data-model.md : Panne et état global`, champs `started_at`, `cause`, `runs_failed`), incrément aux échecs suivants, clôture et entrée de reprise dans `logs/audit-errors.md` au premier run non en échec
- [X] T019 [US2] Créer `publish.py` (nouveau) : y déplacer `write_rss` et `md_to_html` depuis `digest.py`, générer le flux depuis `state.json` (dernier bulletin et alerte), avec titre, contenu et `guid` conformes à `contracts/rss-feed.md`
- [X] T020 [US2] Ajouter dans `publish.py` le pied de bulletin « Sources à vérifier » (sources `defaillante` ou `muette`) et la mention des articles reportés si le run est `degrade`
- [X] T021 [US2] Générer `logs/sources-health.md` à chaque run dans `audit.py`, et ajouter la colonne Sources KO au résumé
- [X] T022 [US2] Modifier `.github/workflows/digest.yml` selon `contracts/run-outcome.md` : `id` et `continue-on-error: true` sur `Run digest`, étape finale en échec si le digest a échoué, `timeout-minutes: 30`, ajout de `state.json`, `pending.json` et `logs/sources-health.md` au `git add`

**Checkpoint**: T011 à T013 passent ; une panne simulée est visible et unique dans le flux

---

## Phase 4: User Story 3 - Ne perdre aucun article à cause d'un incident (Priority: P1)

**Goal**: aucun article n'est marqué comme traité avant son état final ; un incident se rattrape seul.

**Independent Test**: quickstart, scénario 3. Dix évaluations en échec, puis un run sain : les dix
articles sont évalués.

### Tests for User Story 3

- [X] T023 [P] [US3] Ajouter à `tests/test_pipeline.py` : run en échec → `seen.json`, `pending.json` et `last_success.json` inchangés ; évaluation en échec dans un run `degrade` → article dans `pending.json` puis évalué au run suivant ; synthèse en échec → évaluation conservée et article publié au run suivant
- [X] T024 [P] [US3] Ajouter à `tests/test_collection.py` : même adresse dans deux flux → une seule évaluation ; article sans adresse ni titre → écarté et journalisé ; articles en attente servis avant les nouveaux
- [X] T025 [P] [US3] Ajouter à `tests/test_state.py` : trois échecs techniques lors de runs non en échec → abandon journalisé ; un échec lors d'un run en échec n'incrémente pas `attempts`

### Implementation for User Story 3

- [X] T026 [US3] Éliminer dans `digest.py` les doublons d'adresse au sein d'un run, et écarter avec journalisation tout article sans adresse ni titre (`data-model.md : Article.hash`)
- [X] T027 [US3] Déplacer le marquage de `seen.json` dans `digest.py` à l'état final, selon research R7 et le diagramme de transitions de `data-model.md : Article` : archivé après évaluation, retenu après écriture du bulletin, doublon ou hors limite après journalisation
- [X] T028 [US3] Placer dans `pending.json` les articles dont l'évaluation a échoué (`data-model.md : Entrée en attente.reason` = `evaluation_en_echec`, `data-model.md : Entrée en attente.attempts`), avec abandon journalisé au-delà de `MAX_TECHNICAL_FAILURES` (FR-014a)
- [X] T029 [US3] Placer dans `pending.json` les articles retenus d'une catégorie dont la synthèse a échoué (`data-model.md : Entrée en attente.reason` = `synthese_en_echec`, évaluation conservée), les réinjecter dans la synthèse suivante de leur catégorie, et les abandonner avec journalisation au-delà de `MAX_TECHNICAL_FAILURES` (FR-014a)
- [X] T030 [US3] Garantir dans `digest.py` qu'un run en échec n'écrit ni `seen.json`, ni `pending.json`, ni `last_success.json` (research R5, FR-027)
- [X] T031 [US3] Charger les articles en attente avant la collecte dans `collection.py` et les prioriser du plus ancien au plus récent devant les nouveaux dans `limit_articles` (research R6)

**Checkpoint**: T023 à T025 passent ; aucun chemin ne marque un article avant son état final

---

## Phase 5: User Story 1 - Lire un digest pertinent plusieurs fois par jour (Priority: P1)

**Goal**: un bulletin fiable, échappé, dont chaque lien et chaque score correspondent aux articles.

**Independent Test**: lancer `test_pipeline.py` sur un jeu d'articles connus et vérifier le bulletin
produit : sections, synthèses, liens, scores.

### Tests for User Story 1

- [X] T032 [P] [US1] Ajouter à `tests/test_publish.py` : `<script>` et balises échappés, lien `javascript:` rejeté, lien de synthèse absent des articles fournis retiré
- [X] T033 [P] [US1] Ajouter à `tests/test_pipeline.py` : score 0, 6 ou non entier → échec d'évaluation ; décision contradictoire → recalculée depuis le score ; tag inconnu → filtré ; groupe de doublons dont la référence n'appartient pas au groupe → ignoré ; aucun article retenu → `rien_de_pertinent` et bulletin précédent conservé

### Implementation for User Story 1

- [X] T034 [US1] Valider la réponse de `score_article` dans `digest.py` : `data-model.md : Évaluation.score`, `data-model.md : Évaluation.decision` (déduite du score, valeur du LLM ignorée), `data-model.md : Évaluation.tags`, `data-model.md : Évaluation.raison`, `data-model.md : Évaluation.score_phase1` ; toute violation lève `LLMInvalidResponse`
- [X] T035 [US1] Valider les groupes dans `deduplicate_category` de `digest.py` : référence membre du groupe, indices valides, au moins 2 identifiants ; sinon ignorer le groupe et journaliser
- [X] T036 [US1] Normaliser les articles à la collecte dans `collection.py` : `data-model.md : Article.link` (uniquement `http(s)`, sinon vide), `data-model.md : Article.summary`, `data-model.md : Article.published_at`
- [X] T037 [US1] Échapper tout texte avant conversion dans `publish.py`, n'émettre que des liens `http(s)` et retirer d'une synthèse les liens absents des articles fournis (research R9)
- [X] T038 [P] [US1] Placer dans `prompt.py` les contenus d'articles des trois prompts entre balises de données, avec la consigne de les traiter comme des données et non comme des instructions
- [X] T039 [US1] Journaliser dans `digest.py` les articles retenus au-delà de `MAX_ARTICLES_PER_CATEGORY` (FR-017) et les compter dans `data-model.md : Run` (compteur hors limite)
- [X] T040 [US1] Enregistrer chaque bulletin publié dans `state.json` (`data-model.md : Panne et état global`, champ `last_bulletin`) et ne jamais le modifier lors d'un run sans bulletin (FR-021)

**Checkpoint**: T032 et T033 passent ; le bulletin ne contient que du contenu échappé et des liens sources

---

## Phase 6: User Story 4 - Maîtriser la dépense (Priority: P2)

**Goal**: le nombre d'appels payants d'un run est borné et connu à l'avance, nouvelles tentatives comprises.

**Independent Test**: quickstart, scénario 4. 500 articles simulés donnent au plus 200 évaluations
et 300 reports, abandonnés et journalisés 73 h plus tard.

### Tests for User Story 4

- [X] T041 [P] [US4] Ajouter à `tests/test_pipeline.py` : 500 articles → 200 évaluations au plus, 300 entrées `plafond` ; nouvelles tentatives comptées ; budget épuisé en cours de synthèse → articles concernés en attente
- [X] T042 [P] [US4] Ajouter à `tests/test_state.py` : entrée `plafond` abandonnée après `PENDING_MAX_AGE_HOURS` ; délai non démarré lors d'un run en échec

### Implementation for User Story 4

- [X] T043 [US4] Construire dans `digest.py` un `LLMBudget` par run (200 évaluations + 2 appels par catégorie + `MAX_LLM_RETRIES_PER_RUN`) et y faire passer les trois phases
- [X] T044 [US4] Placer les articles écartés par `limit_articles` ou par budget épuisé dans `pending.json` avec `data-model.md : Entrée en attente.reason` = `plafond` et `data-model.md : Entrée en attente.first_deferred_at` fixé lors d'un run non en échec
- [X] T045 [US4] Abandonner et journaliser individuellement dans `digest.py` les entrées `plafond` plus vieilles que `PENDING_MAX_AGE_HOURS`

**Checkpoint**: T041 et T042 passent

---

## Phase 7: User Story 5 - Comprendre et ajuster la sélection (Priority: P2)

**Goal**: chaque décision est traçable pendant 30 jours ; journaux purgés et sans secret.

**Independent Test**: quickstart, scénario 8, et lecture du détail d'un article rejeté dans l'artefact.

### Tests for User Story 5

- [X] T046 [P] [US5] Écrire `tests/test_audit.py` (nouveau) : purge des lignes `| AAAA-MM-JJ HH:MM UTC |` de plus de 30 jours dans le résumé et les erreurs ; migration de l'ancien en-tête avec `—` ; masquage de `sk-…` et `Bearer …`

### Implementation for User Story 5

- [X] T047 [US5] Corriger dans `audit.py` les motifs `_summary_line_pattern` et `_errors_line_pattern` pour reconnaître le suffixe ` UTC` (research R11)
- [X] T048 [US5] Ajouter au résumé de `audit.py` les colonnes Résultat, Reportés, Abandonnés, Échecs (`data-model.md : Run.outcome`) et migrer le fichier existant au premier passage (`contracts/state-and-logs.md`)
- [X] T049 [US5] Étendre `logs/audit-details.md` dans `audit.py` aux articles reportés et abandonnés, avec leur motif
- [X] T050 [US5] Masquer les motifs de clé dans `_explain_error` de `audit.py` et ajouter les étapes `budget`, `publication`, `interne` (research R12)
- [X] T051 [US5] Ajouter à `tests/test_llm_client.py` un test qui change le modèle de filtrage et de synthèse par la seule configuration, pour chacun des deux préfixes pris en charge (FR-033, SC-008)

**Checkpoint**: T046 et T051 passent ; `audit-summary.md` ne garde que 30 jours

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T052 [P] Mettre à jour `README.md` : architecture (§1), paramètres (§5), maintenance avec résultats de run, alerte et santé des sources (§6), choix techniques (§7), feuille de route sans le multi-fournisseur déjà livré (§8)
- [X] T053 [P] Ajouter à `CHANGELOG.md` une entrée datée décrivant les corrections, avec la panne du 7 novembre au 20 décembre 2026 comme motif
- [X] T054 [P] Corriger `MEMORY.md` : modèles DeepSeek via OpenRouter, nouvelles décisions, panne et décisions du 2026-12-20 (report de 72 h, double alerte, FR-014a, FR-026a)
- [X] T055 Exécuter `python -m unittest discover -s tests -v` et les scénarios 1 à 5 et 8 de `specs/001-pipeline-veille/quickstart.md`
- [ ] T056 Après accord du propriétaire pour pousser et recharger les crédits : scénarios 6 et 7 de `specs/001-pipeline-veille/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)** : aucune dépendance
- **Foundational (Phase 2)** : après le Setup ; bloque toutes les stories
- **US2 (Phase 3)** : après la Phase 2 ; MVP
- **US3 (Phase 4)** : après la Phase 2 ; utilise le résultat de run d'US2 (T016 à T018) pour distinguer les runs en échec
- **US1 (Phase 5)** : après la Phase 2 ; T037 et T040 modifient `publish.py`, créé par T019
- **US4 (Phase 6)** : après US3 (réutilise `pending.json`, T028 et T031)
- **US5 (Phase 7)** : après la Phase 2 ; T048 dépend de `outcome.py` (T008)
- **Polish (Phase 8)** : après les stories retenues

### Within Each User Story

- Tests d'abord, en échec avant l'implémentation
- `state.py` et `outcome.py` avant `digest.py`
- `digest.py` est touché par beaucoup de tâches : les exécuter dans l'ordre des identifiants

### Parallel Opportunities

- T003 en parallèle de T001 et T002
- T004 à T008 en parallèle (fichiers distincts)
- Tests d'une story en parallèle : T011 à T013, T023 à T025, T032 et T033, T041 et T042
- T038 (`prompt.py`) en parallèle du reste d'US1
- T052 à T054 en parallèle
- US5 en parallèle d'US3 ou d'US1 (fichier `audit.py` hors T021)

---

## Parallel Example: User Story 2

```bash
Task: "Tests de collecte (404, délai, contenu illisible) dans tests/test_collection.py"
Task: "Tests d'alerte et de guid dans tests/test_publish.py"
Task: "Tests de bout en bout panne et reprise dans tests/test_pipeline.py"
```

---

## Implementation Strategy

### MVP First (User Story 2)

1. Phases 1 et 2
2. Phase 3 (US2) : une panne comme celle de novembre devient visible dès le premier run
3. **STOP and VALIDATE** : scénarios 2, 3 et 5 du quickstart
4. Pousser seulement avec l'accord du propriétaire (un push sur `main` déclenche un run)

### Incremental Delivery

1. MVP (US2) → panne visible
2. US3 → aucun article perdu
3. US1 → bulletin fiable et sûr
4. US4 → dépense bornée, nouvelles tentatives comprises
5. US5 → audit fiable et purgé
6. Documentation

---

## Notes

- T028 et T029 appliquent FR-014a ; T015 et T020 appliquent FR-026a (compléments validés le 2026-12-20).
- Aucun commit ni push sans accord explicite.

---

## Phase 9: Convergence

- [X] T057 CRITICAL — Publier dans le champ `description` du flux un contenu sûr (le HTML échappé de `md_to_html`, ou le texte échappé) au lieu du Markdown brut qui transporte tel quel le contenu des flux et du LLM, pour le bulletin comme pour l'alerte, dans `publish.py` (`build_bulletin`, `build_alert`, `write_feed`), et étendre `tests/test_publish.py` per Constitution (Contraintes : contenu non fiable), FR-020 (contradicts)
- [X] T058 CRITICAL — Journaliser toute réponse de déduplication inexploitable (aucun objet JSON) au lieu du `return articles` silencieux, compter chaque déduplication en échec dans `Run` (`outcome.py`) et classer le run `degrade` quand il est publié malgré un tel échec, dans `digest.py` et `outcome.py`, avec un test dans `tests/test_pipeline.py` per Constitution IV, spec Edge Cases « Déduplication en échec » (partial)
- [X] T059 Ajouter au résumé d'audit le nombre d'articles détectés (`run.detected`), distinguer « admis à l'évaluation » de « détectés », exclure les évaluations en échec de la colonne `Arch`, et corriger la légende de `Trouvés`, dans `digest.py` et `audit.py`, avec un test dans `tests/test_audit.py` per FR-028 (partial)
- [X] T060 Journaliser (étape `state`) l'absence de `last_success.json` qui déclenche la fenêtre initiale de 14 h dans `state.py`, et préciser dans `specs/001-pipeline-veille/contracts/state-and-logs.md` que l'absence de `pending.json` et `state.json` au premier run est normale per spec Edge Cases « État persistant absent ou illisible », contracts/state-and-logs.md (partial)
- [X] T061 Journaliser l'échec de lecture du flux existant lors de la migration du dernier bulletin dans `publish.py` (`load_existing_bulletin`) au lieu de renvoyer `None` en silence per Constitution IV (partial)
- [X] T062 Documenter dans `specs/001-pipeline-veille/data-model.md` les champs d'état ajoutés à l'implémentation, `Source.failing_since` et `outage.last_cause`, ou les retirer de `collection.py` et `state.py` per data-model.md (unrequested)

---

## Phase 10: Convergence

- [X] T063 Intercepter `LLMBudgetExhausted` levé par `deduplicate_category` dans la boucle de phase 2 de `digest.py` (conserver les articles de la catégorie, journaliser à l'étape `budget`, poursuivre sans classer le run en erreur interne), avec un test dans `tests/test_pipeline.py` où le budget s'épuise pendant la déduplication per FR-007, FR-008, contracts/run-outcome.md (contradicts)

---

## Phase 11: Convergence

- [X] T064 Masquer les secrets (`audit.mask_secrets`) dans la cause d'erreur d'une source avant de l'enregistrer dans `Source.last_error` (`collection.update_source_health`), donc avant son écriture dans `state.json`, `logs/sources-health.md` et le pied de bulletin, avec un test dans `tests/test_collection.py` per FR-032, data-model.md `Source.last_error` (R12) (partial)
