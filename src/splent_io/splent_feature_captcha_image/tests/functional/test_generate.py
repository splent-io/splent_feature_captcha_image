"""/captcha/generate hands the widget its images: the first when the
visitor focuses the answer box, and a new one for each "New image".

It answers with the image as a PNG data URI, as the monolith's endpoint did,
and never from a cache: each call replaces the answer the session holds, so
a cached image would be one nobody can answer.
"""

import pytest

from splent_io.splent_feature_captcha_image import throttle
from splent_io.splent_feature_captcha_image.services import (
    DATA_URI_PREFIX,
    SESSION_KEY,
)


def test_it_returns_a_png_data_uri(test_client):
    response = test_client.get("/captcha/generate")

    assert response.status_code == 200
    assert response.get_data(as_text=True).startswith(DATA_URI_PREFIX)


def test_it_is_never_cached(test_client):
    response = test_client.get("/captcha/generate")

    assert "no-store" in response.headers["Cache-Control"]


def test_it_is_text_not_an_image(test_client):
    """The script puts the text in the image's src, so it is sent as text."""
    response = test_client.get("/captcha/generate")

    assert response.mimetype == "text/plain"


def test_each_call_draws_a_new_image(test_client):
    first = test_client.get("/captcha/generate").get_data(as_text=True)
    second = test_client.get("/captcha/generate").get_data(as_text=True)

    assert first != second


# ── The budget of images per address ────────────────────────────────────────
#
# Neither this endpoint nor the widget needs an account, and each image
# writes the session, so each address can have a budget of images drawn per
# window. The count is auth's, kept in the product's database.


@pytest.fixture
def budget(test_app, monkeypatch):
    """A budget small enough for a test to spend."""

    def set_budget(images, window=600):
        monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_MAX_IMAGES", images)
        monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_WINDOW_SECONDS", window)

    return set_budget


def _stored_challenge(test_client):
    with test_client.session_transaction() as session:
        return session.get(SESSION_KEY)


def test_past_the_budget_it_answers_429(test_client, budget):
    budget(2)
    assert test_client.get("/captcha/generate").status_code == 200
    assert test_client.get("/captcha/generate").status_code == 200

    response = test_client.get("/captcha/generate")

    assert response.status_code == 429
    assert not response.get_data(as_text=True).startswith(DATA_URI_PREFIX)
    assert "no-store" in response.headers["Cache-Control"]


def test_the_refusal_says_when_to_come_back(test_client, budget):
    budget(1, window=600)
    test_client.get("/captcha/generate")

    response = test_client.get("/captcha/generate")

    # At most the window, give or take the rounding to whole seconds.
    assert 0 < int(response.headers["Retry-After"]) <= 601


def test_a_refused_request_leaves_the_session_alone(test_client, budget):
    budget(1)
    test_client.get("/captcha/generate")
    before = _stored_challenge(test_client)

    test_client.get("/captcha/generate")

    assert before is not None
    assert _stored_challenge(test_client) == before


def test_the_refusal_is_translated(test_client, test_app, budget, monkeypatch):
    supported = list(test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "es" not in supported:
        monkeypatch.setitem(
            test_app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"]
        )
    with test_client.session_transaction() as session:
        session["locale"] = "es"
    budget(1)
    test_client.get("/captcha/generate")

    response = test_client.get("/captcha/generate")

    assert "Espera unos minutos" in response.get_data(as_text=True)


def test_the_budget_is_counted_per_address(test_client, budget):
    budget(1)
    first = {"REMOTE_ADDR": "203.0.113.7"}
    test_client.get("/captcha/generate", environ_base=first)

    assert test_client.get("/captcha/generate", environ_base=first).status_code == 429
    other = {"REMOTE_ADDR": "198.51.100.4"}
    assert test_client.get("/captcha/generate", environ_base=other).status_code == 200


def test_a_new_session_does_not_get_a_new_budget(test_client, test_app, budget):
    """A client that drops its cookie starts a new session every time."""
    budget(1)
    test_client.get("/captcha/generate")

    cookieless = test_app.test_client()

    assert cookieless.get("/captcha/generate").status_code == 429


def test_the_count_is_shared_by_every_worker(test_client, budget):
    """It lives in the product's database, not in this process: a worker
    that has counted nothing itself still refuses."""
    budget(1)
    test_client.get("/captcha/generate")

    throttle._shared_throttle().reset()

    assert test_client.get("/captcha/generate").status_code == 429


def test_a_budget_of_zero_turns_it_off(test_client, budget):
    budget(0)

    statuses = {test_client.get("/captcha/generate").status_code for _ in range(5)}

    assert statuses == {200}


def test_the_default_budget_is_far_above_a_sign_up(test_client):
    statuses = {test_client.get("/captcha/generate").status_code for _ in range(10)}

    assert statuses == {200}
