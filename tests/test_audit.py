import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import audit

UTC = timezone.utc

OLD_SUMMARY = """# Synthèse pipeline — 30 derniers jours

| Date UTC | Filtrage | Synthèse | Trouvés | RN | RL | Skim | Arch | Dédup | Err | Retenue% |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| {old} | dsv4-flash | dsv4-pro | 41 | 0 | 0 | 0 | 41 | 0 | [41](audit-errors.md) | 0% |
| {recent} | dsv4-flash | dsv4-pro | 10 | 1 | 2 | 3 | 4 | 0 | 0 | 60% |
"""


class AuditTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        audit.reset()
        self.now = datetime.now(UTC)
        self.old = (self.now - timedelta(days=45)).strftime("%Y-%m-%d %H:%M UTC")
        self.recent = (self.now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M UTC")

    def tearDown(self):
        audit.reset()
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def metrics(self, **kw):
        base = {"filtering_model": "openrouter/deepseek/deepseek-v4-flash",
                "synthesis_model": "openrouter/deepseek/deepseek-v4-pro",
                "outcome": "degrade", "trouves": 5, "read_now": 1, "read_later": 1, "skim": 0,
                "archive": 3, "doublons": 0, "sources_ko": 1, "reportes": 2, "abandonnes": 1, "echecs": 3}
        base.update(kw)
        return base

    def test_old_rows_are_purged_and_old_header_is_migrated(self):
        Path("logs").mkdir()
        audit.SUMMARY_FILE.write_text(OLD_SUMMARY.format(old=self.old, recent=self.recent), encoding="utf-8")
        audit.ERRORS_FILE.write_text(
            audit._errors_header()
            + f"| {self.old} | scoring | x | ancienne erreur |\n"
            + f"| {self.recent} | scoring | y | erreur récente |\n",
            encoding="utf-8",
        )
        audit.log_run(self.now, [], self.metrics())

        summary = audit.SUMMARY_FILE.read_text(encoding="utf-8")
        self.assertNotIn(self.old, summary)
        self.assertIn(audit.SUMMARY_TABLE_HEADER.strip(), summary)
        rows = [l for l in summary.splitlines() if l.startswith("| 20")]
        self.assertEqual(len(rows), 2)
        migrated = audit._split_row(rows[0])
        self.assertEqual(len(migrated), len(audit.SUMMARY_COLUMNS))
        self.assertEqual(migrated[audit.SUMMARY_COLUMNS.index("Résultat")], "—")
        self.assertEqual(migrated[audit.SUMMARY_COLUMNS.index("Trouvés")], "10")
        self.assertEqual(migrated[audit.SUMMARY_COLUMNS.index("Coût")], "—")
        current = dict(zip(audit.SUMMARY_COLUMNS, audit._split_row(rows[1])))
        self.assertEqual((current["Résultat"], current["Reportés"], current["Abandonnés"], current["Échecs"]),
                         ("degrade", "2", "1", "3"))

        errors = audit.ERRORS_FILE.read_text(encoding="utf-8")
        self.assertNotIn("ancienne erreur", errors)
        self.assertIn("erreur récente", errors)

    def test_details_include_deferred_and_abandoned_articles(self):
        scored = [{"score_phase1": 4, "decision": "read_later", "tag": "cyber_vuln", "title": "Évalué",
                   "link": "https://a/1", "source": "S", "raison": "r"}]
        others = [{"status": "reporté", "title": "Reporté", "link": "https://a/2", "source": "S",
                   "motif": "plafond"},
                  {"status": "abandonné", "title": "Abandonné", "link": "https://a/3", "source": "S",
                   "motif": "échec technique répété"}]
        audit.log_run(self.now, scored, self.metrics(), others)
        details = audit.DETAILS_FILE.read_text(encoding="utf-8")
        self.assertIn("Évalué", details)
        self.assertIn("| — | reporté |", details)
        self.assertIn("plafond", details)
        self.assertIn("| — | abandonné |", details)

    def test_secrets_are_masked(self):
        audit.record_error("scoring", "x", RuntimeError("Bad key sk-or-v1-abcdef0123456789abcdef used"))
        audit.record_message("fetch", "y", "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret")
        messages = " ".join(e["message"] for e in audit._errors)
        self.assertNotIn("abcdef0123456789", messages)
        self.assertNotIn("eyJhbGci", messages)
        self.assertIn("sk-***", messages)
        self.assertIn("Bearer ***", messages)


if __name__ == "__main__":
    unittest.main()
