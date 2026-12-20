# Recherche et décisions techniques — 001-pipeline-veille

Point de départ : le code de `main` au 2026-12-20 (commit `ba747a4`). Chaque décision indique
l'exigence qu'elle sert, ce qui existe déjà et ce qui change.

## R1. Collecte des flux avec délai borné et détection d'erreur (FR-003, FR-004, FR-026)

- **Constat** : `feedparser.parse(url)` n'a pas de délai d'attente et ne lève pas d'exception sur
  une erreur HTTP ou un flux illisible ; il positionne `bozo` et `status`. Aucune erreur de collecte
  n'a été journalisée depuis juin 2026, sur 44 sources.
- **Décision** : télécharger chaque flux avec `urllib` (bibliothèque standard) et les en-têtes de
  `feedparser`, délai de 15 s, puis analyser les octets avec `feedparser`. **Révisé à
  l'implémentation** : `httpx` était prévu, mais schneier.com le refuse (403) alors qu'il accepte
  `urllib`, le client qu'utilisait déjà `feedparser`. Une source est en erreur si : exception réseau,
  délai dépassé, statut HTTP ≥ 400, ou contenu illisible (`bozo` sans aucune entrée). Un `bozo`
  avec entrées est un simple avertissement.
- **Alternatives écartées** : `socket.setdefaulttimeout` (global, touche aussi les clients LLM) ;
  nouvelle dépendance d'analyse RSS (inutile).

## R2. Santé des sources et sources muettes (FR-026, constitution IV)

- **Décision** : l'état persistant garde, par adresse de flux, le nombre d'échecs consécutifs, la
  dernière erreur, la date du dernier succès et la date de la dernière entrée publiée. Une source est
  « durablement défaillante » à 5 échecs consécutifs et « muette » sans entrée depuis 30 jours.
- **Signalement** : liste en pied de chaque bulletin, colonne dédiée du résumé d'audit, et fichier
  `logs/sources-health.md` régénéré à chaque run. Ni l'un ni l'autre ne fait échouer le run.
- **Source muette** : imposée par la constitution (IV) ; seuil de 30 jours validé par le
  propriétaire le 2026-12-20 et ajouté à la spec (FR-026a).

## R3. Classement des erreurs LLM et arrêt immédiat (FR-008, FR-009, SC-005)

- **Constat** : les SDK OpenAI et Anthropic réessaient seuls (2 fois par défaut), donc hors budget.
  En novembre-décembre, chaque article a provoqué son propre refus 402, soit 8 245 refus.
- **Décision** : `llm_client.py` désactive les nouvelles tentatives des SDK (`max_retries=0`), fixe
  un délai de 60 s par appel et classe chaque erreur :
  - **fatale** (402 crédits, 401/403 clé, modèle inconnu) : exception `LLMFatalError`, qui arrête
    tous les appels du run dès le premier refus ;
  - **passagère** (429, 5xx, délai, réseau) : au plus 2 nouvelles tentatives, avec attente de 2 puis
    8 s ;
  - **réponse invalide** (vide, JSON illisible, champs hors contrat) : échec de l'article, sans
    nouvelle tentative.
- **Budget** : un compteur par run borne toutes les tentatives : 200 évaluations, plus 2 appels par
  catégorie (déduplication, synthèse), plus 20 nouvelles tentatives. Budget épuisé = les articles
  restants sont reportés.

## R4. Résultat du run et code de sortie (FR-022 à FR-024, FR-027)

- **Décision** : une fonction pure calcule le résultat (`publie`, `rien_de_nouveau`,
  `rien_de_pertinent`, `degrade`, `echec`) à partir des compteurs du run. `digest.py` écrit l'audit,
  l'alerte et l'état, puis sort avec le code 1 en cas d'échec. Toute exception imprévue est convertie
  en échec de cause « erreur interne ».
- **Workflow** : l'étape `Run digest` passe en `continue-on-error: true` afin que le commit et le
  déploiement de l'alerte aient lieu, puis une dernière étape fait échouer le job si le digest a
  échoué. Le job reçoit `timeout-minutes: 30`.
- **Notification GitHub** : pour un workflow planifié, l'échec est notifié à la personne qui a
  modifié en dernier la planification, selon ses réglages de notification. À vérifier une fois
  (quickstart, scénario 6).

## R5. Un run en échec ne modifie pas l'état des articles (FR-013, FR-014, FR-027)

- **Décision** : en cas d'échec, rien n'est publié, `seen.json`, `pending.json` et
  `last_success.json` restent inchangés. Seuls l'audit, la santé des sources et l'alerte changent.
  La fenêtre de collecte ne bouge pas, donc les articles encore présents dans les flux sont collectés
  à nouveau au run suivant.
- **Coût** : les évaluations réussies d'un run en échec sont refaites au run suivant. C'est borné par
  le plafond, et nul en cas de crédits épuisés puisque l'arrêt est immédiat.

## R6. Articles en attente (FR-007, FR-014, constitution V)

- **Décision** : nouveau fichier `pending.json`, qui conserve le contenu complet de l'article pour
  qu'il survive à son retrait du flux. Trois motifs :
  - `plafond` : abandon 72 h après le premier report constaté lors d'un run non en échec ;
  - `evaluation_en_echec` : nouvel essai au run suivant ;
  - `synthese_en_echec` : l'évaluation est conservée et l'article rejoint la synthèse suivante.
- **Priorité dans le budget** : les articles en attente passent avant les nouveaux, du plus ancien au
  plus récent, puis les nouveaux du plus récent au plus ancien.
- **Article qui échoue toujours** : à température 0, une réponse invalide peut se répéter. Au bout de
  3 échecs lors de runs non en échec, l'article est abandonné avec le motif « échec technique
  répété » et journalisé. **Validé par le propriétaire le 2026-12-20 et ajouté à la spec (FR-014a)** : sans cette règle, un tel article
  consommerait du budget indéfiniment.

## R7. Marquage « traité » (FR-005, FR-013)

- **Décision** : `seen.json` garde son format (`{hash: date}`) mais change de sens : « état final
  atteint ». Un article archivé y entre après son évaluation ; un article retenu après l'écriture du
  bulletin, ou après son retrait au-delà des 20 articles d'une catégorie (journalisé, FR-017). Un
  dictionnaire du run élimine les doublons entre flux (constat : un même article BFM Tech évalué deux
  fois).

## R8. Validation des réponses LLM (FR-010 à FR-012)

- **Décision** : `score` est un entier de 1 à 5 et `tags` sont filtrés sur la liste autorisée
  (`autre` si vide). `raison` est ramenée à 300 caractères. La décision est recalculée depuis le
  score : la valeur du LLM est ignorée. Pour la déduplication, un groupe est ignoré si sa référence
  n'en fait pas partie ou si un indice est invalide.

## R9. Contenu non fiable et publication (FR-016, FR-020)

- **Constat** : `md_to_html` n'échappe pas le HTML et accepte tout lien.
- **Décision** : échapper le texte avant la conversion Markdown, n'accepter que les liens `http(s)`,
  et ne garder dans une synthèse que les liens présents dans les articles fournis. Les prompts placent
  les contenus d'articles entre balises de données, avec la consigne de les traiter comme des données.
- **Alternative écartée** : bibliothèque Markdown complète (nouvelle dépendance, plus de surface).

## R10. Flux RSS : dernier bulletin et alerte (FR-019, FR-021, FR-025, SC-010)

- **Constat** : le flux est réécrit à chaque run productif avec un seul élément.
- **Décision** : le flux est généré à partir de `state.json`, qui garde le dernier bulletin (titre,
  date, contenu) et la panne en cours. Une panne ouverte ajoute un élément d'alerte avec un
  identifiant fixe, dérivé de sa date de début : le lecteur RSS ne le présente qu'une fois. Au
  premier run qui n'est pas en échec, la panne est close, l'alerte retirée du flux et la reprise
  journalisée.

## R11. Journaux d'audit (FR-028 à FR-031, SC-009)

- **Constat** : la purge ne fonctionne pas, car le motif attend `| AAAA-MM-JJ HH:MM |` alors que les
  lignes portent `UTC`. Le résumé compte 476 runs depuis le 19 juin.
- **Décision** : corriger le motif et ajouter au résumé les colonnes Résultat, Reportés, Abandonnés,
  Échecs, Sources KO. Lors du premier passage, le fichier est réécrit avec le nouvel en-tête et les
  anciennes lignes sont complétées par `—`. Le détail par article reste un artefact Actions de
  30 jours.

## R12. Secrets (FR-032)

- **Décision** : les messages d'erreur passent par un masquage des motifs de clé (`sk-…`,
  `Bearer …`) avant d'être journalisés. Les clés restent dans les secrets GitHub.

## R13. Tests (constitution, FR-035)

- **Décision** : `unittest` de la bibliothèque standard, comme aujourd'hui. Les appels LLM et HTTP
  sont remplacés par des doublures, sans réseau. Un test de bout en bout du pipeline avec doublures
  couvre les résultats de run. Les tests continuent de s'exécuter avant le digest dans le workflow.

## R14. Écarts constatés hors spec

- `MEMORY.md` décrit encore Haiku et Sonnet alors que la production utilise DeepSeek via OpenRouter.
- La feuille de route du `README.md` liste comme « à faire » le multi-fournisseur, déjà en place.
- La documentation des journaux annonce une rétention de 30 jours que la purge n'assure pas.
