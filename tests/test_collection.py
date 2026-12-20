import unittest
from datetime import datetime, timedelta, timezone

from collection import compute_collection_cutoff, limit_articles


UTC = timezone.utc


class CollectionCutoffTests(unittest.TestCase):
    def test_uses_last_success_with_overlap(self):
        now = datetime(2026, 8, 8, 5, tzinfo=UTC)
        previous = datetime(2026, 8, 7, 17, tzinfo=UTC)

        cutoff = compute_collection_cutoff(
            now,
            previous,
            initial_lookback_hours=14,
            overlap_minutes=60,
        )

        self.assertEqual(cutoff, datetime(2026, 8, 7, 16, tzinfo=UTC))

    def test_falls_back_to_initial_window_without_state(self):
        now = datetime(2026, 8, 8, 5, tzinfo=UTC)

        cutoff = compute_collection_cutoff(
            now,
            None,
            initial_lookback_hours=14,
            overlap_minutes=60,
        )

        self.assertEqual(cutoff, now - timedelta(hours=14))

    def test_ignores_future_state(self):
        now = datetime(2026, 8, 8, 5, tzinfo=UTC)

        cutoff = compute_collection_cutoff(
            now,
            now + timedelta(hours=1),
            initial_lookback_hours=14,
            overlap_minutes=60,
        )

        self.assertEqual(cutoff, now - timedelta(hours=14))


class ArticleLimitTests(unittest.TestCase):
    @staticmethod
    def article(source, hour, name):
        return {
            "source": source,
            "title": name,
            "published_at": f"2026-08-07T{hour:02d}:00:00+00:00",
        }

    def test_applies_source_limit_before_global_limit(self):
        articles = [
            self.article("arXiv", 18, "a3"),
            self.article("arXiv", 17, "a2"),
            self.article("arXiv", 16, "a1"),
            self.article("CERT", 15, "c1"),
            self.article("ANSSI", 14, "n1"),
        ]

        selected, dropped = limit_articles(
            articles,
            max_per_source=2,
            max_total=3,
        )

        self.assertEqual([a["title"] for a in selected], ["a3", "a2", "c1"])
        self.assertEqual(dropped, {"per_source": 1, "global": 1, "total": 2})

    def test_prioritizes_dated_articles_and_keeps_inputs_untouched(self):
        undated = {"source": "Blog", "title": "sans date", "published_at": ""}
        recent = self.article("CERT", 20, "récent")
        articles = [undated, recent]

        selected, _ = limit_articles(
            articles,
            max_per_source=50,
            max_total=1,
        )

        self.assertEqual(selected, [recent])
        self.assertNotIn("seen", undated)


if __name__ == "__main__":
    unittest.main()


# ---- Téléchargement et santé des sources (US2) -------------------------------

from collection import FetchResult, fetch_feed, source_status, sources_to_check, update_source_health
from fakes import FakeHTTP, FakeResponse, FakeTimeout, articles_feed


class FetchFeedTests(unittest.TestCase):
    NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
    URL = "https://feed.example/rss"

    def fetch(self, item):
        return fetch_feed(self.URL, 15, FakeHTTP({self.URL: item}))

    def test_valid_feed(self):
        result = self.fetch(articles_feed("a", 3, self.NOW))
        self.assertIsNone(result.error)
        self.assertEqual(len(result.entries), 3)

    def test_http_error_status(self):
        result = self.fetch(FakeResponse(status_code=404))
        self.assertEqual(result.error, "HTTP 404")

    def test_timeout(self):
        result = self.fetch(FakeTimeout("read timeout"))
        self.assertIn("délai dépassé", result.error)

    def test_network_error(self):
        result = self.fetch(ConnectionError("refused"))
        self.assertIn("erreur réseau", result.error)

    def test_unreadable_content(self):
        result = self.fetch("<html><body>Pas un flux</body>")
        self.assertIn("contenu illisible", result.error)

    def test_bozo_with_entries_is_only_a_warning(self):
        broken = articles_feed("a", 2, self.NOW).replace("</channel></rss>", "</channel>")
        result = self.fetch(broken)
        self.assertIsNone(result.error)
        self.assertTrue(result.entries)
        self.assertIsNotNone(result.warning)

    def test_timeout_is_passed_to_downloader(self):
        http = FakeHTTP({self.URL: articles_feed("a", 1, self.NOW)})
        fetch_feed(self.URL, 15, http)
        self.assertEqual(http.calls, [(self.URL, 15)])


class SourceHealthTests(unittest.TestCase):
    NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
    SRC = [{"title": "A", "xmlUrl": "https://a", "category": "Cyber"}]

    def test_consecutive_failures_then_reset(self):
        health = {}
        for i in range(5):
            update_source_health(health, self.SRC, {"https://a": FetchResult(error="HTTP 404")},
                                 self.NOW + timedelta(hours=i))
        h = health["https://a"]
        self.assertEqual(h["consecutive_failures"], 5)
        self.assertEqual(h["failing_since"], self.NOW.isoformat())
        self.assertEqual(source_status(h, self.NOW, failure_threshold=5, silent_days=30), "defaillante")
        rows = sources_to_check(health, self.SRC, self.NOW, failure_threshold=5, silent_days=30)
        self.assertEqual([r["status"] for r in rows], ["defaillante"])

        update_source_health(health, self.SRC, {"https://a": FetchResult(entries=[])}, self.NOW)
        self.assertEqual(health["https://a"]["consecutive_failures"], 0)
        self.assertNotIn("failing_since", health["https://a"])

    def test_error_cause_is_stored_without_secrets(self):
        """T064 : la cause est publiée (state.json, sources-health.md, pied de bulletin)."""
        health = {}
        cause = "erreur réseau (Err: https://x?key=sk-or-v1-abcdef0123456789 Bearer eyJhbGciOiJIUzI1NiJ9.x)"
        update_source_health(health, self.SRC, {"https://a": FetchResult(error=cause)}, self.NOW)
        stored = health["https://a"]["last_error"]
        self.assertNotIn("abcdef0123456789", stored)
        self.assertNotIn("eyJhbGci", stored)
        self.assertIn("sk-***", stored)
        self.assertIn("Bearer ***", stored)

    def test_below_threshold_is_not_reported(self):
        health = {}
        update_source_health(health, self.SRC, {"https://a": FetchResult(error="HTTP 500")}, self.NOW)
        self.assertEqual(sources_to_check(health, self.SRC, self.NOW, failure_threshold=5, silent_days=30), [])

    def test_silent_source(self):
        import feedparser
        old = feedparser.parse(articles_feed("a", 1, self.NOW - timedelta(days=40))).entries
        health = {}
        update_source_health(health, self.SRC, {"https://a": FetchResult(entries=old)}, self.NOW)
        rows = sources_to_check(health, self.SRC, self.NOW, failure_threshold=5, silent_days=30)
        self.assertEqual([r["status"] for r in rows], ["muette"])

    def test_sources_removed_from_opml_are_forgotten(self):
        health = {"https://gone": {"consecutive_failures": 3}}
        update_source_health(health, self.SRC, {}, self.NOW)
        self.assertNotIn("https://gone", health)


# ---- US3 : doublons, articles incomplets, priorité des articles en attente ---

import audit
import digest


class CollectionNoLossTests(unittest.TestCase):
    NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)

    def setUp(self):
        audit.reset()

    def tearDown(self):
        audit.reset()

    def test_same_link_in_two_feeds_is_collected_once(self):
        feed = articles_feed("same", 2, self.NOW)
        sources = [{"title": "A", "xmlUrl": "https://a", "category": "X"},
                   {"title": "B", "xmlUrl": "https://b", "category": "Y"}]
        articles, _ = digest.fetch_recent_articles(
            sources, {}, self.NOW - timedelta(days=1), FakeHTTP({"https://a": feed, "https://b": feed}))
        self.assertEqual(len(articles), 2)

    def test_article_without_link_nor_title_is_dropped_and_logged(self):
        from fakes import rss
        feed = rss([{"title": "", "link": "", "published": self.NOW},
                    {"title": "ok", "link": "https://x/1", "published": self.NOW}])
        sources = [{"title": "A", "xmlUrl": "https://a", "category": "X"}]
        articles, _ = digest.fetch_recent_articles(
            sources, {}, self.NOW - timedelta(days=1), FakeHTTP({"https://a": feed}))
        self.assertEqual([a["title"] for a in articles], ["ok"])
        self.assertIn("sans adresse ni titre", audit._errors[0]["message"])

    def test_pending_articles_are_skipped_at_collection(self):
        feed = articles_feed("a", 2, self.NOW)
        sources = [{"title": "A", "xmlUrl": "https://a", "category": "X"}]
        first, _ = digest.fetch_recent_articles(sources, {}, self.NOW - timedelta(days=1),
                                                FakeHTTP({"https://a": feed}))
        again, _ = digest.fetch_recent_articles(sources, {}, self.NOW - timedelta(days=1),
                                                FakeHTTP({"https://a": feed}), skip={first[0]["hash"]})
        self.assertEqual(len(again), 1)

    def test_pending_articles_are_served_first_oldest_first(self):
        fresh = [{"source": "s", "published_at": (self.NOW - timedelta(minutes=i)).isoformat(), "id": f"f{i}"}
                 for i in range(3)]
        pending = [
            {"source": "s", "_pending_since": (self.NOW - timedelta(hours=1)).isoformat(), "id": "p-recent"},
            {"source": "s", "_pending_since": (self.NOW - timedelta(hours=5)).isoformat(), "id": "p-old"},
        ]
        selected, dropped = limit_articles(fresh + pending, max_per_source=50, max_total=3)
        self.assertEqual([a["id"] for a in selected], ["p-old", "p-recent", "f0"])
        self.assertEqual(dropped["global"], 2)
