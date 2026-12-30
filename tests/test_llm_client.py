import unittest
from types import SimpleNamespace

from openai.types.chat import ChatCompletion

import llm_client
from fakes import FakeAPIError, FakeTimeout
from llm_client import (
    LLMBudget, LLMBudgetExhausted, LLMError, LLMFatalError, LLMInvalidResponse, LLMTransientError,
)

MODEL = "openrouter/test/model"


class Scripted:
    def __init__(self, *items):
        self.items = list(items)
        self.calls = 0

    def __call__(self, model, prompt, max_tokens):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, tuple) else (item, 0.0)


class LLMClientTests(unittest.TestCase):
    def setUp(self):
        self._sleep = llm_client._sleep
        self.sleeps = []
        llm_client._sleep = self.sleeps.append
        llm_client.configure(transient_retries=2)

    def tearDown(self):
        llm_client._sleep = self._sleep

    def test_insufficient_credits_is_fatal_after_one_call_and_blocks_budget(self):
        call = Scripted(FakeAPIError(402, "Insufficient credits"))
        budget = LLMBudget(max_retries=20)
        with self.assertRaises(LLMFatalError) as ctx:
            llm_client.complete(MODEL, "p", 10, budget=budget, call=call)
        self.assertEqual(ctx.exception.cause, "crédits LLM épuisés")
        self.assertEqual(call.calls, 1)
        with self.assertRaises(LLMFatalError):
            llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted("ok"))
        self.assertEqual(budget.attempts, 1)

    def test_auth_errors_are_fatal(self):
        for status in (401, 403):
            with self.assertRaises(LLMFatalError):
                llm_client.complete(MODEL, "p", 10, call=Scripted(FakeAPIError(status)))

    def test_transient_errors_retry_at_most_twice(self):
        call = Scripted(FakeAPIError(429), FakeAPIError(502), FakeAPIError(503))
        budget = LLMBudget(max_retries=20)
        with self.assertRaises(LLMTransientError):
            llm_client.complete(MODEL, "p", 10, budget=budget, call=call)
        self.assertEqual(call.calls, 3)
        self.assertEqual(budget.retries, 2)
        self.assertEqual(self.sleeps, [2, 8])

    def test_transient_error_then_success(self):
        call = Scripted(FakeTimeout("lent"), "  réponse  ")
        self.assertEqual(llm_client.complete(MODEL, "p", 10, call=call, budget=LLMBudget(max_retries=5)), "réponse")
        self.assertEqual(call.calls, 2)

    def test_run_retry_budget_is_shared(self):
        budget = LLMBudget(max_retries=1)
        with self.assertRaises(LLMTransientError):
            llm_client.complete(MODEL, "p", 10, budget=budget,
                                call=Scripted(FakeAPIError(500), FakeAPIError(500)))
        call = Scripted(FakeAPIError(500))
        with self.assertRaises(LLMTransientError):
            llm_client.complete(MODEL, "p", 10, budget=budget, call=call)
        self.assertEqual(call.calls, 1)

    def test_empty_response_is_invalid_without_retry(self):
        call = Scripted("   ")
        with self.assertRaises(LLMInvalidResponse):
            llm_client.complete(MODEL, "p", 10, call=call, budget=LLMBudget(max_retries=5))
        self.assertEqual(call.calls, 1)

    def test_other_errors_are_not_retried(self):
        call = Scripted(FakeAPIError(400, "context too long"))
        with self.assertRaises(LLMError) as ctx:
            llm_client.complete(MODEL, "p", 10, call=call, budget=LLMBudget(max_retries=5))
        self.assertNotIsInstance(ctx.exception, (LLMFatalError, LLMTransientError))
        self.assertEqual(call.calls, 1)

    def test_call_budget(self):
        budget = LLMBudget(max_calls=1)
        llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted("ok"))
        with self.assertRaises(LLMBudgetExhausted):
            llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted("ok"))

    def test_cost_covers_every_billed_call(self):
        budget = LLMBudget(max_retries=5)
        llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted(FakeAPIError(503), ("ok", 0.01)))
        with self.assertRaises(LLMInvalidResponse):  # vide, mais facturée
            llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted(("", 0.02)))
        self.assertAlmostEqual(budget.cost, 0.03)
        self.assertEqual(budget.unpriced, 0)

        # Prix absent, puis délai dépassé (facturation inconnue).
        llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted(("ok", None)))
        llm_client.complete(MODEL, "p", 10, budget=budget, call=Scripted(FakeTimeout("lent"), ("ok", 0.01)))
        self.assertAlmostEqual(budget.cost, 0.04)
        self.assertEqual(budget.unpriced, 2)

    def test_openrouter_cost_is_read_from_usage(self):
        def reply(**extra):
            return ChatCompletion.model_validate({
                "id": "x", "object": "chat.completion", "created": 0, "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "ok"}}], **extra})

        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "cost": 0.0012}
        saved = llm_client._openrouter_client
        try:
            for resp, expected in ((reply(usage=usage), 0.0012), (reply(), None)):
                llm_client._openrouter_client = SimpleNamespace(chat=SimpleNamespace(
                    completions=SimpleNamespace(create=lambda **kw: resp)))
                self.assertEqual(llm_client.call_provider(MODEL, "p", 10), ("ok", expected))
        finally:
            llm_client._openrouter_client = saved

    def test_unknown_provider_prefix_is_fatal(self):
        with self.assertRaises(LLMFatalError):
            llm_client.complete("mistral/x", "p", 10, call=Scripted("ok"))


if __name__ == "__main__":
    unittest.main()


class ModelConfigurationTests(unittest.TestCase):
    """FR-033 / SC-008 : changer de modèle ne demande que la configuration."""

    def test_models_are_switched_by_configuration_only(self):
        from datetime import datetime, timezone
        import digest
        from fakes import FakeHTTP, FakeLLM, Workspace, articles_feed

        now = datetime(2026, 12, 20, 11, tzinfo=timezone.utc)
        for filtering, synthesis in (("anthropic/claude-haiku-x", "anthropic/claude-sonnet-x"),
                                     ("openrouter/vendor/small", "openrouter/vendor/large")):
            with self.subTest(filtering=filtering), Workspace([("Cyber", "A", "https://a.example/rss")]) as ws:
                seen_models = []

                class Recorder(FakeLLM):
                    def __call__(self, model, prompt, max_tokens):
                        seen_models.append((self.kind(prompt), model))
                        return super().__call__(model, prompt, max_tokens)

                saved = digest.FILTERING_MODEL, digest.SYNTHESIS_MODEL
                digest.FILTERING_MODEL, digest.SYNTHESIS_MODEL = filtering, synthesis
                try:
                    run = digest.run_pipeline(now, digest.Deps(
                        http_get=FakeHTTP({"https://a.example/rss": articles_feed("a", 2, now)}),
                        llm_call=Recorder(score=4)))
                finally:
                    digest.FILTERING_MODEL, digest.SYNTHESIS_MODEL = saved
                self.assertEqual(run.outcome, "publie")
                self.assertEqual({m for k, m in seen_models if k != "synthese"}, {filtering})
                self.assertEqual({m for k, m in seen_models if k == "synthese"}, {synthesis})
                self.assertIn(filtering.rsplit("/", 1)[-1], ws.read("logs/audit-summary.md"))
