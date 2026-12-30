import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import publish
import state

UTC = timezone.utc


def items(path):
    root = ET.parse(path).getroot()
    return [(i.findtext("guid"), i.findtext("title")) for i in root.iter("item")]


class FeedTests(unittest.TestCase):
    NOW = datetime(2026, 12, 20, 11, tzinfo=UTC)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name) / "output" / "digest.xml"

    def tearDown(self):
        self._tmp.cleanup()

    def bulletin(self):
        return publish.build_bulletin({"Cyber": "## Cyber\n\n- **Sujet** : texte."}, self.NOW)

    def test_bulletin_only(self):
        st = state.default_state()
        st["last_bulletin"] = self.bulletin()
        publish.write_feed(st, self.out)
        self.assertEqual(items(self.out), [(f"{publish.DIGEST_URL}#20261220-1100", "Digest — 20/12 11h")])

    def test_alert_first_with_stable_guid_and_previous_bulletin_kept(self):
        st = state.default_state()
        st["last_bulletin"] = self.bulletin()
        start = self.NOW + timedelta(hours=6)
        state.open_or_extend_outage(st, start, "crédits LLM épuisés")
        publish.write_feed(st, self.out)
        first = items(self.out)

        state.open_or_extend_outage(st, start + timedelta(hours=6), "crédits LLM épuisés")
        publish.write_feed(st, self.out)
        second = items(self.out)

        self.assertEqual(len(second), 2)
        self.assertEqual(first[0][0], second[0][0])
        self.assertEqual(second[0][0], f"{publish.DIGEST_URL}#alerte-20261220-1700")
        self.assertIn("crédits LLM épuisés", second[0][1])
        self.assertEqual(second[1][0], f"{publish.DIGEST_URL}#20261220-1100")

    def test_alert_without_any_bulletin(self):
        st = state.default_state()
        state.open_or_extend_outage(st, self.NOW, "clé API LLM refusée")
        publish.write_feed(st, self.out)
        self.assertEqual(len(items(self.out)), 1)

    def test_footer_lists_sources_to_check_and_degraded_note(self):
        footer = publish.render_footer(
            [{"title": "Flux A", "status": "defaillante", "since": self.NOW.isoformat(), "detail": "HTTP 404"},
             {"title": "Flux B", "status": "muette", "since": "2026-10-01T00:00:00+00:00",
              "detail": "aucun nouvel article"}],
            "2 évaluation(s) et 0 synthèse(s) en échec sur ce run.",
        )
        self.assertIn("Sources à vérifier", footer)
        self.assertIn("Flux A** — en erreur depuis le 20/12/2026 (HTTP 404)", footer)
        self.assertIn("Flux B** — muette", footer)
        self.assertIn("Run dégradé", footer)

    def test_cost_is_partial_or_unknown_when_prices_are_missing(self):
        self.assertEqual(publish.format_cost(0.0314, 0), "0,031 $")
        self.assertEqual(publish.format_cost(0.0314, 2), "0,031 $ (partiel : 2 appel(s) sans prix déclaré)")
        self.assertEqual(publish.format_cost(0.0, 3), "inconnu")

    def test_existing_feed_bulletin_is_migrated(self):
        st = state.default_state()
        st["last_bulletin"] = self.bulletin()
        publish.write_feed(st, self.out)
        migrated = publish.load_existing_bulletin(self.out)
        self.assertEqual(migrated["id"], st["last_bulletin"]["id"])
        self.assertEqual(migrated["title"], st["last_bulletin"]["title"])
        self.assertIn("<h2>Cyber</h2>", migrated["html"])

    def test_migration_of_real_feed(self):
        real = Path(__file__).resolve().parent.parent / "output" / "digest.xml"
        if not real.exists():
            self.skipTest("pas de flux publié")
        self.assertIsNotNone(publish.load_existing_bulletin(real))


if __name__ == "__main__":
    unittest.main()


# ---- US1 : contenu non fiable --------------------------------------------------

class SanitizeTests(unittest.TestCase):
    def test_html_is_escaped(self):
        html = publish.md_to_html('- **Sujet** : <script>alert(1)</script> & <b onclick="x">')
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b onclick", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<strong>Sujet</strong>", html)

    def test_only_http_links_are_emitted(self):
        html = publish.md_to_html("[ok](https://a.example/x?a=1&b=2) [ko](javascript:alert(1)) [ko2](data:text/html,x)")
        self.assertIn('<a href="https://a.example/x?a=1&amp;b=2">ok</a>', html)
        self.assertNotIn('href="javascript', html)
        self.assertNotIn('href="data', html)
        self.assertEqual(html.count("<a href"), 1)

    def test_attribute_injection_through_url_is_neutralised(self):
        html = publish.md_to_html('[x](https://a.example/" onmouseover="alert(1))')
        self.assertNotIn('" onmouseover="', html)

    def test_markdown_escapes_from_score_details_are_rendered_plainly(self):
        html = publish.md_to_html(r"- **4/5** — [Titre \[beta\] \*v2\*](https://a.example/1) — Source")
        self.assertIn('<a href="https://a.example/1">Titre [beta] *v2*</a>', html)

    def test_synthesis_links_are_restricted_to_provided_articles(self):
        md = "- **A** : texte. [Source](https://a.example/1) · [Piège](https://evil.example/x)"
        out = publish.restrict_links(md, {"https://a.example/1"})
        self.assertIn("[Source](https://a.example/1)", out)
        self.assertNotIn("evil.example", out)
        self.assertIn("Piège", out)


class DescriptionTests(unittest.TestCase):
    """Le champ description est souvent rendu comme du HTML par les lecteurs RSS."""

    def test_description_never_carries_raw_untrusted_markup(self):
        tmp = tempfile.TemporaryDirectory()
        out = Path(tmp.name) / "digest.xml"
        st = state.default_state()
        st["last_bulletin"] = publish.build_bulletin(
            {"Cyber": "## Cyber\n\n- **X** : <script>alert(1)</script> <img src=x onerror=y>"},
            datetime(2026, 12, 20, 11, tzinfo=UTC))
        state.open_or_extend_outage(st, datetime(2026, 12, 20, 17, tzinfo=UTC), "<b>cause</b>")
        publish.write_feed(st, out)
        root = ET.parse(out).getroot()
        for item in root.iter("item"):
            description = item.findtext("description")
            self.assertNotIn("<script", description)
            self.assertNotIn("<img", description)
            self.assertNotIn("<b>", description)
        tmp.cleanup()

    def test_unreadable_existing_feed_is_logged(self):
        import audit
        audit.reset()
        tmp = tempfile.TemporaryDirectory()
        bad = Path(tmp.name) / "digest.xml"
        bad.write_text("<rss><channel><item>", encoding="utf-8")
        self.assertIsNone(publish.load_existing_bulletin(bad))
        self.assertEqual(audit.error_count(), 1)
        audit.reset()
        tmp.cleanup()
