"""The address rate limits key on: forged X-Forwarded-For entries are never believed."""
import pytest
from starlette.requests import Request

from backend import config
from backend.clientip import client_ip


def request(peer: str = "10.0.0.9", **headers: str | list[str]) -> Request:
    raw = []
    for name, value in headers.items():
        for v in value if isinstance(value, list) else [value]:
            raw.append((name.replace("_", "-").lower().encode(), v.encode()))
    return Request({"type": "http", "headers": raw, "client": (peer, 5000)})


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 0)
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "")


def test_with_no_proxy_the_headers_are_ignored():
    assert client_ip(request(x_forwarded_for="1.2.3.4")) == "10.0.0.9"


def test_behind_one_proxy_the_entry_it_added_is_the_client(monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 1)
    assert client_ip(request(x_forwarded_for="203.0.113.7")) == "203.0.113.7"
    # A client that sends its own header only adds entries on the left, which are ignored.
    assert client_ip(request(x_forwarded_for="6.6.6.6, 203.0.113.7")) == "203.0.113.7"
    assert client_ip(request(x_forwarded_for=["6.6.6.6", "203.0.113.7"])) == "203.0.113.7"


def test_behind_two_proxies_the_second_entry_from_the_right(monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 2)
    assert client_ip(request(x_forwarded_for="6.6.6.6, 203.0.113.7, 10.1.1.1")) == "203.0.113.7"


def test_a_short_or_garbled_chain_falls_back_to_the_peer(monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 2)
    assert client_ip(request(x_forwarded_for="203.0.113.7")) == "10.0.0.9"
    assert client_ip(request()) == "10.0.0.9"
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 1)
    assert client_ip(request(x_forwarded_for="not-an-ip")) == "10.0.0.9"


def test_addresses_are_normalised(monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 1)
    assert client_ip(request(x_forwarded_for="203.0.113.7:4431")) == "203.0.113.7"
    assert client_ip(request(x_forwarded_for="[2001:DB8::1]:443")) == "2001:db8::1"
    assert client_ip(request(x_forwarded_for="2001:db8::1")) == "2001:db8::1"


def test_a_header_the_host_sets_wins_when_named(monkeypatch):
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "Fly-Client-IP")
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 1)
    assert client_ip(request(fly_client_ip="198.51.100.4", x_forwarded_for="6.6.6.6")) == "198.51.100.4"
    assert client_ip(request(x_forwarded_for="6.6.6.6")) == "10.0.0.9"  # missing: the peer, never XFF


def test_the_check_endpoint_is_off_unless_asked_for(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main

    monkeypatch.setattr(config, "CLIENT_IP_CHECK", False)
    assert TestClient(main.create_app()).get("/api/client-ip").status_code == 404


def test_the_check_endpoint_shows_the_callers_own_chain_and_the_address_used(monkeypatch, caplog):
    from fastapi.testclient import TestClient

    from backend import main

    monkeypatch.setattr(config, "CLIENT_IP_CHECK", True)
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 1)
    caplog.set_level("DEBUG")
    r = TestClient(main.create_app()).get("/api/client-ip", headers={
        "X-Forwarded-For": "198.51.100.1, 203.0.113.7", "CF-Connecting-IP": "203.0.113.7"})
    assert r.status_code == 200
    body = r.json()
    assert body["client_ip"] == "203.0.113.7" and body["x_forwarded_for"] == ["198.51.100.1", "203.0.113.7"]
    assert body["other_headers"] == {"cf-connecting-ip": "203.0.113.7"} and body["trusted_proxy_hops"] == 1
    assert "203.0.113.7" not in caplog.text and "198.51.100.1" not in caplog.text
