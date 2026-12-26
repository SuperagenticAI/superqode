import io
from urllib.error import HTTPError

import pytest

from superqode.providers.local import lmstudio


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("host", "model_url"),
    [
        ("http://localhost:1234", "http://localhost:1234/v1/models"),
        ("http://localhost:1234/v1", "http://localhost:1234/v1/models"),
        ("http://localhost:1234/engine/v1/", "http://localhost:1234/engine/v1/models"),
    ],
)
async def test_lmstudio_discovers_models_from_root_and_versioned_hosts(
    monkeypatch, host, model_url
):
    monkeypatch.setenv("LMSTUDIO_HOST", host)
    calls = []

    def fake_urlopen(request, *, timeout):
        calls.append((request.get_method(), request.full_url))
        if request.full_url != model_url:
            raise HTTPError(request.full_url, 404, "not found", None, None)
        return io.BytesIO(b'{"data":[{"id":"qwen-coder"}]}')

    monkeypatch.setattr(lmstudio, "urlopen", fake_urlopen)

    client = await lmstudio.get_lmstudio_client()
    assert calls == [("GET", model_url)]
    assert client is not None
    assert [model.id for model in await client.list_models()] == ["qwen-coder"]
    assert calls == [("GET", model_url)] * 2
