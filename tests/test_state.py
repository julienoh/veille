import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import audit
import state
from fakes import Workspace

UTC = timezone.utc


class StateFilesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        audit.reset()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()
        audit.reset()

    def test_absent_files_give_defaults(self):
        self.assertEqual(state.load_seen(), {})
        self.assertEqual(state.load_pending(), {})
        self.assertEqual(state.load_state(), state.default_state())
        self.assertEqual(audit.error_count(), 0)  # normal au premier run
        self.assertIsNone(state.load_last_success())
        # Fenêtre initiale déclenchée : visible dans le journal (FR-002, cas limite).
        self.assertEqual(audit.error_count(), 1)
        self.assertIn("fenêtre initiale", audit._errors[0]["message"])

    def test_unreadable_files_give_defaults_and_are_reported(self):
        for name in (state.SEEN_FILE, state.PENDING_FILE, state.LAST_SUCCESS_FILE, state.STATE_FILE):
            Path(name).write_text("{pas du json", encoding="utf-8")
        self.assertEqual(state.load_seen(), {})
        self.assertEqual(state.load_pending(), {})
        self.assertIsNone(state.load_last_success())
        self.assertEqual(state.load_state(), state.default_state())
        self.assertEqual(audit.error_count(), 4)
        self.assertTrue(all(e["phase"] == "state" for e in audit._errors))

    def test_round_trips(self):
        now = datetime(2026, 12, 20, 12, tzinfo=UTC)
        state.save_seen({"a": now.isoformat()}, now, 14)
        state.save_pending({"b": {"reason": "plafond"}})
        state.save_last_success(now)
        st = state.default_state()
        st["sources"] = {"https://x": {"consecutive_failures": 2}}
        state.save_state(st)

        self.assertEqual(state.load_seen(), {"a": now.isoformat()})
        self.assertEqual(state.load_pending(), {"b": {"reason": "plafond"}})
        self.assertEqual(state.load_last_success(), now)
        self.assertEqual(state.load_state()["sources"], st["sources"])
        self.assertFalse(any(p.suffix == ".tmp" for p in Path(".").iterdir()))

    def test_seen_purges_old_entries(self):
        now = datetime(2026, 12, 20, tzinfo=UTC)
        state.save_seen({
            "recent": (now - timedelta(days=1)).isoformat(),
            "old": (now - timedelta(days=20)).isoformat(),
        }, now, 14)
        self.assertEqual(list(json.loads(Path(state.SEEN_FILE).read_text())), ["recent"])

    def test_outage_opens_once_then_extends_then_closes(self):
        st = state.default_state()
        t0 = datetime(2026, 11, 7, 11, tzinfo=UTC)
        self.assertTrue(state.open_or_extend_outage(st, t0, "crédits LLM épuisés"))
        self.assertFalse(state.open_or_extend_outage(st, t0 + timedelta(hours=6), "autre"))
        self.assertEqual(st["outage"]["started_at"], t0.isoformat())
        self.assertEqual(st["outage"]["cause"], "crédits LLM épuisés")
        self.assertEqual(st["outage"]["last_cause"], "autre")
        self.assertEqual(st["outage"]["runs_failed"], 2)
        closed = state.close_outage(st)
        self.assertEqual(closed["runs_failed"], 2)
        self.assertIsNone(st["outage"])
        self.assertIsNone(state.close_outage(st))


class DailySlotTests(unittest.TestCase):
    """FR-034 : un seul digest planifié par jour, compté de 6 h à 6 h à Paris."""

    def test_day_runs_from_6am_to_6am_in_paris(self):
        def utc(*args):
            return datetime(*args, tzinfo=timezone.utc)

        done = utc(2026, 12, 30, 5, 17)  # 6 h 17 à Paris, heure d'hiver
        self.assertTrue(state.already_ran_today(utc(2026, 12, 30, 9, 17), done))
        self.assertTrue(state.already_ran_today(utc(2026, 12, 31, 4, 59), done))   # 5 h 59 : encore la veille
        self.assertFalse(state.already_ran_today(utc(2026, 12, 31, 5, 17), done))
        self.assertFalse(state.already_ran_today(utc(2026, 7, 2, 4, 17), utc(2026, 7, 2, 3, 59)))  # été : 6 h 17 et 5 h 59
        self.assertFalse(state.already_ran_today(done, None))

    def test_only_a_scheduled_slot_is_skipped(self):
        import digest
        from outcome import Run

        now = datetime.now(timezone.utc)
        for event, last, runs in (("schedule", now, 0), ("schedule", now - timedelta(days=1), 1),
                                  ("workflow_dispatch", now, 1)):
            with self.subTest(event=event, last=last), Workspace([]), \
                    mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": event}), \
                    mock.patch.object(digest, "run_pipeline", return_value=Run(started_at=now, outcome="publie")) as run:
                state.save_last_success(last)
                self.assertEqual(digest.main(), 0)
                self.assertEqual(run.call_count, runs)


if __name__ == "__main__":
    unittest.main()


class PendingTransitionTests(unittest.TestCase):
    NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
    ARTICLE = {"hash": "abc123", "title": "T", "link": "https://x", "summary": "s",
               "source": "S", "category": "C", "published": "", "published_at": ""}

    def test_three_technical_failures_lead_to_abandon(self):
        pending = {}
        results = [state.record_failure(pending, dict(self.ARTICLE), "evaluation_en_echec",
                                        self.NOW + timedelta(hours=i), 3) for i in range(3)]
        self.assertEqual(results, ["deferred", "deferred", "abandoned"])
        self.assertEqual(pending, {})

    def test_first_deferral_date_is_kept_and_reason_change_resets_attempts(self):
        pending = {}
        state.record_failure(pending, dict(self.ARTICLE), "evaluation_en_echec", self.NOW, 3)
        state.record_failure(pending, dict(self.ARTICLE), "evaluation_en_echec", self.NOW + timedelta(hours=6), 3)
        evaluated = dict(self.ARTICLE, score=4, decision="read_later", raison="r", score_phase1=4)
        state.record_failure(pending, evaluated, "synthese_en_echec", self.NOW + timedelta(hours=12), 3,
                             with_evaluation=True)
        entry = pending["abc123"]
        self.assertEqual(entry["first_deferred_at"], self.NOW.isoformat())
        self.assertEqual(entry["attempts"], 1)
        self.assertEqual(entry["evaluation"]["score"], 4)
        to_score, to_synth = state.pending_articles(pending)
        self.assertEqual((len(to_score), len(to_synth)), (0, 1))
        self.assertEqual(to_synth[0]["score"], 4)

    def test_failure_during_failed_run_does_not_count(self):
        from fakes import FakeAPIError, FakeHTTP, FakeLLM, Workspace, articles_feed
        import digest
        sources = [("Cyber", "A", "https://a.example/rss"), ("Cyber", "B", "https://b.example/rss")]
        with Workspace(sources) as ws:
            http = FakeHTTP({"https://a.example/rss": articles_feed("a", 3, self.NOW),
                             "https://b.example/rss": articles_feed("b", 3, self.NOW)})
            one = lambda k, p: FakeAPIError(500) if k == "scoring" and "a article 0" in p else None
            digest.run_pipeline(self.NOW, digest.Deps(http_get=http, llm_call=FakeLLM(score=2, error_for=one)))
            self.assertEqual(next(iter(ws.json("pending.json").values()))["attempts"], 1)
            for i in range(1, 4):
                t = self.NOW + timedelta(hours=6 * i)
                digest.run_pipeline(t, digest.Deps(http_get=http,
                                                   llm_call=FakeLLM(error_for=lambda k, p: FakeAPIError(402))))
            self.assertEqual(next(iter(ws.json("pending.json").values()))["attempts"], 1)


class BudgetDeferralTests(unittest.TestCase):
    NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
    ARTICLE = {"hash": "h1", "title": "T", "link": "https://x", "summary": "s",
               "source": "S", "category": "C", "published": "", "published_at": ""}

    def test_budget_deferral_expires_after_72h_only(self):
        pending = {}
        self.assertTrue(state.defer_for_budget(pending, dict(self.ARTICLE), self.NOW))
        self.assertFalse(state.defer_for_budget(pending, dict(self.ARTICLE), self.NOW + timedelta(hours=6)))
        self.assertEqual(state.expire_budget_deferrals(pending, self.NOW + timedelta(hours=72), 72), [])
        expired = state.expire_budget_deferrals(pending, self.NOW + timedelta(hours=73), 72)
        self.assertEqual([a["hash"] for a in expired], ["h1"])
        self.assertEqual(pending, {})

    def test_technical_failures_are_not_expired_by_age(self):
        pending = {}
        state.record_failure(pending, dict(self.ARTICLE), "evaluation_en_echec", self.NOW, 3)
        self.assertEqual(state.expire_budget_deferrals(pending, self.NOW + timedelta(days=10), 72), [])

    def test_deferral_clock_does_not_start_in_a_failed_run(self):
        from fakes import FakeAPIError, FakeHTTP, FakeLLM, Workspace, articles_feed
        import digest
        sources = [("Cyber", f"F{i}", f"https://s{i}.example/rss") for i in range(5)]
        with Workspace(sources) as ws:
            http = FakeHTTP({url: articles_feed(f"s{i}", 50, self.NOW) for i, (_, _, url) in enumerate(sources)})
            run = digest.run_pipeline(self.NOW, digest.Deps(
                http_get=http, llm_call=FakeLLM(error_for=lambda k, p: FakeAPIError(402))))
            self.assertEqual(run.outcome, "echec")
            self.assertFalse(ws.exists("pending.json"))
            later = self.NOW + timedelta(hours=10)
            digest.run_pipeline(later, digest.Deps(http_get=http, llm_call=FakeLLM(score=2)))
            dates = {e["first_deferred_at"] for e in ws.json("pending.json").values()}
            self.assertEqual(dates, {later.isoformat()})
