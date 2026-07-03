import pytest


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.text = text

    def json(self):
        if self._json is None:
            raise ValueError("no JSON body")
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Routes URL substrings to canned FakeResponses; records calls."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def _match(self, url):
        for substring, response in self.routes.items():
            if substring in url:
                return response
        raise AssertionError(f"FakeSession: unexpected URL {url}")

    def get(self, url, **kwargs):
        self.calls.append(("GET", url))
        return self._match(url)

    def post(self, url, **kwargs):
        self.calls.append(("POST", url))
        return self._match(url)


@pytest.fixture
def fake_response():
    return FakeResponse


@pytest.fixture
def fake_session():
    return FakeSession
