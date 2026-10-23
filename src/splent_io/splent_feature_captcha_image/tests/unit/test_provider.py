"""captcha_image is a provider of captcha.

It used to register CaptchaService, connect its own checks to the sign-up,
contact, comment and careers forms, fill signup's slot and give templates
their helpers, all on its own, with its own list of forms
(CAPTCHA_IMAGE_FORMS). Now it implements captcha's interface and registers
through captcha, which does the rest once for every provider.
"""

import importlib

import pytest
from flask import Flask

from splent_framework.services.service_locator import get_service_class
from splent_io.splent_feature_captcha.services import CaptchaService
from splent_io.splent_feature_captcha_image import init_feature, inject_context_vars
from splent_io.splent_feature_captcha_image.services import (
    FIELD_NAME,
    TEXT_LENGTH,
    ImageCaptchaService,
)

ANSWER = "XK7Q2M"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: ANSWER,
    )
    app = Flask(__name__)
    app.secret_key = "a secret for the unit tests"
    with app.test_request_context():
        yield app


def test_it_implements_captchas_interface():
    assert issubclass(ImageCaptchaService, CaptchaService)


def test_it_registers_as_the_captcha_service(app):
    init_feature(app)

    assert get_service_class(app, "CaptchaService") is ImageCaptchaService


def test_it_leaves_the_template_helpers_to_captcha(app):
    assert inject_context_vars(app) == {}


def test_it_connects_no_check_of_its_own():
    """captcha connects one check per form, for every provider."""
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("splent_io.splent_feature_captcha_image.signals")


def test_the_answer_is_posted_in_the_box_the_widget_draws():
    """tests/functional/test_widget.py checks the widget names it so."""
    assert ImageCaptchaService.field_name == FIELD_NAME == "captcha"


def test_captcha_reads_the_answer_from_the_box(app):
    form = {FIELD_NAME: "xk7q2m", "g-recaptcha-response": "other"}

    assert ImageCaptchaService().token_from(form) == "xk7q2m"


def test_the_answer_captcha_reads_is_checked_against_the_image(app):
    service = ImageCaptchaService()
    service.generate_captcha()

    assert service.verify(service.token_from({FIELD_NAME: ANSWER.lower()})) is True


def test_a_form_without_the_box_is_refused(app):
    service = ImageCaptchaService()
    service.generate_captcha()

    assert service.verify(service.token_from({"email": "ada@example.com"})) is False
