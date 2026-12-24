"""The client address that rate limits are keyed by, also behind a host's proxy.

A client can put anything in X-Forwarded-For, so only the entries the host's own proxies
added are believed. Each proxy appends the address it received the request from, so with
TRUSTED_PROXY_HOPS proxies in front of the app the real client is that many entries from
the right; whatever a client wrote further left is ignored. With 0 hops (the default) the
headers are never read and the TCP peer is the client. CLIENT_IP_HEADER names a header the
host itself sets and overwrites (such as Fly-Client-IP); set it only on such a host.
Nothing about a request is kept but the address, and only by the rate limiters.
"""
import ipaddress

from starlette.requests import Request

from backend import config

UNKNOWN = "unknown"


def _valid(value: str) -> str | None:
    value = value.strip()
    if value.startswith("[") and "]" in value:  # [v6]:port
        value = value[1:value.index("]")]
    elif value.count(":") == 1:  # v4:port
        value = value.split(":")[0]
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


FORWARDING_HEADERS = ("cf-connecting-ip", "true-client-ip", "x-real-ip", "forwarded")


def forwarded_chain(request: Request) -> list[str]:
    """Every X-Forwarded-For entry, oldest first, from all such headers in order."""
    return [part.strip() for value in request.headers.getlist("x-forwarded-for") for part in value.split(",")]


def explain(request: Request) -> dict:
    """How the app sees this request: only the caller's own addresses (for GET /api/client-ip)."""
    return {
        "client_ip": client_ip(request),
        "peer": request.client.host if request.client else UNKNOWN,
        "x_forwarded_for": forwarded_chain(request),
        "other_headers": {h: request.headers[h] for h in FORWARDING_HEADERS if h in request.headers},
        "trusted_proxy_hops": config.TRUSTED_PROXY_HOPS,
        "client_ip_header": config.CLIENT_IP_HEADER,
    }


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else UNKNOWN
    if config.CLIENT_IP_HEADER:
        named = _valid(request.headers.get(config.CLIENT_IP_HEADER, ""))
        return named or peer
    hops = config.TRUSTED_PROXY_HOPS
    if hops <= 0:
        return peer
    # Every X-Forwarded-For header, in order, as one list (a proxy may add a header or append).
    chain = forwarded_chain(request)
    if len(chain) < hops:
        return peer  # not sent through all the proxies: the peer is the nearest thing to the truth
    return _valid(chain[-hops]) or peer
