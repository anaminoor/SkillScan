"""Reading the analysis form: a capped body, parsed in memory."""
import asyncio

import pytest

from backend import uploads


class EndlessRequest:
    """A request whose body runs to three times the limit, counting the chunks read from it."""

    def __init__(self, content_length: str | None = None):
        self.headers = {"content-type": "multipart/form-data; boundary=x"}
        if content_length is not None:
            self.headers["content-length"] = content_length
        self.chunks_read = 0

    async def stream(self):
        for _ in range(3 * uploads.MAX_BODY_BYTES // 65_536):
            self.chunks_read += 1
            yield b"x" * 65_536


def read(request) -> uploads.UploadError:
    with pytest.raises(uploads.UploadError) as exc:
        asyncio.run(uploads.read_form(request))
    return exc.value


def test_a_body_over_the_limit_is_not_read_to_its_end():
    request = EndlessRequest()
    error = read(request)
    assert (error.status, error.code) == (413, "too_large")
    assert request.chunks_read == uploads.MAX_BODY_BYTES // 65_536 + 1


def test_a_declared_length_over_the_limit_is_refused_before_reading():
    request = EndlessRequest(content_length=str(uploads.MAX_BODY_BYTES + 1))
    assert read(request).code == "too_large" and request.chunks_read == 0
