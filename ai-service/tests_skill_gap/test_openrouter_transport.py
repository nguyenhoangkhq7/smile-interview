import socket
from unittest.mock import Mock

import anyio
import dspy
import httpx
import pytest

from app.openrouter_transport import dspy_openrouter_client, openrouter_async_http_client


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def test_dspy_dispatches_to_openrouter_with_ipv4(monkeypatch):
    connect = Mock(side_effect=OSError("test connection stopped"))
    monkeypatch.setattr(socket, "create_connection", connect)
    lm = dspy.LM(
        "openrouter/deepseek/deepseek-v4.1-flash-1017",
        api_key="test-key",
        api_base=OPENROUTER_BASE_URL,
        client=dspy_openrouter_client(OPENROUTER_BASE_URL),
        cache=False,
        num_retries=0,
    )

    with pytest.raises(dspy.LMError):
        lm("Transport test")

    assert connect.call_count == 1
    assert connect.call_args.args[0] == ("openrouter.ai", 443)
    assert connect.call_args.kwargs["source_address"] == ("0.0.0.0", 0)


@pytest.mark.parametrize(("host", "source"), [("openrouter.ai", "0.0.0.0"), ("provider.example", None)])
def test_async_ipv4_binding_is_scoped_to_openrouter(monkeypatch, host, source):
    monkeypatch.setenv("NO_PROXY", "*")
    connections = []

    async def connect(remote_host, remote_port, *, local_host=None):
        connections.append((remote_host, remote_port, local_host))
        raise OSError("test connection stopped")

    async def request():
        base_url = f"https://{host}/api/v1"
        async with openrouter_async_http_client(base_url, 5.0, httpx.Limits()) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get(f"{base_url}/models")

    monkeypatch.setattr(anyio, "connect_tcp", connect)
    anyio.run(request)

    assert connections == [(host, 443, source)]
