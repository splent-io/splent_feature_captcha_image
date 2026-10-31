"""The budget of images per address.

These run on a bare Flask app, with the count replaced where it matters.
tests/functional/test_image.py runs the real count, in the product's
database.
"""

import pytest
from flask import Flask, session

from splent_io.splent_feature_captcha_image import throttle
from splent_io.splent_feature_captcha_image.services import (
    SESSION_KEY,
    ImageCaptchaService,
)


@pytest.fixture
def app():
    app = Flask(__name__)
    app.secret_key = "a secret for the unit tests"
    return app


@pytest.fixture
def counted(monkeypatch):
    """The count, kept in a list instead of auth's table."""
    drawn = []
    monkeypatch.setattr(throttle, "record", lambda: drawn.append(1))
    monkeypatch.setattr(throttle, "retry_after", lambda: 0)
    return drawn


# ── Drawing within the budget ───────────────────────────────────────────────


def test_an_image_within_the_budget_is_drawn_and_counted(app, counted):
    with app.test_request_context():
        image, wait = ImageCaptchaService().draw()

        assert image.startswith(b"\x89PNG")
        assert wait == 0
        assert SESSION_KEY in session
    assert counted == [1]


def test_past_the_budget_no_image_is_drawn(app, monkeypatch, counted):
    monkeypatch.setattr(throttle, "retry_after", lambda: 42)

    with app.test_request_context():
        image, wait = ImageCaptchaService().draw()

        assert image is None
        assert wait == 42
        assert SESSION_KEY not in session
    assert counted == []


def test_past_the_budget_the_image_on_the_page_can_still_be_answered(
    app, monkeypatch, counted
):
    monkeypatch.setattr(
        ImageCaptchaService, "generate_captcha_text", lambda self, length=6: "XK7Q2M"
    )
    with app.test_request_context():
        ImageCaptchaService().draw()
        monkeypatch.setattr(throttle, "retry_after", lambda: 42)
        ImageCaptchaService().draw()

        assert ImageCaptchaService().verify("XK7Q2M") is True


def test_without_a_budget_nothing_is_refused(app, monkeypatch):
    monkeypatch.setattr(throttle, "_shared_throttle", lambda: None)

    with app.test_request_context():
        throttle.record()

        assert throttle.retry_after() == 0


def test_the_budget_is_the_frameworks_shared_throttle_in_its_own_namespace():
    shared = throttle._shared_throttle()

    assert type(shared).__name__ == "SharedThrottle"
    assert shared.namespace == throttle.NAMESPACE == "captcha_image.images"


def test_the_budget_is_read_from_the_app(app, monkeypatch):
    shared = throttle._shared_throttle()
    app.config.update(CAPTCHA_IMAGE_MAX_IMAGES=7, CAPTCHA_IMAGE_WINDOW_SECONDS=90)

    with app.app_context():
        throttle._budget()

    assert (shared.max_attempts, shared.window_seconds) == (7, 90)
