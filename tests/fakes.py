"""Doublures de test : faux fournisseur LLM et faux téléchargeur HTTP, sans réseau."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

import audit
import llm_client


# ---- LLM ---------------------------------------------------------------------

class FakeAPIError(Exception):
    """Imite une erreur HTTP des SDK (attribut ``status_code``)."""

    def __init__(self, status_code: int, message: str = "erreur simulée"):
        super().__init__(f"Error code: {status_code} - {message}")
        self.status_code = status_code


class FakeTimeout(Exception):
    """Nom contenant « Timeout » : classé comme erreur passagère."""


class FakeLLM:
    """Fournisseur LLM simulé, appelable comme ``call(model, prompt, max_tokens)``.

    Par défaut, répond selon le type de prompt : scoring (score fixe), dédup
    (aucun groupe), synthèse (Markdown citant chaque lien fourni). ``script``
    permet de forcer des réponses ou des exceptions, consommées dans l'ordre.
    ``cost`` est le prix déclaré par appel. Les tests redéfinissent ``reply``.
    """

    def __init__(self, score: int = 4, script: list | None = None, error_for=None, cost: float | None = 0.0):
        self.score = score
        self.script = list(script or [])
        self.error_for = error_for  # fonction (kind, prompt) -> Exception | None
        self.cost = cost
        self.calls: list[tuple[str, str]] = []

    @staticmethod
    def kind(prompt: str) -> str:
        if "Score (procédure" in prompt:
            return "scoring"
        if "identifier les doublons" in prompt:
            return "dedup"
        return "synthese"

    def __call__(self, model: str, prompt: str, max_tokens: int) -> tuple[str, float | None]:
        return self.reply(model, prompt, max_tokens), self.cost

    def reply(self, model: str, prompt: str, max_tokens: int) -> str:
        kind = self.kind(prompt)
        self.calls.append((kind, prompt))
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self.error_for:
            exc = self.error_for(kind, prompt)
            if exc is not None:
                raise exc
        if kind == "scoring":
            decision = {5: "read_now", 4: "read_later", 3: "skim"}.get(self.score, "archive")
            return json.dumps({"score": self.score, "decision": decision,
                               "tags": ["cyber_vuln"], "raison": "raison simulée"})
        if kind == "dedup":
            return json.dumps({"groupes": []})
        category = prompt.split("Catégorie : ", 1)[1].split("\n", 1)[0]
        return f"## {category}\n\n- **Sujet** : synthèse simulée."

    def count(self, kind: str) -> int:
        return sum(1 for k, _ in self.calls if k == kind)


# ---- HTTP --------------------------------------------------------------------

@dataclass
class FakeResponse:
    status_code: int = 200
    content: bytes = b""
    headers: dict = field(default_factory=lambda: {"content-type": "application/rss+xml"})
    url: str = ""


class FakeHTTP:
    """Téléchargeur simulé : ``routes`` associe une URL à une réponse ou une exception."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[tuple[str, float]] = []

    def __call__(self, url: str, timeout: float):
        self.calls.append((url, timeout))
        item = self.routes.get(url)
        if item is None:
            return FakeResponse(status_code=404, url=url)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, FakeResponse):
            item.url = item.url or url
            return item
        return FakeResponse(content=item.encode("utf-8"), url=url)


def rss(items: list[dict], title: str = "Flux test") -> str:
    """Construit un flux RSS 2.0. ``items`` : dicts title, link, summary, published."""
    body = []
    for it in items:
        pub = it.get("published")
        pub_xml = f"<pubDate>{format_datetime(pub)}</pubDate>" if pub else ""
        body.append(
            f"<item><title>{escape(it['title'])}</title><link>{escape(it['link'])}</link>"
            f"<description>{escape(it.get('summary', 'résumé'))}</description>{pub_xml}</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>{escape(title)}</title><link>https://example.org/</link>"
        f"<description>test</description>{''.join(body)}</channel></rss>"
    )


def articles_feed(prefix: str, n: int, now: datetime, minutes_ago: int = 30) -> str:
    """Flux de ``n`` articles récents aux adresses https://<prefix>.example/<i>."""
    return rss([
        {
            "title": f"{prefix} article {i}",
            "link": f"https://{prefix}.example/{i}",
            "summary": f"résumé {prefix} {i}",
            "published": now - timedelta(minutes=minutes_ago + i),
        }
        for i in range(n)
    ])


# ---- Espace de travail -------------------------------------------------------

def opml(sources: list[tuple[str, str, str]]) -> str:
    """OPML à partir de (catégorie, titre, url)."""
    cats: dict[str, list[str]] = {}
    for cat, title, url in sources:
        cats.setdefault(cat, []).append(
            f'<outline type="rss" text="{escape(title)}" xmlUrl="{escape(url)}"/>'
        )
    body = "".join(
        f'<outline text="{escape(cat)}">{"".join(feeds)}</outline>' for cat, feeds in cats.items()
    )
    return f'<?xml version="1.0"?><opml version="2.0"><head/><body>{body}</body></opml>'


class Workspace:
    """Répertoire temporaire servant de racine de dépôt le temps d'un test."""

    def __init__(self, sources: list[tuple[str, str, str]]):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name)
        self._cwd = os.getcwd()
        (self.path / "sources.opml").write_text(opml(sources), encoding="utf-8")

    def __enter__(self):
        os.chdir(self.path)
        audit.reset()
        self._sleep = llm_client._sleep
        llm_client._sleep = lambda s: None
        return self

    def __exit__(self, *exc):
        llm_client._sleep = self._sleep
        audit.reset()
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def read(self, name: str) -> str:
        return (self.path / name).read_text(encoding="utf-8")

    def json(self, name: str):
        return json.loads(self.read(name))

    def exists(self, name: str) -> bool:
        return (self.path / name).exists()


UTC = timezone.utc
