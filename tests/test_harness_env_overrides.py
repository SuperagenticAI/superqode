from superqode.harness.backends.runtime import _env_flag, _env_positive_int


def test_harbor_env_overrides(monkeypatch):
    monkeypatch.delenv("SUPERQODE_MAX_OUTPUT_TOKENS", raising=False)
    monkeypatch.setenv("HLB_MAX_OUTPUT_TOKENS", "16384")
    monkeypatch.setenv("SUPERQODE_CONTEXT_WINDOW", "131072")
    monkeypatch.setenv("SUPERQODE_ENABLE_SUMMARIZATION", "true")
    assert _env_positive_int("SUPERQODE_MAX_OUTPUT_TOKENS", "HLB_MAX_OUTPUT_TOKENS") == 16384
    assert _env_positive_int("SUPERQODE_CONTEXT_WINDOW") == 131072
    assert _env_flag("SUPERQODE_ENABLE_SUMMARIZATION") is True


def test_harbor_env_ignores_invalid(monkeypatch):
    monkeypatch.setenv("SUPERQODE_CONTEXT_WINDOW", "abc")
    monkeypatch.setenv("SUPERQODE_MAX_OUTPUT_TOKENS", "-5")
    assert _env_positive_int("SUPERQODE_CONTEXT_WINDOW") is None
    assert _env_positive_int("SUPERQODE_MAX_OUTPUT_TOKENS") is None
