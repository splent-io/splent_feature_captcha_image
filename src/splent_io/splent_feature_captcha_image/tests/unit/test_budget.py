"""The budget of images per address, and where the widget is wanted.

These run on a bare Flask app, with the count replaced where it matters.
tests/functional/test_generate.py runs the real count, in the product's
database.
"""

import logging
import types

import pytest
from flask import Blueprint, Flask, session

from splent_io.splent_feature_captcha_image import throttle
from splent_io.splent_feature_captcha_image.services import (
    DATA_URI_PREFIX,
    SESSION_KEY,
    ImageCaptchaService,
    wanted_on_this_page,
)


@pytest.fixture
def app():
    app = Flask(__name__)
    app.secret_key = "a secret for the unit tests"
    for name in ("signup", "contact", "careers", "post"):
        blueprint = Blueprint(name, __name__)
        blueprint.add_url_rule(f"/{name}", name, lambda: "")
        app.register_blueprint(blueprint)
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

        assert image.startswith(DATA_URI_PREFIX)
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


# ── Without auth's SharedThrottle ───────────────────────────────────────────


@pytest.mark.parametrize(
    "auth_throttle",
    [
        pytest.param(ImportError("no module"), id="auth-absent-or-older"),
        pytest.param(types.SimpleNamespace(), id="module-without-the-class"),
    ],
)
def test_without_auths_shared_throttle_images_are_drawn_unbudgeted(
    monkeypatch, caplog, auth_throttle
):
    def import_module(name):
        if isinstance(auth_throttle, Exception):
            raise auth_throttle
        return auth_throttle

    monkeypatch.setattr(throttle.importlib, "import_module", import_module)

    with caplog.at_level(logging.WARNING):
        assert throttle._build() is None

    assert "1.19.0" in caplog.text


def test_without_a_budget_nothing_is_refused(app, monkeypatch):
    monkeypatch.setattr(throttle, "_shared_throttle", lambda: None)

    with app.test_request_context():
        throttle.record()

        assert throttle.retry_after() == 0


def test_the_budget_is_auths_shared_throttle_in_its_own_namespace():
    shared = throttle._build()

    assert type(shared).__name__ == "SharedThrottle"
    assert shared.namespace == throttle.NAMESPACE == "captcha_image.images"


def test_the_budget_is_read_from_the_app(app, monkeypatch):
    shared = throttle._build()
    monkeypatch.setattr(throttle, "_shared_throttle", lambda: shared)
    app.config.update(CAPTCHA_IMAGE_MAX_IMAGES=7, CAPTCHA_IMAGE_WINDOW_SECONDS=90)

    with app.app_context():
        throttle._budget()

    assert (shared.max_attempts, shared.window_seconds) == (7, 90)


# ── Where the widget is wanted ──────────────────────────────────────────────


@pytest.mark.parametrize("form", ["signup", "contact", "careers"])
def test_the_page_of_a_form_left_out_draws_no_widget(app, form):
    app.config["CAPTCHA_IMAGE_FORMS"] = ["comment"]

    with app.test_request_context(f"/{form}"):
        assert wanted_on_this_page() is False


@pytest.mark.parametrize("form", ["signup", "contact", "careers"])
def test_the_page_of_a_form_that_is_checked_draws_it(app, form):
    app.config["CAPTCHA_IMAGE_FORMS"] = [form]

    with app.test_request_context(f"/{form}"):
        assert wanted_on_this_page() is True


@pytest.mark.parametrize("path", ["/post", "/nowhere"])
def test_any_other_page_draws_it(app, path):
    """The comment thread and the product's own forms live there."""
    app.config["CAPTCHA_IMAGE_FORMS"] = ["signup"]

    with app.test_request_context(path):
        assert wanted_on_this_page() is True
