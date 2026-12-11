from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.birding_schema.ebird_observation_schema import EbirdObservation
from qbird.core.ebird import (
    EBIRD_API_TOKEN_HEADER,
    EbirdClient,
    EbirdKeyRejectedError,
    EbirdUnexpectedResponseError,
    EbirdUnreachableError,
    parse_ebird_hotspot,
    parse_ebird_observation,
)

CASES_DIR = Path(__file__).resolve().parent / "fixtures" / "birding_schema"


def _load_cases(filename: str) -> list[dict[str, Any]]:
    data = json.loads((CASES_DIR / filename).read_text(encoding="utf-8"))
    return list(data["cases"])


HOTSPOT_CASES = _load_cases("ebird-hotspot.json")
OBSERVATION_CASES = _load_cases("ebird-observation.json")


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _http_error(code: int, url: str = "https://api.ebird.org/v2/test") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, f"HTTP {code}", Message(), io.BytesIO(b""))


@pytest.mark.parametrize("case", HOTSPOT_CASES, ids=[c["id"] for c in HOTSPOT_CASES])
def test_ebird_hotspot_payload_cases(case: dict[str, Any]) -> None:
    if case["valid"]:
        hotspot = parse_ebird_hotspot(case["payload"])
        assert isinstance(hotspot, EbirdHotspot)
        assert hotspot.locId == case["payload"]["locId"]
    else:
        with pytest.raises(EbirdUnexpectedResponseError):
            parse_ebird_hotspot(case["payload"])


@pytest.mark.parametrize("case", OBSERVATION_CASES, ids=[c["id"] for c in OBSERVATION_CASES])
def test_ebird_observation_payload_cases(case: dict[str, Any]) -> None:
    if case["valid"]:
        obs = parse_ebird_observation(case["payload"])
        assert isinstance(obs, EbirdObservation)
        assert obs.subId == case["payload"]["subId"]
    else:
        with pytest.raises(EbirdUnexpectedResponseError):
            parse_ebird_observation(case["payload"])


@pytest.mark.parametrize("bad_key", ["", "   ", "abc\ndef", "key with spaces", "bad\u2603key"])
def test_invalid_api_key_rejected_without_leaking_key(bad_key: str) -> None:
    with pytest.raises(EbirdKeyRejectedError) as exc_info:
        EbirdClient(bad_key)
    if bad_key.strip():
        assert bad_key not in str(exc_info.value)


def test_client_repr_does_not_leak_api_key() -> None:
    api_key = "example-ebird-key-12345"
    client = EbirdClient(api_key)
    assert api_key not in repr(client)


def test_validate_key_sends_ebird_token_header() -> None:
    captured: list[tuple[urllib.request.Request, float]] = []

    def fake_opener(request: urllib.request.Request, *, timeout: float) -> _FakeResponse:
        captured.append((request, timeout))
        return _FakeResponse(b'{"result": "United States"}')

    client = EbirdClient("my-ebird-key", timeout=7.5, opener=fake_opener)
    client.validate_key()

    assert len(captured) == 1
    req, timeout = captured[0]
    assert timeout == 7.5
    assert req.get_header("X-ebirdapitoken") == "my-ebird-key"
    assert EBIRD_API_TOKEN_HEADER == "x-ebirdapitoken"  # noqa: S105 - header name


def test_http_403_raises_key_rejected_without_retrying_or_leaking() -> None:
    api_key = "bad-ebird-key-999"
    calls = 0

    def fake_opener(request: urllib.request.Request, *, timeout: float) -> _FakeResponse:
        nonlocal calls
        calls += 1
        raise _http_error(403, request.full_url)

    client = EbirdClient(api_key, max_retries=2, opener=fake_opener, sleep=lambda _: None)
    with pytest.raises(EbirdKeyRejectedError) as exc_info:
        client.validate_key()

    assert calls == 1
    assert api_key not in str(exc_info.value)


def test_transient_errors_retry_and_succeed() -> None:
    attempts = 0
    sleeps: list[float] = []

    def fake_opener(request: urllib.request.Request, *, timeout: float) -> _FakeResponse:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TimeoutError("timed out")
        if attempts == 2:
            raise _http_error(503, request.full_url)
        return _FakeResponse(
            json.dumps(
                [
                    {
                        "locId": "L0000001",
                        "locName": "Example Marsh",
                        "lat": 44.85,
                        "lng": -93.21,
                    }
                ]
            ).encode("utf-8")
        )

    client = EbirdClient(
        "valid-key",
        max_retries=2,
        backoff_seconds=0.25,
        opener=fake_opener,
        sleep=sleeps.append,
    )
    hotspots = client.fetch_nearby_hotspots(44.85, -93.21)

    assert attempts == 3
    assert sleeps == [0.25, 0.5]
    assert len(hotspots) == 1
    assert hotspots[0].locId == "L0000001"


def test_exhausted_retries_raise_unreachable() -> None:
    attempts = 0

    def fake_opener(request: urllib.request.Request, *, timeout: float) -> _FakeResponse:
        nonlocal attempts
        attempts += 1
        raise urllib.error.URLError("network down")

    client = EbirdClient("valid-key", max_retries=2, opener=fake_opener, sleep=lambda _: None)
    with pytest.raises(EbirdUnreachableError):
        client.fetch_recent_observations(44.85, -93.21)

    assert attempts == 3


def test_invalid_json_raises_unexpected_response() -> None:
    def fake_opener(request: urllib.request.Request, *, timeout: float) -> _FakeResponse:
        return _FakeResponse(b"not-json")

    client = EbirdClient("valid-key", opener=fake_opener)
    with pytest.raises(EbirdUnexpectedResponseError):
        client.fetch_recent_notable_observations(44.85, -93.21)


def test_unexpected_http_404_raises_unexpected_response_without_retrying() -> None:
    attempts = 0

    def fake_opener(request: urllib.request.Request, *, timeout: float) -> _FakeResponse:
        nonlocal attempts
        attempts += 1
        raise _http_error(404, request.full_url)

    client = EbirdClient("valid-key", max_retries=2, opener=fake_opener, sleep=lambda _: None)
    with pytest.raises(EbirdUnexpectedResponseError):
        client.fetch_recent_observations(44.85, -93.21)

    assert attempts == 1
