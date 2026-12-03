"""When the AI cannot be reached at all, one failure marks it down and later calls fail at once (C1): a CAM run
without credentials spent ~85 s failing call after call before each fallback."""

import pytest

from src.core import llm_provider as lp


class DefaultCredentialsError(Exception):
    pass


class _Flaky(lp.BaseLLMProvider):
    name = "flaky_test"

    def __init__(self, error):
        self.error, self.calls = error, 0

    def generate(self, prompt, system_prompt="", temperature=0.1, max_tokens=4000, images=None):
        self.calls += 1
        raise self.error

    def test_connection(self):
        return {}


@pytest.fixture(autouse=True)
def _clean():
    lp.mark_available()
    yield
    lp.mark_available()


def test_missing_credentials_fail_fast_after_the_first_call():
    p = _Flaky(DefaultCredentialsError("Your default credentials were not found"))
    with pytest.raises(DefaultCredentialsError):
        p.generate("a")
    for _ in range(3):
        with pytest.raises(lp.LLMUnavailableError):
            p.generate("b")
    assert p.calls == 1 and lp.unavailable_reason("flaky_test")


def test_a_busy_endpoint_is_not_marked_down():
    err = Exception("rate limited"); err.code = 429
    p = _Flaky(err)
    for _ in range(2):
        with pytest.raises(Exception):
            p.generate("a")
    assert p.calls == 2 and lp.unavailable_reason("flaky_test") is None


def test_it_comes_back_when_cleared():
    p = _Flaky(DefaultCredentialsError("Your default credentials were not found"))
    with pytest.raises(DefaultCredentialsError):
        p.generate("a")
    lp.mark_available("flaky_test")
    with pytest.raises(DefaultCredentialsError):
        p.generate("a")
    assert p.calls == 2
