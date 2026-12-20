"""Canonical provider identities. Never infer a route from a model-name substring."""

PAID_MODEL = "prime-intellect/intellect-4"
FREE_MODEL = PAID_MODEL + ":free"


def is_intellect4(provider: str, model: str) -> bool:
    return provider == "openrouter" and model in {FREE_MODEL, PAID_MODEL}
