"""The checks this feature connects to the forms it protects.

Each one reads the answer from the posted form, under the widget's field
name, and refuses the submission (False) unless it is the text of the image
drawn for the session.
"""

import pytest
from flask import Flask, session

from splent_io.splent_feature_captcha_image import signals
from splent_io.splent_feature_captcha_image.services import (
    FIELD_NAME,
    SESSION_KEY,
    TEXT_LENGTH,
    ImageCaptchaService,
)

ANSWER = "XK7Q2M"

CHECKS = [
    signals.validate_captcha_signup,
    signals.validate_captcha_contact,
    signals.validate_captcha_comment,
    signals.validate_captcha_careers,
]

# Each check, by the name CAPTCHA_IMAGE_FORMS gives its form.
CHECKS_BY_FORM = {
    "signup": signals.validate_captcha_signup,
    "contact": signals.validate_captcha_contact,
    "comment": signals.validate_captcha_comment,
    "careers": signals.validate_captcha_careers,
}


@pytest.fixture(autouse=True)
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


def test_the_widget_and_the_checks_agree_on_the_field_name():
    assert FIELD_NAME == "captcha"


@pytest.mark.parametrize("check", CHECKS)
def test_the_right_answer_lets_the_submission_through(check):
    ImageCaptchaService().generate_captcha()

    assert check(None, form={FIELD_NAME: ANSWER.lower()}, remoteip="203.0.113.9")


@pytest.mark.parametrize("check", CHECKS)
def test_a_wrong_answer_refuses_it(check):
    ImageCaptchaService().generate_captcha()

    assert check(None, form={FIELD_NAME: "ABCDEF"}, remoteip="203.0.113.9") is False


@pytest.mark.parametrize("check", CHECKS)
def test_a_form_without_the_answer_is_refused(check):
    ImageCaptchaService().generate_captcha()

    assert check(None, form={"email": "ada@example.com"}) is False


@pytest.mark.parametrize("check", CHECKS)
def test_no_form_at_all_is_refused(check):
    ImageCaptchaService().generate_captcha()

    assert check(None) is False


@pytest.mark.parametrize("check", CHECKS)
def test_the_refusal_is_an_explicit_false(check):
    """The forms only refuse on False. None would let a bot through."""
    assert check(None, form={}) is False


def test_extra_keyword_arguments_are_accepted():
    """comment-submitting also sends the post_id."""
    ImageCaptchaService().generate_captcha()

    assert signals.validate_captcha_comment(
        None, post_id=7, form={FIELD_NAME: ANSWER}, remoteip=None
    )


# ── CAPTCHA_IMAGE_FORMS ─────────────────────────────────────────────────────


@pytest.mark.parametrize("form", sorted(CHECKS_BY_FORM))
def test_a_form_left_out_goes_through_without_an_answer(app, form):
    """None, not True: the form only refuses on False, and a check with
    nothing to say should say nothing."""
    app.config["CAPTCHA_IMAGE_FORMS"] = [
        name for name in CHECKS_BY_FORM if name != form
    ]

    assert CHECKS_BY_FORM[form](None, form={}) is None


@pytest.mark.parametrize("form", sorted(CHECKS_BY_FORM))
def test_a_form_left_out_does_not_spend_the_image_of_another(app, form):
    app.config["CAPTCHA_IMAGE_FORMS"] = [
        name for name in CHECKS_BY_FORM if name != form
    ]
    ImageCaptchaService().generate_captcha()

    CHECKS_BY_FORM[form](None, form={FIELD_NAME: "ABCDEF"})

    assert SESSION_KEY in session
    assert ImageCaptchaService().verify(ANSWER) is True


@pytest.mark.parametrize("form", sorted(CHECKS_BY_FORM))
def test_a_form_named_in_the_setting_is_checked(app, form):
    app.config["CAPTCHA_IMAGE_FORMS"] = [form]

    assert CHECKS_BY_FORM[form](None, form={}) is False
