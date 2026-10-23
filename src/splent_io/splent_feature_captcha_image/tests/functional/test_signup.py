"""The image captcha on the sign-up page.

The port this feature replaces patched a mandatory field onto signup's form
and drew its widget in a slot only another patch opened, so a product with
the captcha and without that patch refused every sign-up. Now captcha draws
this provider's widget in signup's own signup.form_fields slot, and its
check on signup-submitting asks this provider for the answer and refuses
with an explicit False.

The sign-up runs inside a product that decides things these tests must not
depend on (fields other features ask for, a confirmation step, a longer
password, other checks), so each test starts from the bare sign-up plus this
feature, and everything is put back afterwards.
"""

import itertools

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.services import EMAIL_CONFIRMATION_SERVICE
from splent_io.splent_feature_captcha import signals as captcha_signals
from splent_io.splent_feature_captcha_image.services import (
    FIELD_NAME,
    TEXT_LENGTH,
    ImageCaptchaService,
)

# signup is optional for this feature: a product without it skips the file.
signup_forms = pytest.importorskip("splent_io.splent_feature_signup.forms")
signup_submitting = pytest.importorskip(
    "splent_io.splent_feature_signup.signals"
).signup_submitting

ANSWER = "XK7Q2M"
EMAIL = "ada@example.com"
FORM = {"email": EMAIL, "password": "analytical-engine"}


@pytest.fixture(autouse=True)
def bare_signup(test_app, test_client, monkeypatch):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product does not install signup")

    # No field registered by another feature (signup's own tests do the same).
    monkeypatch.setattr(signup_forms, "_registered", {})
    # No confirmation step: the account opens at once.
    monkeypatch.delitem(
        test_app.splent_services, EMAIL_CONFIRMATION_SERVICE, raising=False
    )
    # auth's defaults for the password policy.
    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_MIN_LENGTH", 8)
    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_CONFIRM", False)
    # The sign-up asks for an answer, whatever the product chose.
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["signup"])

    # Every image this test draws shows ANSWER.
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: ANSWER,
    )

    # captcha's check, and nobody else's.
    others = [
        receiver
        for receiver in signup_submitting.receivers_for(None)
        if receiver is not captcha_signals.check_signup
    ]
    for receiver in others:
        signup_submitting.disconnect(receiver)
    try:
        yield
    finally:
        for receiver in others:
            signup_submitting.connect(receiver)


def _account(test_client, email=EMAIL):
    with test_client.application.app_context():
        return db.session.query(User).filter_by(email=email).first()


def _open_the_form(test_client):
    """View the sign-up page and focus the answer box, which is when the
    widget's script fetches the first image."""
    html = test_client.get("/signup/").get_data(as_text=True)
    assert test_client.get("/captcha/generate").status_code == 200
    return html


def _end_of_the_form(html):
    """Where the sign-up form closes. The shell may hold forms of its own
    (a search box), so it is the first closing tag after the button."""
    return html.index("</form>", html.index('name="submit"'))


def test_captchas_check_listens_to_signup_submitting():
    assert captcha_signals.check_signup in list(signup_submitting.receivers_for(None))


def test_the_widget_is_inside_the_form_above_the_button(test_client):
    html = test_client.get("/signup/").get_data(as_text=True)

    widget = html.index("data-captcha-widget")
    assert html.index('name="password"') < widget
    assert widget < html.index(f'name="{FIELD_NAME}"') < html.index('name="submit"')
    assert html.index('name="submit"') < _end_of_the_form(html)


def test_the_right_answer_opens_the_account(test_client):
    _open_the_form(test_client)

    response = test_client.post("/signup/", data={**FORM, FIELD_NAME: ANSWER})

    assert response.status_code == 302
    assert _account(test_client) is not None


def test_the_answer_can_be_typed_in_small_letters(test_client):
    _open_the_form(test_client)

    test_client.post("/signup/", data={**FORM, FIELD_NAME: ANSWER.lower()})

    assert _account(test_client) is not None


def test_a_wrong_answer_is_refused(test_client):
    _open_the_form(test_client)

    response = test_client.post("/signup/", data={**FORM, FIELD_NAME: "ABCDEF"})

    assert response.status_code == 200
    assert _account(test_client) is None


def test_a_refused_sign_up_comes_back_with_the_widget(test_client):
    _open_the_form(test_client)

    html = test_client.post("/signup/", data={**FORM, FIELD_NAME: "ABCDEF"}).get_data(
        as_text=True
    )

    assert "data-captcha-widget" in html
    assert 'value="ada@example.com"' in html


def test_the_new_image_after_a_refusal_can_be_answered(test_client):
    _open_the_form(test_client)
    test_client.post("/signup/", data={**FORM, FIELD_NAME: "ABCDEF"})
    # The page that comes back has no image until the box is focused.
    test_client.get("/captcha/generate")

    test_client.post("/signup/", data={**FORM, FIELD_NAME: ANSWER})

    assert _account(test_client) is not None


def test_viewing_the_page_alone_leaves_nothing_to_answer(test_client):
    """The first image comes when the box is focused, not with the page."""
    test_client.get("/signup/")

    response = test_client.post("/signup/", data={**FORM, FIELD_NAME: ANSWER})

    assert response.status_code == 200
    assert _account(test_client) is None


def test_without_the_answer_the_sign_up_is_refused(test_client):
    _open_the_form(test_client)

    response = test_client.post("/signup/", data=FORM)

    assert response.status_code == 200
    assert _account(test_client) is None


def test_without_an_image_nothing_is_accepted(test_client):
    """A bot that posts straight to the form, never having drawn one."""
    response = test_client.post("/signup/", data={**FORM, FIELD_NAME: ANSWER})

    assert response.status_code == 200
    assert _account(test_client) is None


def test_an_answer_works_once(test_client):
    _open_the_form(test_client)
    test_client.post("/signup/", data={**FORM, FIELD_NAME: ANSWER})
    test_client.get("/logout")

    response = test_client.post(
        "/signup/",
        data={
            "email": "grace@example.com",
            "password": "analytical-engine",
            FIELD_NAME: ANSWER,
        },
    )

    assert response.status_code == 200
    assert _account(test_client, "grace@example.com") is None


def test_a_new_image_from_the_button_replaces_the_one_on_the_page(
    test_client, monkeypatch
):
    # Whatever is drawn after the second image shows CCCCCC.
    texts = itertools.chain(["AAAAAA", "BBBBBB"], itertools.repeat("CCCCCC"))
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: next(texts),
    )
    _open_the_form(test_client)
    test_client.get("/captcha/generate")

    response = test_client.post("/signup/", data={**FORM, FIELD_NAME: "AAAAAA"})

    assert response.status_code == 200
    assert _account(test_client) is None


def test_the_image_from_the_button_is_the_one_answered(test_client, monkeypatch):
    # Whatever is drawn after the second image shows CCCCCC.
    texts = itertools.chain(["AAAAAA", "BBBBBB"], itertools.repeat("CCCCCC"))
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: next(texts),
    )
    _open_the_form(test_client)
    test_client.get("/captcha/generate")

    test_client.post("/signup/", data={**FORM, FIELD_NAME: "BBBBBB"})

    assert _account(test_client) is not None


# ── A sign-up left out of CAPTCHA_PROTECTED_FORMS ───────────────────────────


@pytest.fixture
def signup_not_checked(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["contact"])


def test_a_sign_up_that_is_not_checked_draws_no_widget(test_client, signup_not_checked):
    html = test_client.get("/signup/").get_data(as_text=True)

    assert 'name="password"' in html
    assert "data-captcha-widget" not in html


def test_a_sign_up_that_is_not_checked_needs_no_answer(test_client, signup_not_checked):
    test_client.get("/signup/")

    response = test_client.post("/signup/", data=FORM)

    assert response.status_code == 302
    assert _account(test_client) is not None
