"""Mini-abstraction LLM : route les appels vers Anthropic ou OpenRouter.

Le nom de modèle porte le provider en préfixe :
- "anthropic/<model>"   → SDK Anthropic natif (lit ANTHROPIC_API_KEY)
- "openrouter/<model>"  → SDK OpenAI pointé sur OpenRouter (lit OPENROUTER_API_KEY)

Exemple de configuration dans digest.py :
    FILTERING_MODEL = "anthropic/claude-haiku-4-5-20251001"
    SYNTHESIS_MODEL = "openrouter/openai/gpt-5"

Point d'entrée unique : `complete(model, prompt, max_tokens, budget=None)`.

Gestion des erreurs (constitution III et IV, research R3) :
- les SDK ne réessaient jamais seuls (`max_retries=0`) : toute tentative passe
  par ce module et est comptée dans le budget du run ;
- erreur **fatale** (crédits épuisés, clé refusée, modèle inconnu, configuration
  invalide) → `LLMFatalError`, et le budget refuse ensuite tout nouvel appel ;
- erreur **passagère** (429, 5xx, délai, réseau) → nouvelles tentatives bornées,
  puis `LLMTransientError` ;
- réponse **vide** → `LLMInvalidResponse`, sans nouvelle tentative.
"""

from __future__ import annotations

import os
import time
from typing import Callable

from anthropic import Anthropic
from openai import OpenAI

# Température fixée à 0 (décodage glouton) sur tous les appels : le pipeline est
# un filtre/classifieur, on veut qu'un même article reçoive toujours le même
# score/décision, des logs d'audit interprétables, et de pouvoir attribuer toute
# variation d'output à une modif de prompt (et non au hasard d'échantillonnage).
# NB : déterminisme quasi-total mais pas garanti à 100 % — modèles MoE (routage
# dépendant du batch serveur) et routage hardware côté OpenRouter peuvent laisser
# un résiduel sur les cas-limites.
TEMPERATURE = 0

# Valeurs par défaut, surchargées par configure() depuis digest.py.
TIMEOUT_SECONDS = 60
TRANSIENT_RETRIES = 2
BACKOFF_SECONDS = (2, 8)

PROVIDERS = ("anthropic/", "openrouter/")

# Fonction d'attente injectable (les tests la remplacent pour ne pas dormir).
_sleep: Callable[[float], None] = time.sleep

_anthropic_client: Anthropic | None = None
_openrouter_client: OpenAI | None = None


# ---- Erreurs -----------------------------------------------------------------

class LLMError(Exception):
    """Échec d'un appel LLM. `cause` est un message lisible pour les journaux."""

    def __init__(self, cause: str):
        super().__init__(cause)
        self.cause = cause


class LLMFatalError(LLMError):
    """Erreur qui condamne tous les appels suivants du run."""


class LLMTransientError(LLMError):
    """Erreur passagère persistante après les nouvelles tentatives autorisées."""


class LLMInvalidResponse(LLMError):
    """Réponse inexploitable (vide, JSON illisible, champ hors contrat)."""


class LLMBudgetExhausted(LLMError):
    """Le budget d'appels du run est épuisé."""


# ---- Budget ------------------------------------------------------------------

class LLMBudget:
    """Compte les tentatives et le coût d'un run, et bloque après une erreur fatale.

    Args:
        max_calls: nombre maximal de premières tentatives (None = illimité).
        max_retries: nombre maximal de nouvelles tentatives sur tout le run.
    """

    def __init__(self, max_calls: int | None = None, max_retries: int = 0):
        self.max_calls = max_calls
        self.max_retries = max_retries
        self.calls = 0
        self.retries = 0
        self.cost = 0.0      # dollars déclarés facturés par le fournisseur
        self.unpriced = 0    # appels sans prix déclaré : le total est alors partiel
        self.fatal: LLMFatalError | None = None

    @property
    def attempts(self) -> int:
        return self.calls + self.retries

    def start_call(self) -> None:
        if self.fatal is not None:
            raise self.fatal
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise LLMBudgetExhausted("budget d'appels LLM du run épuisé")
        self.calls += 1

    def can_retry(self) -> bool:
        return self.fatal is None and self.retries < self.max_retries

    def start_retry(self) -> None:
        self.retries += 1

    def add_cost(self, cost: float | None) -> None:
        if isinstance(cost, (int, float)):
            self.cost += cost
        else:
            self.unpriced += 1


def configure(*, timeout_seconds: float | None = None, transient_retries: int | None = None) -> None:
    """Applique la configuration de digest.py. À appeler avant le premier appel."""
    global TIMEOUT_SECONDS, TRANSIENT_RETRIES
    if timeout_seconds is not None:
        TIMEOUT_SECONDS = timeout_seconds
    if transient_retries is not None:
        TRANSIENT_RETRIES = transient_retries


# ---- Classement des erreurs --------------------------------------------------

def classify_error(exc: Exception) -> tuple[str, str]:
    """Retourne (catégorie, cause lisible). Catégories : fatal, transient, other."""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    if status == 402:
        return "fatal", "crédits LLM épuisés"
    if status in (401, 403):
        return "fatal", "clé API LLM refusée"
    if status == 404:
        return "fatal", "modèle LLM inconnu ou indisponible"
    if status in (408, 409, 429) or (isinstance(status, int) and status >= 500):
        return "transient", f"erreur passagère du fournisseur LLM (HTTP {status})"
    if "Timeout" in name:
        return "transient", "délai dépassé côté fournisseur LLM"
    if "Connection" in name:
        return "transient", "erreur réseau vers le fournisseur LLM"
    if isinstance(status, int):
        return "other", f"requête refusée par le fournisseur LLM (HTTP {status})"
    return "other", f"{name}: {str(exc)[:120]}"


# ---- Fournisseurs ------------------------------------------------------------

def _anthropic() -> Anthropic:
    global _anthropic_client
    if _anthropic_client is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise LLMFatalError("ANTHROPIC_API_KEY non défini")
        _anthropic_client = Anthropic(max_retries=0, timeout=TIMEOUT_SECONDS)
    return _anthropic_client


def _openrouter() -> OpenAI:
    global _openrouter_client
    if _openrouter_client is None:
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise LLMFatalError("OPENROUTER_API_KEY non défini")
        _openrouter_client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            max_retries=0,
            timeout=TIMEOUT_SECONDS,
        )
    return _openrouter_client


def check_model(model: str) -> None:
    """Lève LLMFatalError si le modèle ne porte pas un préfixe pris en charge."""
    if not model.startswith(PROVIDERS):
        raise LLMFatalError(
            f"modèle '{model}' sans préfixe pris en charge ({', '.join(PROVIDERS)})"
        )


def call_provider(model: str, prompt: str, max_tokens: int) -> tuple[str, float | None]:
    """Un seul appel au fournisseur, sans nouvelle tentative.

    Renvoie le texte brut et le prix facturé en dollars, None s'il n'est pas déclaré.
    """
    check_model(model)
    if model.startswith("anthropic/"):
        resp = _anthropic().messages.create(
            model=model.removeprefix("anthropic/"),
            max_tokens=max_tokens,
            temperature=TEMPERATURE,
            messages=[{"role": "user", "content": prompt}],
        )
        blocks = resp.content or []
        # L'API Anthropic ne déclare pas de prix, seulement des tokens.
        return (getattr(blocks[0], "text", "") if blocks else "") or "", None

    # Côté OpenRouter, le `model` porte déjà son propre slug "<vendeur>/<nom>".
    resp = _openrouter().chat.completions.create(
        model=model.removeprefix("openrouter/"),
        max_tokens=max_tokens,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    # `choices` peut être None/vide (réponse d'erreur ou de refus d'OpenRouter)
    # et message.content peut être None : le caller reçoit "" → réponse invalide.
    choices = resp.choices or []
    text = choices[0].message.content if choices else ""
    # `cost` est une extension d'OpenRouter, absente des types du SDK OpenAI.
    return text or "", getattr(resp.usage, "cost", None)


# ---- Point d'entrée ----------------------------------------------------------

def complete(
    model: str,
    prompt: str,
    max_tokens: int,
    budget: LLMBudget | None = None,
    call: Callable[[str, str, int], tuple[str, float | None]] | None = None,
) -> str:
    """Appelle le LLM désigné par `model` et retourne le texte de la réponse.

    Args:
        model: nom au format "<provider>/<modèle>".
        prompt: contenu utilisateur unique (un seul message role=user).
        max_tokens: cap sur la sortie du modèle.
        budget: budget du run ; un budget illimité sans nouvelle tentative si absent.
        call: fonction d'appel du fournisseur (injectée par les tests).

    Raises:
        LLMFatalError, LLMTransientError, LLMInvalidResponse, LLMBudgetExhausted, LLMError.
    """
    budget = budget if budget is not None else LLMBudget()
    call = call or call_provider
    try:
        check_model(model)
    except LLMFatalError as e:
        budget.fatal = e
        raise

    budget.start_call()
    attempt = 0
    while True:
        try:
            text, cost = call(model, prompt, max_tokens)
        except LLMFatalError as e:
            budget.fatal = e
            raise
        except LLMError:
            raise
        except Exception as exc:
            # Sans statut HTTP (délai, coupure), l'appel a pu être facturé sans qu'on le sache.
            if getattr(exc, "status_code", None) is None:
                budget.add_cost(None)
            kind, cause = classify_error(exc)
            if kind == "fatal":
                budget.fatal = LLMFatalError(cause)
                raise budget.fatal from exc
            if kind == "transient":
                if attempt < TRANSIENT_RETRIES and budget.can_retry():
                    _sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)])
                    budget.start_retry()
                    attempt += 1
                    continue
                raise LLMTransientError(cause) from exc
            raise LLMError(cause) from exc

        budget.add_cost(cost)  # avant le contrôle : une réponse vide est facturée
        text = (text or "").strip()
        if not text:
            raise LLMInvalidResponse("réponse vide du LLM")
        return text
