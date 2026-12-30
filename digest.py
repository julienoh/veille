"""Pipeline de curation RSS : OPML → fetch → filtrage (2 phases) → synthèse → RSS.

Vue d'ensemble du flux (un run = une exécution déclenchée par GitHub Actions) :

    1. load_sources()           Lit sources.opml et retourne la liste des feeds
    2. fetch_recent_articles()  Télécharge chaque flux avec un délai borné, depuis
                                le dernier run réussi, puis déduplication via seen.json
    3. limit_articles()         Priorise les plus récents et plafonne avant LLM
    4. score_article()          Phase 1 : un appel LLM de filtrage par article
    5. deduplicate_category()   Phase 2 : un appel LLM de filtrage par catégorie
    6. synthesize()             Phase 3 : un appel LLM de synthèse par catégorie
    7. compute_outcome()        Résultat du run : publie, rien_de_nouveau,
                                rien_de_pertinent, degrade ou echec
    8. finalisation             Flux RSS (bulletin + alerte éventuelle), état,
                                seen.json et last_success.json, journaux d'audit

Un run en échec (crédits épuisés, majorité d'évaluations en échec, toutes les
sources en erreur…) n'avance ni seen.json ni last_success.json : la période est
reprise au run suivant. Il ouvre (ou prolonge) une panne, publie une alerte
unique dans le flux et sort avec le code 1 pour que GitHub signale l'échec.

Effets de bord persistés (commités dans le repo par le workflow Actions) :
- output/digest.xml  : le flux servi par GitHub Pages
- seen.json          : dictionnaire {hash: date_iso} des articles déjà traités
- last_success.json  : début de la prochaine fenêtre de collecte
- state.json         : dernier bulletin, panne en cours, santé des sources

Tous les paramètres ajustables sont regroupés dans la section Configuration ci-dessous.
Les prompts LLM vivent dans prompt.py pour pouvoir itérer dessus indépendamment
du code (historique git séparé).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import traceback
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

import audit
import llm_client
import publish
import state as state_store
from collection import (
    compute_collection_cutoff,
    entry_datetime,
    fetch_feed,
    limit_articles,
    normalize_entry,
    sources_to_check,
    update_source_health,
)
from llm_client import LLMBudget, LLMBudgetExhausted, LLMError, LLMFatalError, LLMInvalidResponse
from outcome import ECHEC, Run, compute_outcome, evaluation_failure_ratio_exceeded, exit_code
from prompt import SCORING_PROMPT, DEDUP_PROMPT, SYNTHESIS_PROMPT
from score_details import render_score_details

# ---- Configuration -----------------------------------------------------------
# Tous les paramètres ajustables du pipeline sont regroupés ici.
# Voir README.md §5 "Paramètres de tuning" pour la sémantique de chacun.

# Chemins (relatifs au cwd, qui est la racine du repo en CI comme en local)
OPML_FILE = "sources.opml"           # Source de vérité des feeds
OUTPUT_FILE = publish.OUTPUT_FILE    # Flux RSS généré, servi par GitHub Pages

# Comportement du pipeline
INITIAL_LOOKBACK_HOURS = 14        # Fallback au premier run ou si l'état est invalide.
FETCH_OVERLAP_MINUTES = 60         # Chevauchement entre deux runs réussis ; seen.json
                                   # absorbe les doublons et évite les trous de collecte.
MAX_ARTICLES_PER_SOURCE = 50       # Plafond avant scoring pour une source très volumique.
MAX_ARTICLES_PER_RUN = 200         # Budget maximal d'appels LLM phase 1 par run.
ACCEPTED_DECISIONS = {"read_now", "read_later", "skim"}  # Décisions qui passent dans le digest.
                                                         # Seul "archive" est écarté.
                                                         # Avec le mapping du SCORING_PROMPT
                                                         # (5→read_now, 4→read_later, 3→skim),
                                                         # cela revient à retenir tout score >= 3.
MAX_ARTICLES_PER_CATEGORY = 20     # Garde-fou contre les pics de volume
                                   # qui exploseraient la facture du LLM de synthèse.
SEEN_RETENTION_DAYS = 14           # Fenêtre de déduplication. Au-delà, l'entrée
                                   # est purgée → un article peut réapparaître après.

# Délais, nouvelles tentatives et seuils (constitution III, IV et V)
FETCH_TIMEOUT_SECONDS = 15         # Attente maximale par flux RSS.
LLM_TIMEOUT_SECONDS = 60           # Attente maximale par appel LLM.
LLM_TRANSIENT_RETRIES = 2          # Nouvelles tentatives par appel sur erreur passagère
                                   # (429, 5xx, délai), avec attente de 2 puis 8 s.
MAX_LLM_RETRIES_PER_RUN = 20       # Plafond global des nouvelles tentatives d'un run.
PENDING_MAX_AGE_HOURS = 72         # Un article reporté faute de budget est abandonné
                                   # (et journalisé) au-delà de ce délai.
MAX_TECHNICAL_FAILURES = 3         # Échecs techniques tolérés pour un même article
                                   # avant abandon journalisé (FR-014a).
SOURCE_FAILURE_THRESHOLD = 5       # Runs consécutifs en erreur avant de signaler une
                                   # source comme durablement défaillante.
SOURCE_SILENT_DAYS = 30            # Jours sans nouvel article avant de signaler une
                                   # source comme muette.
EVALUATION_FAILURE_RATIO = 0.5     # Au-delà de cette part d'évaluations en échec,
                                   # le run est en échec.

# LLMs utilisés. Le nom porte le provider en préfixe (cf. llm_client.py).
# Provider "anthropic/" → SDK Anthropic direct (clé ANTHROPIC_API_KEY).
# Provider "openrouter/" → SDK OpenAI sur https://openrouter.ai/api/v1 (clé OPENROUTER_API_KEY).
# On peut mixer les deux providers entre phase de filtrage et phase de synthèse.
FILTERING_MODEL = "openrouter/deepseek/deepseek-v4-flash"  # Phases 1 et 2 (scoring + dédup)
SYNTHESIS_MODEL = "openrouter/deepseek/deepseek-v4-pro"    # Phase 3 (synthèse éditoriale)


# ---- Dépendances injectables (tests) -----------------------------------------

@dataclass
class Deps:
    """Accès au monde extérieur, remplaçables par des doublures dans les tests.

    http_get: fonction (url, timeout) → réponse HTTP ; None = urllib (stdlib).
    llm_call: fonction (model, prompt, max_tokens) → (texte, coût) ; None = fournisseur réel.
    """

    http_get: Callable | None = None
    llm_call: Callable | None = None


# ---- OPML parsing ------------------------------------------------------------

def load_sources(opml_path: str) -> list[dict]:
    """Parse l'OPML et retourne la liste à plat des feeds.

    Structure attendue : <body><outline text="Catégorie"><outline xmlUrl="..." text="..."/></outline></body>
    Les outlines sans xmlUrl (sources documentées sans RSS) sont ignorées
    silencieusement grâce au sélecteur XPath `[@xmlUrl]`.

    Returns:
        Liste de dicts {'title', 'xmlUrl', 'category'}, un par feed actif.
    """
    tree = ET.parse(opml_path)
    out = []
    # Premier niveau d'outline = catégories ; deuxième = feeds individuels.
    for category in tree.findall("./body/outline"):
        cat_name = category.get("text", "Autre")
        for feed in category.findall("./outline[@xmlUrl]"):
            out.append({
                # Selon les éditeurs OPML, le nom est dans @text ou @title.
                "title": feed.get("text") or feed.get("title") or "?",
                "xmlUrl": feed.get("xmlUrl"),
                "category": cat_name,
            })
    return out


def article_hash(entry) -> str:
    """Hash stable pour identifier un article de façon idempotente.

    On préfère l'URL (canonique chez la plupart des éditeurs). En fallback on
    prend le titre normalisé — moins fiable mais évite de dédupliquer à zéro
    quand un feed mal formé n'a pas de <link>.
    Tronqué à 12 caractères : 16^12 collisions ≈ négligeable sur ~50 articles/run.
    """
    key = entry.get("link") or entry.get("title", "").strip().lower()
    return hashlib.sha1(key.encode()).hexdigest()[:12]


# ---- Fetching ----------------------------------------------------------------

def fetch_recent_articles(
    sources: list[dict],
    seen: dict,
    cutoff: datetime,
    http_get: Callable | None = None,
    skip: set | None = None,
) -> tuple[list[dict], dict]:
    """Télécharge tous les feeds, filtre par date et déduplication.

    Une source en erreur (réseau, délai, HTTP ≥ 400, contenu illisible) est
    journalisée et n'arrête pas la collecte des autres sources.

    Args:
        sources: liste produite par load_sources()
        seen:    dict des hashes déjà traités (lecture seule ici)
        cutoff:  début inclusif de la fenêtre de collecte, calculé depuis le
            dernier run réussi.
        http_get: téléchargeur injecté (tests) ; None = bibliothèque standard.
        skip:    hashes à ignorer (articles déjà en attente dans pending.json).

    Returns:
        (articles frais à scorer, {xmlUrl: FetchResult}).
    """
    articles = []
    results = {}
    skip = skip or set()
    collected: set[str] = set()   # doublons d'adresse au sein du run (FR-005)

    for src in sources:
        result = fetch_feed(src["xmlUrl"], FETCH_TIMEOUT_SECONDS, http_get)
        results[src["xmlUrl"]] = result
        if result.error:
            audit.record_message("fetch", src["title"], result.error)
            continue
        if result.warning:
            print(f"  ~ [fetch] {src['title']}: {result.warning}", file=sys.stderr)

        for entry in result.entries:
            # Filtre temporel sur la date de publication (ou de mise à jour).
            published = entry_datetime(entry)
            if published is not None and published < cutoff:
                continue
            # Pas de date → on garde l'entrée par défaut. Le filtre `seen` évite
            # qu'un feed sans dates nous resserve son archive plus d'une fois.

            if not (entry.get("link") or entry.get("title", "").strip()):
                audit.record_message("fetch", src["title"], "article sans adresse ni titre écarté")
                continue
            h = article_hash(entry)
            if h in seen or h in skip or h in collected:
                continue
            collected.add(h)

            articles.append(normalize_entry(entry, src, h, published))

    return articles, results


# ---- Phase 1 : scoring article par article -----------------------------------

ALLOWED_TAGS = (
    "ia_recherche", "ia_produit", "ia_stratégie", "ia_management_equipe",
    "cyber_vuln", "cyber_strategie", "dev_tooling", "business", "autre",
)
DECISION_BY_SCORE = {5: "read_now", 4: "read_later", 3: "skim"}
RAISON_MAX_CHARS = 300


def as_prompt_data(text: str) -> str:
    """Neutralise les chevrons d'un contenu de flux avant insertion dans un prompt.

    Le contenu ne peut ainsi ni fermer la balise de données qui l'entoure, ni
    imiter une autre balise (research R9).
    """
    return str(text or "").replace("<", "‹").replace(">", "›")


def validate_scoring(data) -> dict:
    """Valide une réponse de scoring (data-model.md : Évaluation).

    Raises:
        LLMInvalidResponse: score absent, non entier ou hors de 1 à 5.
    """
    if not isinstance(data, dict):
        raise LLMInvalidResponse("réponse de scoring sans objet JSON")
    score = data.get("score")
    if isinstance(score, str) and score.strip().isdigit():
        score = int(score.strip())
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 5:
        raise LLMInvalidResponse(f"score invalide ({data.get('score')!r})")
    raw_tags = data.get("tags")
    tags = [t for t in raw_tags if isinstance(t, str) and t in ALLOWED_TAGS] if isinstance(raw_tags, list) else []
    tags = tags[:3]
    return {
        "score": score,
        # La décision du LLM est ignorée : elle est déduite du score.
        "decision": DECISION_BY_SCORE.get(score, "archive"),
        "tag": tags[0] if tags else "autre",
        "tags_secondaires": tags[1:3],
        "raison": str(data.get("raison") or "")[:RAISON_MAX_CHARS],
    }


def score_article(article: dict, budget: LLMBudget, deps: Deps) -> dict | None:
    """Phase 1 : note un article via le LLM de filtrage.

    Returns:
        Dict du scoring, ou None si l'appel ou l'analyse échoue (échec journalisé).

    Raises:
        LLMFatalError: erreur qui condamne tous les appels du run.
    """
    target = f"{article.get('title', '')[:60]} ({article.get('source', '')})"
    try:
        text = llm_client.complete(
            model=FILTERING_MODEL,
            max_tokens=400,  # JSON enrichi mais court → cap large mais raisonnable
            prompt=SCORING_PROMPT.format(
                title=as_prompt_data(article["title"]),
                source=as_prompt_data(article["source"]),
                # 400 chars suffisent pour décider de la pertinence.
                summary=as_prompt_data(article["summary"][:400]),
            ),
            budget=budget,
            call=deps.llm_call,
        )
        # Extraction du premier objet JSON présent dans la réponse.
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise llm_client.LLMInvalidResponse("aucun objet JSON dans la réponse")
        return validate_scoring(json.loads(m.group(0)))
    except (LLMFatalError, LLMBudgetExhausted):
        raise
    except LLMError as e:
        audit.record_message("scoring", target, e.cause)
        return None
    except Exception as e:
        # On loggue mais on n'échoue pas le run pour un seul article.
        audit.record_error("scoring", target, e)
        return None


# ---- Phase 2 : déduplication par catégorie OPML ------------------------------

def deduplicate_category(
    category: str,
    articles: list[dict],
    budget: LLMBudget,
    deps: Deps,
    failures: list | None = None,
) -> list[dict]:
    """Phase 2 : élimine les doublons sémantiques au sein d'une catégorie.

    Un seul appel LLM par catégorie : on lui envoie tous les articles 3-5
    de la catégorie, il retourne des clusters de doublons. Pour chaque cluster,
    les articles non-canoniques sont rétrogradés en decision=archive et score=2.
    En cas d'erreur non fatale (y compris une réponse sans JSON), tous les
    articles sont conservés, l'erreur est journalisée et la catégorie est
    ajoutée à ``failures`` : le run sera classé « dégradé ».

    Raises:
        LLMFatalError: erreur qui condamne tous les appels du run.
    """
    if len(articles) < 2:
        return articles

    # Format compact indexé pour le LLM. 200 chars de résumé suffisent
    # pour décider si deux articles parlent du même sujet.
    articles_txt = "\n".join(
        f"[{i}] {as_prompt_data(a['title'])} | {as_prompt_data(a['source'])} | "
        f"{as_prompt_data(a['summary'][:200])}"
        for i, a in enumerate(articles)
    )

    try:
        text = llm_client.complete(
            model=FILTERING_MODEL,
            max_tokens=800,  # Liste de clusters, format compact
            prompt=DEDUP_PROMPT.format(category=category, articles=articles_txt),
            budget=budget,
            call=deps.llm_call,
        )
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise LLMInvalidResponse("réponse de déduplication sans objet JSON")
        data = json.loads(m.group(0))
    except (LLMFatalError, LLMBudgetExhausted):
        raise
    except LLMError as e:
        audit.record_message("dedup", category, e.cause)
        if failures is not None:
            failures.append(category)
        return articles
    except Exception as e:
        audit.record_error("dedup", category, e)
        if failures is not None:
            failures.append(category)
        return articles

    groupes = data.get("groupes", []) if isinstance(data, dict) else []
    if not isinstance(groupes, list):
        groupes = []
    n_demoted = 0
    for g in groupes:
        if not _valid_group(g, len(articles)):
            audit.record_message("dedup", category, f"groupe de doublons incohérent ignoré ({str(g)[:80]})")
            continue
        canonical = g["canonical_id"]
        sujet = str(g.get("sujet", ""))
        for idx in g["ids"]:
            if idx == canonical:
                continue
            articles[idx]["decision"] = "archive"
            articles[idx]["score"] = 2
            articles[idx]["raison"] = f"doublon de [{canonical}] {sujet}"[:120]
            n_demoted += 1

    if n_demoted:
        print(f"    dédup {category} : {n_demoted} doublon(s) rétrogradé(s)")

    return [a for a in articles if a.get("decision") in ACCEPTED_DECISIONS]


def _valid_group(group, n: int) -> bool:
    """Un groupe est valide s'il a au moins 2 indices valides dont la référence."""
    if not isinstance(group, dict):
        return False
    ids = group.get("ids")
    canonical = group.get("canonical_id")
    if not isinstance(ids, list) or len(set(ids)) < 2:
        return False
    if not all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n for i in ids):
        return False
    return isinstance(canonical, int) and not isinstance(canonical, bool) and canonical in ids


# ---- Phase 3 : synthèse éditoriale --------------------------------------------

def synthesize(category: str, articles: list[dict], budget: LLMBudget, deps: Deps) -> str:
    """Demande au LLM de synthèse un Markdown éditorial pour une catégorie.

    Returns:
        Markdown brut, ou "" en cas d'erreur non fatale (journalisée).

    Raises:
        LLMFatalError: erreur qui condamne tous les appels du run.
    """
    articles_txt = "\n\n".join(
        f"- Titre : {as_prompt_data(a['title'])}\n  Source : {as_prompt_data(a['source'])} "
        f"({a['link'] or 'sans lien'})\n  Résumé : {as_prompt_data(a['summary'][:300])}"
        for a in articles
    )
    try:
        return llm_client.complete(
            model=SYNTHESIS_MODEL,
            max_tokens=2000,  # ~3-4 paragraphes Markdown, large marge
            prompt=SYNTHESIS_PROMPT.format(
                category=category,
                period="depuis le dernier run réussi",
                articles=articles_txt,
            ),
            budget=budget,
            call=deps.llm_call,
        )
    except (LLMFatalError, LLMBudgetExhausted):
        raise
    except LLMError as e:
        audit.record_message("synthese", category, e.cause)
        return ""
    except Exception as e:
        audit.record_error("synthese", category, e)
        return ""


# ---- Orchestration -----------------------------------------------------------

def _decision_counts(all_scored: list[dict]) -> dict:
    n_rn = sum(1 for a in all_scored if a.get("decision") == "read_now")
    n_rl = sum(1 for a in all_scored if a.get("decision") == "read_later")
    n_skim = sum(1 for a in all_scored if a.get("decision") == "skim")
    return {"read_now": n_rn, "read_later": n_rl, "skim": n_skim}


def llm_call_budget(n_categories: int) -> int:
    """Premières tentatives autorisées par run : évaluations + dédup et synthèse par catégorie."""
    return MAX_ARTICLES_PER_RUN + 2 * n_categories


def run_pipeline(now: datetime | None = None, deps: Deps | None = None) -> Run:
    """Exécute un run complet et renvoie son bilan (data-model.md : Run).

    Ne lève jamais d'exception : une erreur imprévue devient un run en échec
    de cause « erreur interne ».
    """
    now = now or datetime.now(timezone.utc)
    deps = deps or Deps()
    print(f"=== Digest run {now.isoformat()} ===")

    run = Run(started_at=now, models={"filtering": FILTERING_MODEL, "synthesis": SYNTHESIS_MODEL})
    llm_client.configure(timeout_seconds=LLM_TIMEOUT_SECONDS, transient_retries=LLM_TRANSIENT_RETRIES)
    budget = LLMBudget(max_calls=MAX_ARTICLES_PER_RUN, max_retries=MAX_LLM_RETRIES_PER_RUN)

    state = state_store.load_state()
    if state["last_bulletin"] is None:
        # Migration : reprend le bulletin d'un flux publié avant state.json.
        state["last_bulletin"] = publish.load_existing_bulletin(OUTPUT_FILE)
    seen = state_store.load_seen()
    pending = state_store.load_pending()
    now_iso = now.isoformat()
    sources: list[dict] = []
    all_scored: list[dict] = []
    n_trouves = 0
    bulletin = None
    check_rows: list[dict] = []
    transition_messages: list[tuple[str, str, str]] = []
    other_articles: list[dict] = []   # reportés / abandonnés, pour le détail d'audit

    def track(a: dict, status: str, motif: str) -> None:
        other_articles.append({"status": status, "title": a.get("title", ""), "link": a.get("link", ""),
                               "source": a.get("source", ""), "motif": motif})

    try:
        sources = load_sources(OPML_FILE)
        run.sources_total = len(sources)
        budget.max_calls = llm_call_budget(len({s["category"] for s in sources}))
        print(f"Sources chargées : {len(sources)}")

        last_success = state_store.load_last_success()
        cutoff = compute_collection_cutoff(
            now,
            last_success,
            initial_lookback_hours=INITIAL_LOOKBACK_HOURS,
            overlap_minutes=FETCH_OVERLAP_MINUTES,
        )
        print(f"Fenêtre de collecte : depuis {cutoff.isoformat()}")

        candidates, fetch_results = fetch_recent_articles(
            sources, seen, cutoff, deps.http_get, skip=set(pending)
        )
        update_source_health(state["sources"], sources, fetch_results, now)
        run.sources_failed = sum(1 for r in fetch_results.values() if r.error)
        check_rows = sources_to_check(
            state["sources"], sources, now,
            failure_threshold=SOURCE_FAILURE_THRESHOLD,
            silent_days=SOURCE_SILENT_DAYS,
        )
        run.detected = len(candidates)

        # Reports faute de budget trop anciens : abandon journalisé (FR-007).
        for a in state_store.expire_budget_deferrals(pending, now, PENDING_MAX_AGE_HOURS):
            run.abandoned += 1
            seen[a["hash"]] = now_iso
            track(a, "abandonné", f"reporté faute de budget depuis plus de {PENDING_MAX_AGE_HOURS} h")
            transition_messages.append((
                "abandon",
                f"{a.get('title', '')[:60]} ({a.get('source', '')})",
                f"reporté faute de budget depuis plus de {PENDING_MAX_AGE_HOURS} h",
            ))

        pending_to_score, pending_to_synthesize = state_store.pending_articles(pending)
        if pending:
            print(f"Articles en attente repris : {len(pending_to_score)} à évaluer, "
                  f"{len(pending_to_synthesize)} à synthétiser")

        articles, dropped = limit_articles(
            pending_to_score + candidates,
            max_per_source=MAX_ARTICLES_PER_SOURCE,
            max_total=MAX_ARTICLES_PER_RUN,
        )
        n_trouves = len(articles)
        # Articles écartés par les plafonds : reportés (FR-007). Ceux qui étaient
        # déjà en attente y restent avec leur motif et leur date d'origine.
        selected_hashes = {a["hash"] for a in articles}
        for a in pending_to_score + candidates:
            if a["hash"] not in selected_hashes and state_store.defer_for_budget(pending, a, now):
                run.deferred += 1
                track(a, "reporté", "plafond d'articles du run")
        print(f"Articles frais détectés : {run.detected} ({run.sources_failed} source(s) en erreur)")
        print(
            f"Articles admis au scoring : {n_trouves}/{MAX_ARTICLES_PER_RUN} "
            f"({dropped['per_source']} écartés par plafond source, "
            f"{dropped['global']} par plafond global)"
        )

        # Transitions d'état (data-model.md : Article). Elles ne modifient que
        # les copies en mémoire de seen/pending ; _finalize() ne les écrit que si
        # le run n'est pas en échec (FR-013, FR-014, FR-027).
        def mark_final(a: dict) -> None:
            seen[a["hash"]] = now_iso
            pending.pop(a["hash"], None)

        def defer(a: dict, reason: str) -> None:
            status = state_store.record_failure(
                pending, a, reason, now, MAX_TECHNICAL_FAILURES,
                with_evaluation=(reason == "synthese_en_echec"),
            )
            if status == "abandoned":
                run.abandoned += 1
                seen[a["hash"]] = now_iso
                track(a, "abandonné", f"échec technique répété ({reason})")
                # Journalisé en fin de run seulement si le run n'est pas en échec
                # (sinon la transition n'est pas persistée).
                transition_messages.append((
                    "abandon",
                    f"{a.get('title', '')[:60]} ({a.get('source', '')})",
                    f"échec technique répété ({reason}, {MAX_TECHNICAL_FAILURES} tentatives)",
                ))
            else:
                run.deferred += 1
                track(a, "reporté", reason)

        # --- Phase 1 : scoring ------------------------------------------------
        pipeline: list[dict] = []
        failed: list[dict] = []
        if articles:
            print(f"Phase 1 : scoring ({n_trouves} articles)")
        for i, a in enumerate(articles):
            if i % 20 == 0 and i > 0:
                print(f"  scoring {i}/{n_trouves}")
            run.evaluations_attempted += 1
            try:
                result = score_article(a, budget, deps)
            except LLMFatalError as e:
                run.evaluations_attempted -= 1
                run.fatal_cause = e.cause
                audit.record_message("scoring", "arrêt des appels LLM", e.cause)
                break
            except LLMBudgetExhausted:
                run.evaluations_attempted -= 1
                for rest in articles[i:]:
                    if state_store.defer_for_budget(pending, rest, now):
                        run.deferred += 1
                        track(rest, "reporté", "budget LLM épuisé en phase 1")
                audit.record_message("budget", "phase 1", f"budget LLM épuisé, {n_trouves - i} article(s) reporté(s)")
                break
            if not result:
                run.evaluation_failures += 1
                failed.append(a)
                continue
            a.update(result)
            # Snapshot du score avant que la phase 2 puisse le rétrograder à 2.
            a["score_phase1"] = a["score"]
            all_scored.append(a)
            if a["decision"] in ACCEPTED_DECISIONS:
                pipeline.append(a)
            else:
                mark_final(a)  # archivé
        run.evaluated = len(all_scored)
        for a in failed:
            defer(a, "evaluation_en_echec")
        # Articles déjà évalués dont la synthèse avait échoué : ils rejoignent
        # directement la phase 2 avec leur évaluation d'origine.
        pipeline.extend(pending_to_synthesize)

        stop = run.fatal_cause or evaluation_failure_ratio_exceeded(run, EVALUATION_FAILURE_RATIO)
        if articles and not stop:
            print(f"Phase 1 terminée : {len(pipeline)} articles retenus")

        # --- Phase 2 : déduplication -----------------------------------------
        by_cat: dict[str, list[dict]] = defaultdict(list)
        for a in pipeline:
            by_cat[a["category"]].append(a)
        n_before_dedup = len(pipeline)
        dedup_failed: list[str] = []
        if by_cat and not stop:
            print(f"Phase 2 : déduplication ({len(by_cat)} catégories)")
            try:
                for cat in list(by_cat.keys()):
                    before = by_cat[cat]
                    try:
                        kept = deduplicate_category(cat, list(before), budget, deps, dedup_failed)
                    except LLMBudgetExhausted:
                        # Budget épuisé : pas une panne. Les articles restent sans
                        # dédoublonnage ; la phase 3 les reportera si le budget manque encore.
                        audit.record_message(
                            "budget", cat,
                            f"budget LLM épuisé, déduplication sautée pour {len(before)} article(s)",
                        )
                        kept = list(before)
                    kept_hashes = {a["hash"] for a in kept}
                    for a in before:
                        if a["hash"] not in kept_hashes:
                            mark_final(a)  # doublon rétrogradé en archive
                    kept = sorted(kept, key=lambda x: -x["score"])
                    # FR-017 : au-delà du plafond de synthèse, l'article est
                    # retiré, journalisé et considéré comme traité.
                    for a in kept[MAX_ARTICLES_PER_CATEGORY:]:
                        run.over_limit += 1
                        mark_final(a)
                        transition_messages.append((
                            "synthese",
                            f"{a.get('title', '')[:60]} ({a.get('source', '')})",
                            f"retenu (score {a.get('score')}) mais hors limite de "
                            f"{MAX_ARTICLES_PER_CATEGORY} articles pour « {cat} »",
                        ))
                    by_cat[cat] = kept[:MAX_ARTICLES_PER_CATEGORY]
            except LLMFatalError as e:
                run.fatal_cause = e.cause
                stop = True
        run.dedup_failures = len(dedup_failed)
        by_cat = {k: v for k, v in by_cat.items() if v}
        run.retained = sum(len(v) for v in by_cat.values())
        run.duplicates = n_before_dedup - run.retained - run.over_limit if not stop else 0

        # --- Phase 3 : synthèse ------------------------------------------------
        sections = {}
        if by_cat and not stop:
            print(f"Phase 3 : synthèse ({len(by_cat)} catégories)")
            for cat, items in by_cat.items():
                print(f"  synthèse {cat} ({len(items)} articles)")
                run.synth_attempted += 1
                try:
                    result = synthesize(cat, items, budget, deps)
                except LLMFatalError as e:
                    run.fatal_cause = e.cause
                    break
                except LLMBudgetExhausted:
                    run.synth_attempted -= 1
                    for a in items:
                        if state_store.defer_for_budget(pending, a, now, with_evaluation=True):
                            run.deferred += 1
                            track(a, "reporté", "budget LLM épuisé en phase 3")
                    audit.record_message("budget", cat, f"budget LLM épuisé, {len(items)} article(s) reporté(s)")
                    continue
                if not result:
                    run.synth_failures += 1
                    for a in items:
                        defer(a, "synthese_en_echec")
                    continue
                # Seuls les liens des articles fournis survivent (FR-016, FR-020).
                result = publish.restrict_links(result, {a["link"] for a in items if a.get("link")})
                for a in items:
                    mark_final(a)  # publié (écrit seulement si le flux l'est)
                details = render_score_details(items)
                sections[cat] = f"{result.rstrip()}\n\n{details}" if details else result

        if sections and not run.fatal_cause:
            degraded_note = None
            info_note = None
            any_failure = run.evaluation_failures or run.synth_failures or run.dedup_failures
            if run.deferred and not any_failure:
                info_note = f"{run.deferred} article(s) reporté(s) au run suivant faute de budget."
            if any_failure:
                degraded_note = (
                    f"{run.evaluation_failures} évaluation(s), {run.dedup_failures} "
                    f"déduplication(s) et {run.synth_failures} synthèse(s) en échec "
                    f"sur ce run ; {run.deferred} article(s) "
                    f"reporté(s) au run suivant, {run.abandoned} abandonné(s) après "
                    f"{MAX_TECHNICAL_FAILURES} échecs."
                )
            cost_note = publish.format_cost(budget.cost, budget.unpriced)
            footer = publish.render_footer(check_rows, degraded_note, info_note, cost_note)
            bulletin = publish.build_bulletin(sections, now, footer)
            run.published = True

    except Exception as e:
        traceback.print_exc()
        run.internal_cause = f"erreur interne ({type(e).__name__})"
        audit.record_error("interne", "pipeline", e)

    run.llm_calls = budget.attempts
    run.outcome, run.cause = compute_outcome(run, EVALUATION_FAILURE_RATIO)
    if run.outcome != ECHEC:
        # Transitions journalisées seulement si elles sont persistées.
        for phase, target, message in transition_messages:
            audit.record_message(phase, target, message)
    _finalize(run, state, seen, pending, bulletin, now)

    counts = _decision_counts(all_scored)
    # Reports et abandons ne sont réels que si le run les a enregistrés.
    persisted = run.outcome != ECHEC
    audit.log_run(now, all_scored, {
        "filtering_model": FILTERING_MODEL,
        "synthesis_model": SYNTHESIS_MODEL,
        "outcome": run.outcome,
        "sources_ko": run.sources_failed,
        "detectes": run.detected,
        "trouves": n_trouves,
        **counts,
        # Archivés = évalués avec succès mais non retenus (hors échecs d'évaluation).
        "archive": len(all_scored) - sum(counts.values()),
        "doublons": run.duplicates,
        "reportes": run.deferred if persisted else 0,
        "abandonnes": run.abandoned if persisted else 0,
        "echecs": run.evaluation_failures + run.synth_failures + run.dedup_failures,
        "cout": publish.format_cost(budget.cost, budget.unpriced),
    }, other_articles if persisted else [])
    audit.write_sources_health(check_rows, now)
    return run


def _finalize(
    run: Run, state: dict, seen: dict, pending: dict, bulletin: dict | None, now: datetime
) -> None:
    """Écrit flux, état, pending.json, seen.json et last_success.json selon le résultat.

    Ordre : flux et état d'abord, puis pending.json, seen.json et enfin
    last_success.json, pour qu'une écriture ratée ne fasse jamais avancer la
    fenêtre de collecte ni marquer un article non publié. Un run en échec
    n'écrit ni pending.json, ni seen.json, ni last_success.json.
    """
    try:
        if run.outcome == ECHEC:
            if state_store.open_or_extend_outage(state, now, run.cause or "cause inconnue"):
                print(f"! Panne ouverte : {run.cause}")
            audit.record_message("run", "échec", run.cause or "cause inconnue")
            publish.write_feed(state, OUTPUT_FILE)
            state_store.save_state(state)
            return

        closed = state_store.close_outage(state)
        if closed:
            audit.record_info(
                "reprise",
                "fin de panne",
                f"panne commencée le {closed.get('started_at')} close après "
                f"{closed.get('runs_failed', 0)} run(s) en échec",
            )
        if bulletin is not None:
            state["last_bulletin"] = bulletin
        if closed or bulletin is not None:
            publish.write_feed(state, OUTPUT_FILE)
            print(f"✓ Flux écrit dans {OUTPUT_FILE}")
        state_store.save_state(state)
        state_store.save_pending(pending)
        state_store.save_seen(seen, now, SEEN_RETENTION_DAYS)
        state_store.save_last_success(now)
    except Exception as e:
        traceback.print_exc()
        audit.record_error("publication", "écriture du flux ou de l'état", e)
        run.outcome, run.cause = ECHEC, "écriture du flux ou de l'état impossible"
        try:
            state_store.open_or_extend_outage(state, now, run.cause)
            state_store.save_state(state)
        except Exception as e2:  # dernier recours : le code de sortie signale l'échec
            audit.record_error("publication", "état", e2)


def main() -> int:
    """Point d'entrée : exécute un run et renvoie le code de sortie.

    Un créneau planifié s'arrête si la journée a déjà son digest ; un run à la
    demande s'exécute toujours (FR-034).
    """
    now = datetime.now(timezone.utc)
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and state_store.already_ran_today(
        now, state_store.load_last_success()
    ):
        print("Créneau ignoré : un run a déjà abouti aujourd'hui.")
        return 0
    run = run_pipeline(now)
    print(f"RESULTAT={run.outcome} CAUSE={run.cause or '-'}")
    return exit_code(run.outcome)


if __name__ == "__main__":
    sys.exit(main())
