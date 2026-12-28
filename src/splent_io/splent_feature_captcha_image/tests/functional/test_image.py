"""/captcha/image hands the widget its images, served by URL like any
other image: the first when the visitor focuses the answer box, a new one
for each "New image", and the one <noscript> holds for a browser without
JavaScript.

0.1 had /captcha/generate instead, as the monolith did: a PNG data URI
that a script fetched and put in the picture, so without JavaScript there
was no image, and a Content-Security-Policy had to allow data: images. The
image is never served from a cache: each request replaces the answer the
session holds, so a cached image would be one nobody can answer.
"""

import pytest

from splent_io.splent_feature_captcha_image import throttle
from splent_io.splent_feature_captcha_image.services import (
    SESSION_KEY,
    TEXT_LENGTH,
    ImageCaptchaService,
)

PNG = b"\x89PNG\r\n\x1a\n"


def _stored_challenge(test_client):
    with test_client.session_transaction() as session:
        return session.get(SESSION_KEY)


def _answers(test_client, typed):
    with test_client.application.test_request_context():
        from flask import session

        session[SESSION_KEY] = _stored_challenge(test_client)
        return ImageCaptchaService().verify(typed)


def test_it_returns_a_png(test_client):
    response = test_client.get("/captcha/image")

    assert response.status_code == 200
    assert response.mimetype == "image/png"
    assert response.data.startswith(PNG)


def test_it_is_never_cached(test_client):
    response = test_client.get("/captcha/image")

    assert "no-store" in response.headers["Cache-Control"]


def test_each_call_draws_a_new_image(test_client):
    first = test_client.get("/captcha/image").data
    second = test_client.get("/captcha/image").data

    assert first != second


def test_the_image_served_is_the_one_answered(test_client, monkeypatch):
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: "XK7Q2M",
    )
    test_client.get("/captcha/image")

    assert _answers(test_client, "xk7q2m") is True


def test_the_script_asks_for_a_new_address_each_time(test_client):
    """The widget's script adds a nonce, so the browser never hands back an
    image it holds. The route ignores it."""
    response = test_client.get("/captcha/image?n=k9x2")

    assert response.status_code == 200
    assert response.data.startswith(PNG)


def test_the_data_uri_endpoint_is_gone(test_client):
    assert test_client.get("/captcha/generate").status_code == 404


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


def test_past_the_budget_it_answers_429(test_client, budget):
    budget(2)
    assert test_client.get("/captcha/image").status_code == 200
    assert test_client.get("/captcha/image").status_code == 200

    response = test_client.get("/captcha/image")

    assert response.status_code == 429
    assert not response.data.startswith(PNG)
    assert "no-store" in response.headers["Cache-Control"]


def test_the_refusal_says_when_to_come_back(test_client, budget):
    budget(1, window=600)
    test_client.get("/captcha/image")

    response = test_client.get("/captcha/image")

    # At most the window, give or take the rounding to whole seconds.
    assert 0 < int(response.headers["Retry-After"]) <= 601


def test_a_refused_request_leaves_the_session_alone(test_client, budget):
    budget(1)
    test_client.get("/captcha/image")
    before = _stored_challenge(test_client)

    test_client.get("/captcha/image")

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
    test_client.get("/captcha/image")

    response = test_client.get("/captcha/image")

    assert "Espera unos minutos" in response.get_data(as_text=True)


def test_the_budget_is_counted_per_address(test_client, budget):
    budget(1)
    first = {"REMOTE_ADDR": "203.0.113.7"}
    test_client.get("/captcha/image", environ_base=first)

    assert test_client.get("/captcha/image", environ_base=first).status_code == 429
    other = {"REMOTE_ADDR": "198.51.100.4"}
    assert test_client.get("/captcha/image", environ_base=other).status_code == 200


def test_a_new_session_does_not_get_a_new_budget(test_client, test_app, budget):
    """A client that drops its cookie starts a new session every time."""
    budget(1)
    test_client.get("/captcha/image")

    cookieless = test_app.test_client()

    assert cookieless.get("/captcha/image").status_code == 429


def test_the_count_is_shared_by_every_worker(test_client, budget):
    """It lives in the product's database, not in this process: a worker
    that has counted nothing itself still refuses."""
    budget(1)
    test_client.get("/captcha/image")

    throttle._shared_throttle().reset()

    assert test_client.get("/captcha/image").status_code == 429


def test_a_budget_of_zero_turns_it_off(test_client, budget):
    budget(0)

    statuses = {test_client.get("/captcha/image").status_code for _ in range(5)}

    assert statuses == {200}


def test_the_default_budget_is_far_above_a_sign_up(test_client):
    statuses = {test_client.get("/captcha/image").status_code for _ in range(10)}

    assert statuses == {200}


# ── HEAD ────────────────────────────────────────────────────────────────────
#
# Flask answers HEAD with the GET view, which would draw a new image and
# replace the answer on the page. A link checker or a prefetch must not, and
# the widget's script asks with HEAD why an image did not arrive.


def test_head_draws_nothing_and_spends_nothing(test_client, monkeypatch):
    counted = []
    monkeypatch.setattr(throttle, "take", lambda: counted.append(1) or 0)
    test_client.get("/captcha/image")
    before = _stored_challenge(test_client)

    response = test_client.head("/captcha/image")

    assert response.status_code == 200
    assert response.data == b""
    assert "no-store" in response.headers["Cache-Control"]
    assert _stored_challenge(test_client) == before
    assert counted == [1]


def test_head_says_when_the_budget_is_spent(test_client, budget):
    budget(1)
    test_client.get("/captcha/image")

    response = test_client.head("/captcha/image")

    assert response.status_code == 429
    assert 0 < int(response.headers["Retry-After"]) <= 601
