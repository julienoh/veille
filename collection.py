"""Garde-fous de collecte appliqués avant tout appel LLM."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

import feedparser

from audit import mask_secrets


def compute_collection_cutoff(
    now: datetime,
    last_success: datetime | None,
    *,
    initial_lookback_hours: int,
    overlap_minutes: int,
) -> datetime:
    """Calcule le début de la fenêtre sans trou entre deux runs réussis.

    Le dernier run réussi est la référence, et non l'heure théorique du cron :
    un run retardé ou manqué ne crée donc pas de période aveugle. Un léger
    chevauchement est volontaire ; ``seen.json`` absorbe les doublons.
    """
    if now.tzinfo is None:
        raise ValueError("now doit être timezone-aware")

    if last_success is not None:
        if last_success.tzinfo is None:
            last_success = last_success.replace(tzinfo=timezone.utc)
        if last_success <= now:
            return last_success - timedelta(minutes=overlap_minutes)

    return now - timedelta(hours=initial_lookback_hours)


def limit_articles(
    articles: list[dict],
    *,
    max_per_source: int,
    max_total: int,
) -> tuple[list[dict], dict[str, int]]:
    """Priorise et applique les plafonds avant le scoring.

    Ordre : d'abord les articles en attente (champ ``_pending_since``), du plus
    ancien au plus récent ; puis les nouveaux, du plus récent au plus ancien, les
    articles sans date en dernier. Les éléments écartés ne sont pas modifiés et
    ne doivent pas être ajoutés à ``seen.json``.
    """
    if max_per_source < 1 or max_total < 1:
        raise ValueError("les plafonds doivent être strictement positifs")

    indexed = list(enumerate(articles))
    indexed.sort(key=lambda pair: _priority_key(pair[1]) + (pair[0],))

    selected: list[dict] = []
    per_source: Counter[str] = Counter()
    dropped_per_source = 0
    dropped_global = 0

    for _, article in indexed:
        source = article.get("source", "?")
        if per_source[source] >= max_per_source:
            dropped_per_source += 1
            continue
        if len(selected) >= max_total:
            dropped_global += 1
            continue
        selected.append(article)
        per_source[source] += 1

    return selected, {
        "per_source": dropped_per_source,
        "global": dropped_global,
        "total": dropped_per_source + dropped_global,
    }


def _priority_key(article: dict) -> tuple:
    if article.get("_pending_since") is not None:
        since = _parse_iso(article.get("_pending_since"))
        return (0, since.timestamp() if since else float("-inf"))
    return (1, -_published_timestamp(article))


def _published_timestamp(article: dict) -> float:
    value = article.get("published_at", "")
    if not value:
        return float("-inf")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError):
        return float("-inf")


# ---- Téléchargement des flux (research R1) -----------------------------------

@dataclass
class FetchResult:
    """Résultat du téléchargement d'un flux.

    ``error`` est renseigné si la source est en erreur (réseau, délai, HTTP ≥ 400,
    contenu illisible) ; ``warning`` si le flux est exploitable mais imparfait.
    """

    entries: list = field(default_factory=list)
    error: str | None = None
    warning: str | None = None
    status: int | None = None


@dataclass
class HttpResponse:
    status_code: int
    content: bytes = b""
    headers: dict = field(default_factory=dict)
    url: str = ""


def _default_http_get(url: str, timeout: float) -> HttpResponse:
    """Téléchargement par la bibliothèque standard, avec les en-têtes de feedparser.

    Même client HTTP que feedparser utilisait seul auparavant (certains sites,
    dont schneier.com, refusent d'autres clients), avec un délai borné en plus.
    Une réponse HTTP d'erreur est renvoyée comme réponse, pas comme exception.
    """
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={
        "User-Agent": feedparser.USER_AGENT,
        "Accept": feedparser.http.ACCEPT_HEADER,
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return HttpResponse(resp.status, resp.read(), dict(resp.headers), resp.geturl())
    except urllib.error.HTTPError as e:
        return HttpResponse(e.code, b"", dict(e.headers or {}), url)
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise TimeoutError(str(e.reason)) from e
        raise


def fetch_feed(url: str, timeout: float, http_get: Callable | None = None) -> FetchResult:
    """Télécharge puis analyse un flux, sans jamais lever d'exception."""
    http_get = http_get or _default_http_get
    try:
        response = http_get(url, timeout)
    except Exception as e:  # TimeoutError, URLError, autres
        name = type(e).__name__
        if "Timeout" in name:
            return FetchResult(error=f"délai dépassé ({timeout:g} s)")
        return FetchResult(error=f"erreur réseau ({name}: {str(e)[:100]})")

    status = getattr(response, "status_code", None)
    if isinstance(status, int) and not 200 <= status < 300:
        # 3xx ici = redirection non suivie (boucle ou limite atteinte).
        label = f"HTTP {status}" if status >= 400 else f"HTTP {status} (redirection non aboutie)"
        return FetchResult(error=label, status=status)

    headers = {k.lower(): v for k, v in dict(getattr(response, "headers", {}) or {}).items()}
    response_headers = {"content-location": str(getattr(response, "url", url))}
    if "content-type" in headers:
        response_headers["content-type"] = headers["content-type"]
    try:
        parsed = feedparser.parse(response.content, response_headers=response_headers)
    except Exception as e:
        return FetchResult(error=f"contenu illisible ({type(e).__name__})", status=status)

    entries = list(parsed.entries)
    if parsed.get("bozo") and not entries:
        exc = parsed.get("bozo_exception")
        detail = type(exc).__name__ if exc else "format inconnu"
        return FetchResult(error=f"contenu illisible ({detail})", status=status)
    warning = None
    if parsed.get("bozo"):
        exc = parsed.get("bozo_exception")
        warning = f"flux imparfait ({type(exc).__name__ if exc else 'bozo'})"
    return FetchResult(entries=entries, warning=warning, status=status)


def entry_datetime(entry) -> datetime | None:
    """Date de publication (ou de mise à jour) d'une entrée, en UTC."""
    ts = entry.get("published_parsed") or entry.get("updated_parsed")
    if not ts:
        return None
    return datetime(*ts[:6], tzinfo=timezone.utc)


# ---- Santé des sources (data-model.md : Source) ------------------------------

def update_source_health(
    health: dict,
    sources: list[dict],
    results: dict[str, FetchResult],
    now: datetime,
) -> None:
    """Met à jour ``health`` (clé = xmlUrl) à partir des résultats du run.

    Les sources absentes de l'OPML sont retirées.
    """
    urls = {src["xmlUrl"] for src in sources}
    for url in list(health):
        if url not in urls:
            del health[url]

    for src in sources:
        url = src["xmlUrl"]
        result = results.get(url)
        if result is None:
            continue
        h = health.setdefault(url, {
            "consecutive_failures": 0,
            "last_error": None,
            "last_success_at": None,
            "last_entry_at": None,
        })
        if result.error:
            h["consecutive_failures"] = int(h.get("consecutive_failures", 0)) + 1
            # Publiée dans state.json, sources-health.md et le pied de bulletin (FR-032).
            h["last_error"] = mask_secrets(result.error)
            if h["consecutive_failures"] == 1 or not h.get("failing_since"):
                h["failing_since"] = now.isoformat()
            continue
        h["consecutive_failures"] = 0
        h["last_error"] = None
        h.pop("failing_since", None)
        h["last_success_at"] = now.isoformat()
        dates = [d for d in (entry_datetime(e) for e in result.entries) if d is not None]
        if dates:
            newest = max(dates)
            previous = _parse_iso(h.get("last_entry_at"))
            if previous is None or newest > previous:
                h["last_entry_at"] = newest.isoformat()


def source_status(
    h: dict,
    now: datetime,
    *,
    failure_threshold: int,
    silent_days: int,
) -> str:
    """État dérivé : ok, en_erreur, defaillante ou muette."""
    failures = int(h.get("consecutive_failures", 0))
    if failures >= failure_threshold:
        return "defaillante"
    if failures > 0:
        return "en_erreur"
    last_entry = _parse_iso(h.get("last_entry_at"))
    if last_entry is not None and now - last_entry > timedelta(days=silent_days):
        return "muette"
    return "ok"


def sources_to_check(
    health: dict,
    sources: list[dict],
    now: datetime,
    *,
    failure_threshold: int,
    silent_days: int,
) -> list[dict]:
    """Sources défaillantes ou muettes, pour le bulletin et sources-health.md."""
    rows = []
    for src in sources:
        h = health.get(src["xmlUrl"])
        if not h:
            continue
        status = source_status(h, now, failure_threshold=failure_threshold, silent_days=silent_days)
        if status not in ("defaillante", "muette"):
            continue
        if status == "defaillante":
            since = h.get("failing_since") or h.get("last_success_at")
            detail = h.get("last_error") or ""
        else:
            since = h.get("last_entry_at")
            detail = "aucun nouvel article"
        rows.append({
            "title": src["title"],
            "url": src["xmlUrl"],
            "category": src["category"],
            "status": status,
            "since": since,
            "failures": int(h.get("consecutive_failures", 0)),
            "detail": detail,
        })
    return rows


def _parse_iso(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


# ---- Normalisation des articles (data-model.md : Article) --------------------

SUMMARY_MAX_CHARS = 800


def normalize_entry(entry, source: dict, article_hash: str, published: datetime | None) -> dict:
    """Construit l'article à partir d'une entrée de flux, champs normalisés.

    - ``link`` : conservé seulement s'il s'agit d'une adresse http(s), vide sinon ;
    - ``summary`` : sans HTML, espaces réduits, 800 caractères au plus ;
    - ``published_at`` : date ISO UTC, ou vide si le flux n'en donne pas.
    """
    link = (entry.get("link") or "").strip()
    if not re.match(r"^https?://", link, re.IGNORECASE):
        link = ""
    summary = entry.get("summary") or entry.get("description") or ""
    summary = re.sub(r"<[^>]+>", " ", summary)
    summary = re.sub(r"\s+", " ", summary).strip()[:SUMMARY_MAX_CHARS]
    return {
        "hash": article_hash,
        "title": " ".join((entry.get("title") or "").split()),
        "link": link,
        "summary": summary,
        "source": source["title"],
        "category": source["category"],
        "published": entry.get("published", ""),
        # Champ normalisé utilisé pour prioriser les plus récents avant les plafonds.
        "published_at": published.isoformat() if published else "",
    }
