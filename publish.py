"""Publication du flux RSS (contracts/rss-feed.md).

Le flux est reconstruit à partir de `state.json` à chaque écriture :
- une **alerte** si une panne est ouverte, avec un `guid` fixe dérivé de la date
  de début de la panne (le lecteur RSS ne la présente qu'une fois) ;
- le **dernier bulletin** publié, conservé tel quel tant qu'aucun nouveau
  bulletin ne le remplace.
"""

from __future__ import annotations

import html as html_lib
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from feedgen.feed import FeedGenerator

import audit

DIGEST_URL = "https://julienoh.github.io/veille/digest.xml"
OUTPUT_FILE = "output/digest.xml"

STATUS_LABELS = {"defaillante": "en erreur", "muette": "muette"}


# ---- Markdown → HTML ---------------------------------------------------------

_SAFE_URL = re.compile(r"^https?://[^\s\"'<>]+$", re.IGNORECASE)
_MD_LINK = re.compile(r"\[([^\]\n]+?)\]\(([^)\s]+)\)")
# Caractères échappés par score_details (\\ \* \_ \[ \]) protégés pendant la conversion.
_ESCAPES = {"\\\\": "\x00", "\\*": "\x01", "\\_": "\x02", "\\[": "\x03", "\\]": "\x04"}
_UNESCAPE = {"\x00": "\\", "\x01": "*", "\x02": "_", "\x03": "[", "\x04": "]"}


def is_safe_url(url: str) -> bool:
    """Seuls les liens web absolus http(s) sont publiés (FR-020)."""
    return bool(_SAFE_URL.match(url or ""))


def restrict_links(md: str, allowed: set[str]) -> str:
    """Retire d'un Markdown produit par le LLM les liens absents de ``allowed``.

    Le texte du lien est conservé ; seule la cible disparaît (research R9).
    """
    def keep(m: re.Match) -> str:
        return m.group(0) if m.group(2) in allowed else m.group(1)

    return _MD_LINK.sub(keep, md)


def md_to_html(md: str) -> str:
    """Conversion Markdown → HTML minimale et sûre, sans dépendance externe.

    Tout le texte est d'abord échappé : aucune balise venue d'un flux ou d'un LLM
    ne passe. Seules les constructions produites par les prompts sont ensuite
    converties : ## titres, **gras**, [liens](http(s)://…) et listes `- `.
    """
    html = md
    for raw, token in _ESCAPES.items():
        html = html.replace(raw, token)
    html = html_lib.escape(html, quote=True)
    html = re.sub(r"^## (.+)$", r"<h2>\1</h2>", html, flags=re.MULTILINE)
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)

    def link(m: re.Match) -> str:
        url = html_lib.unescape(m.group(2))
        if not is_safe_url(url):
            return m.group(1)
        return f'<a href="{html_lib.escape(url, quote=True)}">{m.group(1)}</a>'

    html = _MD_LINK.sub(link, html)

    lines = html.split("\n")
    out = []
    in_list = False
    for line in lines:
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{line[2:]}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(line)
    if in_list:
        out.append("</ul>")
    result = "\n".join(out)
    for token, char in _UNESCAPE.items():
        result = result.replace(token, char)
    return result


# ---- Bulletin ----------------------------------------------------------------

def _fmt_day(value: str | None) -> str:
    if not value:
        return "date inconnue"
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc).strftime("%d/%m/%Y")
    except ValueError:
        return value


def format_cost(cost: float, unpriced: int) -> str:
    """Coût d'un run en dollars, signalé partiel si des appels n'ont pas de prix (FR-036)."""
    if unpriced and not cost:
        return "inconnu"
    total = f"{cost:.3f} $".replace(".", ",")
    return f"{total} (partiel : {unpriced} appel(s) sans prix déclaré)" if unpriced else total


def render_footer(
    sources_to_check: list[dict],
    degraded_note: str | None = None,
    info_note: str | None = None,
    cost_note: str | None = None,
) -> str:
    """Pied de bulletin : run dégradé, reports faute de budget, sources à vérifier, coût."""
    parts = []
    if degraded_note:
        parts.append(f"**Run dégradé** : {degraded_note}")
    if info_note:
        parts.append(f"**Reports** : {info_note}")
    if sources_to_check:
        lines = ["## Sources à vérifier", ""]
        for row in sources_to_check:
            label = STATUS_LABELS.get(row["status"], row["status"])
            line = f"- **{row['title']}** — {label} depuis le {_fmt_day(row.get('since'))}"
            if row.get("detail"):
                line += f" ({row['detail']})"
            lines.append(line)
        parts.append("\n".join(lines))
    if cost_note:
        parts.append(f"**Coût du run** : {cost_note}")
    return "\n\n".join(parts)


def build_bulletin(sections: dict[str, str], now: datetime, footer_md: str = "") -> dict:
    """Construit le bulletin d'un run à partir des synthèses par catégorie."""
    content_md = "\n\n".join(sections.values())
    if footer_md:
        content_md = f"{content_md}\n\n{footer_md}"
    return {
        "id": f"{DIGEST_URL}#{now.strftime('%Y%m%d-%H%M')}",
        "published_at": now.astimezone(timezone.utc).isoformat(),
        "title": f"Digest — {now.strftime('%d/%m %Hh')}",
        "html": md_to_html(content_md),
    }


# ---- Alerte ------------------------------------------------------------------

def _run_url() -> str | None:
    server = os.environ.get("GITHUB_SERVER_URL")
    repo = os.environ.get("GITHUB_REPOSITORY")
    run_id = os.environ.get("GITHUB_RUN_ID")
    if server and repo and run_id:
        return f"{server}/{repo}/actions/runs/{run_id}"
    return None


def build_alert(outage: dict) -> dict:
    """Élément d'alerte d'une panne ouverte (guid fixe pour toute la panne)."""
    started = datetime.fromisoformat(outage["started_at"]).astimezone(timezone.utc)
    cause = outage.get("cause") or "cause inconnue"
    last_cause = outage.get("last_cause") or cause
    runs = int(outage.get("runs_failed", 1))
    lines = [
        f"Le pipeline de veille est en échec depuis le {started.strftime('%d/%m/%Y à %Hh%M')} UTC.",
        "",
        f"- **Cause initiale** : {cause}",
    ]
    if last_cause != cause:
        lines.append(f"- **Dernière cause** : {last_cause}")
    lines += [
        f"- **Runs en échec** : {runs}",
        "- **Action attendue** : corriger la cause ; les articles encore publiés par les "
        "sources seront repris au premier run réussi.",
    ]
    url = _run_url()
    if url:
        lines.append(f"- **Dernière exécution** : [GitHub Actions]({url})")
    text = "\n".join(lines)
    return {
        "id": f"{DIGEST_URL}#alerte-{started.strftime('%Y%m%d-%H%M')}",
        "published_at": started.isoformat(),
        "title": f"⚠ Veille en panne depuis le {started.strftime('%d/%m')} — {cause}",
        "html": md_to_html(text),
    }


# ---- Reprise de l'ancien flux ------------------------------------------------

def load_existing_bulletin(path: str | Path = OUTPUT_FILE) -> dict | None:
    """Relit le bulletin d'un flux déjà publié (migration vers state.json)."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as e:
        audit.record_message(
            "state", str(path),
            f"flux existant illisible, dernier bulletin non repris ({type(e).__name__})",
        )
        return None
    ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
    for item in root.iter("item"):
        guid = item.findtext("guid") or ""
        if "#alerte-" in guid:
            continue
        pub = item.findtext("pubDate")
        try:
            published = parsedate_to_datetime(pub).astimezone(timezone.utc).isoformat() if pub else None
        except (TypeError, ValueError):
            published = None
        return {
            "id": guid or DIGEST_URL,
            "published_at": published or datetime.now(timezone.utc).isoformat(),
            "title": item.findtext("title") or "Digest",
            "html": item.findtext("content:encoded", namespaces=ns) or "",
        }
    return None


# ---- Écriture du flux --------------------------------------------------------

def write_feed(state: dict, output_file: str | Path = OUTPUT_FILE) -> None:
    """Génère le flux RSS : alerte éventuelle puis dernier bulletin."""
    fg = FeedGenerator()
    fg.id(DIGEST_URL)
    fg.title("Veille IA & Cyber — Digest perso")
    fg.link(href=DIGEST_URL, rel="self")
    fg.description("Digest IA et cybersécurité généré par LLM")
    fg.language("fr")

    items = []
    if state.get("outage"):
        items.append(build_alert(state["outage"]))
    if state.get("last_bulletin"):
        items.append(state["last_bulletin"])

    for item in items:
        fe = fg.add_entry(order="append")
        fe.id(item["id"])
        fe.guid(item["id"], permalink=False)
        fe.title(item["title"])
        fe.link(href=DIGEST_URL)
        fe.pubDate(datetime.fromisoformat(item["published_at"]))
        # description et content:encoded portent le même HTML, déjà échappé par
        # md_to_html : de nombreux lecteurs rendent aussi `description` comme du
        # HTML, il ne doit donc jamais contenir de contenu brut (FR-020).
        safe_html = item.get("html") or html_lib.escape(item["title"])
        fe.description(safe_html)
        fe.content(safe_html, type="CDATA")

    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    fg.rss_file(str(output_file), pretty=True)
