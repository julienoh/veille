"""État persistant du pipeline : fichiers JSON versionnés, écritures atomiques.

Fichiers (contracts/state-and-logs.md) :
- seen.json         : {hash: date ISO} des articles arrivés à un état final
- pending.json      : articles en attente (report, échec technique)
- last_success.json : repère de début de la prochaine fenêtre de collecte
- state.json        : dernier bulletin, panne ouverte, santé des sources

Un fichier absent donne la valeur par défaut. Un fichier illisible aussi, mais
l'erreur est journalisée (étape `state`) : elle n'est jamais silencieuse.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import audit

SEEN_FILE = "seen.json"
PENDING_FILE = "pending.json"
LAST_SUCCESS_FILE = "last_success.json"
STATE_FILE = "state.json"


# ---- Primitives --------------------------------------------------------------

def write_json_atomic(path: str | Path, data) -> None:
    """Écrit `data` en JSON via un fichier temporaire puis un renommage."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _read_json(path: str | Path, expected_type: type):
    """Lit un JSON. Renvoie None si absent ; journalise et renvoie None si illisible."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, expected_type):
            raise ValueError(f"contenu inattendu ({type(data).__name__})")
        return data
    except (OSError, ValueError) as e:  # JSONDecodeError hérite de ValueError
        audit.record_message("state", str(path), f"fichier illisible ({type(e).__name__}: {str(e)[:100]})")
        return None


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


# ---- seen.json ---------------------------------------------------------------

def load_seen(path: str | Path = SEEN_FILE) -> dict:
    return _read_json(path, dict) or {}


def save_seen(seen: dict, now: datetime, retention_days: int, path: str | Path = SEEN_FILE) -> None:
    """Purge les entrées plus vieilles que la rétention puis écrit le fichier."""
    cutoff = now - timedelta(days=retention_days)
    kept = {}
    for h, d in seen.items():
        ts = _parse_dt(d)
        if ts is not None and ts > cutoff:
            kept[h] = d
    write_json_atomic(path, kept)


# ---- pending.json ------------------------------------------------------------

def load_pending(path: str | Path = PENDING_FILE) -> dict:
    return _read_json(path, dict) or {}


def save_pending(pending: dict, path: str | Path = PENDING_FILE) -> None:
    write_json_atomic(path, pending)


# ---- last_success.json -------------------------------------------------------

def load_last_success(path: str | Path = LAST_SUCCESS_FILE) -> datetime | None:
    """Repère du dernier run réussi ; son absence déclenche la fenêtre initiale (journalisée)."""
    if not Path(path).exists():
        audit.record_message("state", str(path), "fichier absent : collecte sur la fenêtre initiale")
        return None
    data = _read_json(path, dict)
    if data is None:
        return None
    value = _parse_dt(data.get("last_success_at"))
    if value is None and data.get("last_success_at"):
        audit.record_message("state", str(path), "date last_success_at invalide")
    return value


def already_ran_today(now: datetime, last_success: datetime | None) -> bool:
    """Vrai si un run non en échec a eu lieu dans la journée, comptée de 6 h à 6 h à Paris (FR-034)."""
    def day(t: datetime):
        return (t.astimezone(ZoneInfo("Europe/Paris")) - timedelta(hours=6)).date()

    return last_success is not None and day(last_success) == day(now)


def save_last_success(run_ts: datetime, path: str | Path = LAST_SUCCESS_FILE) -> None:
    write_json_atomic(path, {"last_success_at": run_ts.astimezone(timezone.utc).isoformat()})


# ---- state.json --------------------------------------------------------------

def default_state() -> dict:
    return {"last_bulletin": None, "outage": None, "sources": {}}


def load_state(path: str | Path = STATE_FILE) -> dict:
    data = _read_json(path, dict)
    state = default_state()
    if data:
        state["last_bulletin"] = data.get("last_bulletin") or None
        state["outage"] = data.get("outage") or None
        sources = data.get("sources")
        state["sources"] = sources if isinstance(sources, dict) else {}
    return state


def save_state(state: dict, path: str | Path = STATE_FILE) -> None:
    write_json_atomic(path, state)


# ---- Panne -------------------------------------------------------------------

def open_or_extend_outage(state: dict, now: datetime, cause: str) -> bool:
    """Ouvre une panne ou prolonge celle en cours. Renvoie True si elle est nouvelle."""
    outage = state.get("outage")
    if outage:
        outage["runs_failed"] = int(outage.get("runs_failed", 0)) + 1
        outage["last_cause"] = cause
        return False
    state["outage"] = {
        "started_at": now.astimezone(timezone.utc).isoformat(),
        "cause": cause,
        "last_cause": cause,
        "runs_failed": 1,
    }
    return True


def close_outage(state: dict) -> dict | None:
    """Clôt la panne en cours et la renvoie (None s'il n'y en avait pas)."""
    outage = state.get("outage")
    state["outage"] = None
    return outage or None


# ---- Transitions des articles en attente (data-model.md : Entrée en attente) --

ARTICLE_FIELDS = ("hash", "title", "link", "summary", "source", "category", "published", "published_at")
EVALUATION_FIELDS = ("score", "decision", "tag", "tags_secondaires", "raison", "score_phase1")


def article_payload(article: dict) -> dict:
    """Champs de l'article conservés dans pending.json (survit au retrait du flux)."""
    return {k: article.get(k, "") for k in ARTICLE_FIELDS}


def evaluation_payload(article: dict) -> dict:
    return {k: article[k] for k in EVALUATION_FIELDS if k in article}


def record_failure(
    pending: dict,
    article: dict,
    reason: str,
    now: datetime,
    max_failures: int,
    with_evaluation: bool = False,
) -> str:
    """Enregistre un échec technique pour un article ; renvoie "deferred" ou "abandoned".

    L'article reste en attente jusqu'à ``max_failures`` échecs pour un même motif,
    puis il est retiré de ``pending`` (le caller journalise l'abandon et le
    marque comme traité). Un changement de motif remet le compteur à zéro.
    """
    h = article["hash"]
    entry = pending.get(h)
    if entry is None or entry.get("reason") != reason:
        entry = {
            "article": article_payload(article),
            "reason": reason,
            "first_deferred_at": (entry or {}).get("first_deferred_at") or now.isoformat(),
            "attempts": 0,
        }
    entry["attempts"] = int(entry.get("attempts", 0)) + 1
    if with_evaluation:
        entry["evaluation"] = evaluation_payload(article)
    if entry["attempts"] >= max_failures:
        pending.pop(h, None)
        return "abandoned"
    pending[h] = entry
    return "deferred"


def pending_articles(pending: dict) -> tuple[list[dict], list[dict]]:
    """Sépare les articles en attente : (à évaluer, déjà évalués à synthétiser).

    Chaque article porte ``_pending_since`` pour être servi avant les nouveaux.
    """
    to_score, to_synthesize = [], []
    for h, entry in pending.items():
        article = dict(entry.get("article") or {})
        if not article:
            continue
        article["hash"] = h
        article["_pending_since"] = entry.get("first_deferred_at") or ""
        evaluation = entry.get("evaluation")
        # Un article déjà évalué (synthèse en échec ou budget épuisé en phase 3)
        # n'est pas réévalué : il rejoint directement la synthèse.
        if evaluation:
            article.update(evaluation)
            to_synthesize.append(article)
        else:
            to_score.append(article)
    return to_score, to_synthesize


def defer_for_budget(pending: dict, article: dict, now: datetime, with_evaluation: bool = False) -> bool:
    """Reporte un article faute de budget (motif `plafond`). Renvoie True s'il est nouveau.

    Un article déjà en attente garde son motif, sa date et son compteur : le
    report faute de budget n'est pas un échec technique.
    """
    h = article["hash"]
    if h in pending:
        if with_evaluation and "evaluation" not in pending[h]:
            pending[h]["evaluation"] = evaluation_payload(article)
        return False
    entry = {
        "article": article_payload(article),
        "reason": "plafond",
        "first_deferred_at": now.isoformat(),
        "attempts": 0,
    }
    if with_evaluation:
        entry["evaluation"] = evaluation_payload(article)
    pending[h] = entry
    return True


def expire_budget_deferrals(pending: dict, now: datetime, max_age_hours: float) -> list[dict]:
    """Retire les reports `plafond` plus vieux que ``max_age_hours`` et les renvoie."""
    expired = []
    for h, entry in list(pending.items()):
        if entry.get("reason") != "plafond":
            continue
        since = _parse_dt(entry.get("first_deferred_at"))
        if since is None or now - since > timedelta(hours=max_age_hours):
            expired.append(dict(entry.get("article") or {}, hash=h))
            del pending[h]
    return expired
