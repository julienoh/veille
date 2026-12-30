# Memory — projet veille

> Fichier de mémoire de travail partagé entre jul_oh et Claude.
> Se lit au début de chaque nouvelle conversation pour reprendre le contexte.
> Se met à jour à la fin de chaque session productive.

**Dernière mise à jour** : 2026-12-30

---

## État actuel

Pipeline de curation RSS → digest IA **opérationnel en production** depuis
le 2026-04-19. Tourne une fois par jour via GitHub Actions, synthétise avec DeepSeek
via OpenRouter (`deepseek-v4-flash` pour le filtrage, `deepseek-v4-pro` pour
la synthèse), servi par GitHub Pages, consommé dans Reeder iOS.

**2026-12-30** — Le coût facturé du run s'affiche en dernière ligne du bulletin
(FR-036, règle reprise de `super_rss`) et dans la colonne `Coût` de
`logs/audit-summary.md`, même sans bulletin. Non repris de `super_rss` : plafond de
1 $ par run et journal détaillé des appels.

**2026-12-20** — Panne silencieuse du 7 novembre au 20 décembre : crédits
OpenRouter épuisés (402), chaque appel LLM échouait mais les runs restaient
verts avec « 0 article retenu ». Les articles étaient marqués comme vus et ont
été perdus. Reprise avec Spec Kit : constitution (5 principes non négociables),
spec de référence `specs/001-pipeline-veille/`, plan et tâches, trois passes
de `/speckit-converge`. Poussé sur `main` (commits `7108bd7` et `6685d4f`) :
erreurs LLM classées et budget d'appels,
résultat de run (`publie`, `degrade`, `echec`…), alerte de panne dans le flux,
articles en attente (`pending.json`), santé des sources, sécurité du contenu
publié, journaux complétés. Crédits OpenRouter rechargés ; remis en
production le 2026-12-20 à 22:55 UTC (run vert).

**2026-08-08** — Les articles retenus affichent désormais dans le digest leur
score initial (3 à 5) et la raison du filtrage. L'annexe est rendue par Python
après la synthèse afin de garantir l'association score/article sans appel LLM.

**2026-08-07** — Garde-fous critiques de collecte et de coût : la fenêtre
repart du dernier run réussi au lieu d'un lookback fixe, avec 60 min de
chevauchement. Les candidats sont triés par fraîcheur puis plafonnés à
50/source et 200/run avant tout appel LLM. Le détail d'audit passe dans les
artefacts Actions (30 jours) au lieu d'être versionné.

- Repo : https://github.com/julienoh/veille (public, MIT)
- URL digest : https://julienoh.github.io/veille/digest.xml
- Coût réel constaté : ~0.05$ par run

**2026-04-25** — Documentation inline de `digest.py` étoffée
(docstring module, sémantique des paramètres, docstrings fonctions,
commentaires aux points subtils). Code inchangé. Le fichier est
maintenant lisible "à froid" par un dev tiers.

**2026-04-25** — Ajout du déclencheur `push: branches: [main]` dans
`digest.yml` (avec `paths-ignore: ['**.md', 'LICENSE']`). Le README §3
documentait 3 déclencheurs mais le workflow n'en avait que 2.

---

## Décisions prises

### Architecture

- **2026-04-19** — GitHub Actions comme cron (vs VPS, Raspberry Pi, n8n)
  → zéro infra à maintenir, gratuit, versionné, logs intégrés
- **2026-04-19** — GitHub Pages comme serveur RSS (vs Cloudflare R2, Netlify)
  → même repo, zéro config supplémentaire
- **2026-04-20** — Repo public (vs privé)
  → GitHub Pages gratuit sur repo public uniquement, rien de sensible dans le code
  (la clé API est dans GitHub Secrets, jamais dans le repo)
- **2026-04-19** — OPML comme source de vérité des sources (vs URLs hardcodées)
  → double usage : lisible par le pipeline ET importable dans Reeder
- **2026-12-20** — `actions/upload-artifact` passée de v4 à v7 (Node.js 24)
  → supprime le dernier avertissement de dépréciation Node.js 20 du workflow
- **2026-04-25** — Déclencheur `push` ajouté à `digest.yml` avec `paths-ignore`
  sur `**.md` et `LICENSE`
  → permet de tester un changement de code immédiatement sans attendre
  le cron, sans re-générer un digest pour les modifs de doc seules
  (remplacé le 2026-12-30 : un push ne lance plus que les tests)
- **2026-12-30** — Un digest par jour, le matin, au lieu de trois : quatre
  créneaux entre 6h et 12h, le premier qui aboutit produit le digest
  → même règle que `super_rss` (spec 004, FR-001 et FR-016)

### Modèles LLM

- **2026-04-19** — Split modèle léger (scoring) + modèle capable (synthèse)
  → le filtrage est une classification simple, ~10x moins chère sur un petit modèle
- **2026-04-19** — Modèles initiaux : `claude-haiku-4-5-20251001` et `claude-sonnet-4-6`
- **Avant 2026-11** — Passage à DeepSeek via OpenRouter :
  `openrouter/deepseek/deepseek-v4-flash` et `openrouter/deepseek/deepseek-v4-pro`.
  Le changement de modèle ne demande que la configuration (testé).

### Fiabilité (spec 001, décisions du 2026-12-20)

- Constitution : zéro infrastructure, indépendance du LLM, coût plafonné,
  aucune panne silencieuse, aucun article perdu
- Article au-delà des plafonds : reporté 72 h au plus, puis abandonné avec trace
- Article en échec technique : abandonné après 3 échecs (FR-014a)
- Alerte de panne : run GitHub en échec **et** item d'alerte dans le flux
- Seuils : run en échec au-delà de 50 % d'évaluations en échec ; source
  signalée après 5 échecs consécutifs ou 30 jours sans article (FR-026a) ;
  appels LLM arrêtés au premier refus fatal
- Flux téléchargés par `urllib` : `httpx` recevait un 403 de schneier.com
- **2026-12-20** — `.specify/`, `specs/` et `.claude/skills/` publiés dans le
  repo public → sauvegarde de la spec, liens du README valides, audit
  `/speckit-converge` possible depuis n'importe quelle machine ;
  `.claude/settings.local.json` (autorisations locales) exclu par `.gitignore`

### Stockage et état

- **2026-04-19** — `seen.json` commité dans git (vs SQLite, Redis, DynamoDB)
  → zéro infra, versionné gratuitement, fenêtre 14 jours ~50KB max
- **2026-04-19** — Un seul item RSS par run (vs un par article)
  → format "bulletin" plus lisible dans Reeder, moins d'items à marquer lus
- **2026-08-07** — `last_success.json` commité dans git
  → la collecte repart du dernier run terminé avec succès et couvre les écarts
  irréguliers du cron, les retards et les runs manqués
- **2026-08-07** — `audit-details.md` déplacé vers les artefacts Actions
  → détail disponible 30 jours sans croissance continue de l'historique Git

### Maîtrise des coûts

- **2026-08-07** — Plafonds appliqués avant le scoring LLM : 50 articles par
  source et 200 par run, avec priorité aux articles datés les plus récents
- **2026-12-30** — Flux arXiv cs.AI et cs.LG retirés
  → environ 100 évaluations par run, soit près des deux tiers de la dépense
  estimée, pour une rubrique « IA — Recherche » surtout remplie de scores 3

### Observabilité du scoring

- **2026-08-08** — Score + raison visibles pour chaque article retenu dans le RSS
  → rendu déterministe depuis `score_phase1`, sans confier l'association au LLM

### Licence et ouverture

- **2026-04-21** — Licence MIT (vs Apache, AGPL, pas de licence)
  → code générique sans enjeu de brevet ni logique métier originale,
  friction minimale pour un éventuel fork

---

## En cours

**Enrichissement du contenu des articles** : les feeds RSS sont souvent
tronqués par les éditeurs. La synthèse est donc basée sur des
résumés courts, ce qui limite la qualité.

Trois solutions envisagées, aucune encore implémentée :

1. **Jina Reader** (`r.jina.ai`) — le plus simple, zéro infra, appel HTTP
2. **Wallabag self-hosted** — meilleure qualité d'extraction, nécessite un serveur
3. **wallabag.it** — service gratuit hébergé, quota limité

Sous-question ouverte : l'hébergement Hostinger de jul_oh est-il un
shared hosting (incompatible Wallabag) ou un VPS (compatible) ?
À clarifier avant de trancher.

---

## Questions ouvertes

- **Validation de la mise en production (T056)** : confirmer un `Retenue%`
  non nul sur une journée complète de runs ; tester une fois la notification
  GitHub d'un run en échec (scénario 6 du guide de validation : clé
  volontairement invalide), ou au moins vérifier
  Settings → Notifications → Actions
- **Hostinger** : type exact du plan (shared vs VPS) ?
  Conditionne le choix entre wallabag.it et self-hosted
- **Stratégie de fallback** : Wallabag → Jina → résumé feed, ou
  directement Jina partout ? À décider une fois le test effectué
- **Paywalls** (FT, Bloomberg, The Information) : laisser tels quels
  ou chercher une solution ? Pour l'instant laissés tels quels, décision
  à réévaluer si des articles importants passent à côté du radar

---

## Idées en réserve

### Court terme

- Batch scoring (API Batch du fournisseur : réduction de coût + parallélisme)

### Moyen terme

- Catégorie "Cyber FR" dédiée avec CERT-FR, ANSSI, CISA KEV +
  prompt de scoring spécialisé (criticité CVE, DICP)
- Déduplication cross-sources via clustering de titres
  (embeddings ou Jaccard sur tokens)

### Long terme

- Mémoire des sujets via PGVector + embeddings
  (adapter le scoring si un sujet a déjà été couvert N fois ce mois)
- Feedback loop pour signaler les articles mal scorés
  (et affiner le prompt automatiquement)
- Migration vers actions Pages natives
  (`actions/upload-pages-artifact` + `actions/deploy-pages`)

---

## Problèmes connus

- **Sources en erreur identifiées le 2026-12-20** (en erreur avant la
  correction, mais invisibles) : Microsoft AI (boucle de redirection),
  VentureBeat (429), AI News (403 puis flux illisible). Google DeepMind a
  renvoyé une fois un flux illisible. The DFIR Report est muet depuis le
  24 août 2026. Désormais signalées dans `logs/sources-health.md`.
- **Jeton du GitHub CLI** : fine-grained, expire le 2027-06-29 ; permission
  Workflows (Read and write) ajoutée le 2026-12-20, nécessaire pour pousser
  une modification de `digest.yml`
- **Message trompeur "To get started, purchase credits"** sur platform.claude.com
  peut s'afficher même avec un solde positif (UI incohérente côté Anthropic)

---

## Historique des runs notables

- **2026-04-19 20:11 UTC** — Premier run réussi en production
  44 sources chargées, 20 articles frais, 3 retenus, digest.xml écrit,
  branche gh-pages créée
- **2026-11-06** — Dernier digest publié avant la panne de crédits OpenRouter
- **2026-11-07 → 2026-12-20** — Runs verts sans aucun article retenu (402
  sur chaque appel) ; articles de la période perdus
- **2026-12-20 22:55 UTC** — Premier run après la correction : vert,
  `rien_de_pertinent`, 3 articles évalués sans erreur LLM, 3 sources en
  erreur ; résumé d'audit purgé à 30 jours

---

## Pattern de travail avec Claude

**À la fin d'une conversation productive** :
> "Résume ce qu'on a fait dans cette conversation et propose les mises
> à jour de MEMORY.md, CHANGELOG.md et README.md si nécessaire."

**Faire évoluer le projet** : passer par Spec Kit (`/speckit-specify` →
`plan` → `tasks` → `implement` → `converge`). `/speckit-converge` sert aussi
d'audit périodique. Jamais de commit ni de push sans accord explicite : le
digest de production s'exécute depuis `main`.

**Au début d'une nouvelle conversation** (si MCP GitHub activé) :
Claude lit ce fichier en premier pour reprendre le contexte sans avoir
à tout recoller manuellement.

**Activation MCP GitHub** : app Claude → Settings → Connectors → GitHub →
connecter compte. À faire une fois pour toutes.
