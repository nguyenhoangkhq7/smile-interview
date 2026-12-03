from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from litellm.llms.custom_httpx.http_handler import HTTPHandler


_OPENROUTER_HOST = "openrouter.ai"
_OPENROUTER_ORIGIN = f"https://{_OPENROUTER_HOST}"
_IPV4_LOCAL_ADDRESS = "0.0.0.0"
_DEFAULT_HTTP_TIMEOUT = httpx.Timeout(60.0, connect=10.0)
_DEFAULT_ASYNC_CLIENT = httpx.AsyncClient


def openrouter_http_client(*, timeout: float | httpx.Timeout = _DEFAULT_HTTP_TIMEOUT) -> httpx.Client:
    # A host-specific mount keeps the TLS hostname and routes OpenRouter directly over IPv4.
    return httpx.Client(
        mounts={_OPENROUTER_ORIGIN: httpx.HTTPTransport(local_address=_IPV4_LOCAL_ADDRESS)},
        follow_redirects=True,
        timeout=timeout,
    )


def openrouter_async_http_client(
    base_url: str,
    timeout: float | httpx.Timeout,
    limits: httpx.Limits,
    *,
    client_cls: type[httpx.AsyncClient] = _DEFAULT_ASYNC_CLIENT,
) -> httpx.AsyncClient:
    mounts = None
    if _uses_openrouter(base_url) and client_cls is _DEFAULT_ASYNC_CLIENT:
        mounts = {
            _OPENROUTER_ORIGIN: httpx.AsyncHTTPTransport(
                local_address=_IPV4_LOCAL_ADDRESS, limits=limits
            )
        }
    return client_cls(mounts=mounts, timeout=timeout, limits=limits, follow_redirects=True)


def dspy_openrouter_client(base_url: str | None) -> HTTPHandler | None:
    if base_url and _uses_openrouter(base_url):
        return _shared_litellm_client()
    return None


def _uses_openrouter(base_url: str) -> bool:
    url = httpx.URL(base_url)
    return url.scheme == "https" and url.host == _OPENROUTER_HOST


@cache
def _shared_litellm_client() -> HTTPHandler:
    from litellm.llms.custom_httpx.http_handler import HTTPHandler

    class PooledHTTPHandler(HTTPHandler):
        def __deepcopy__(self, memo):
            # DSPy copies request options before dispatch. The live connection pool is shared.
            memo[id(self)] = self
            return self

    return PooledHTTPHandler(client=openrouter_http_client())
