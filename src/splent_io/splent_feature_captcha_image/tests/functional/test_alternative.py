"""The captcha for whoever cannot see the image, or runs no JavaScript.

An image captcha alone shuts out a visitor who cannot see it, and one that
needs JavaScript to show its image shuts out a browser without it. The
widget now offers a few digits read out (/captcha/audio), typed in the same
box, unless the product sets CAPTCHA_IMAGE_ALTERNATIVE to "none", and
without JavaScript it shows the image by URL (/captcha/image) with the page
and a link that downloads the recording.

The recording draws a new answer, as a new image does, from the same budget
of images per address. Whatever was drawn last is the one to answer.
"""

import itertools
import re

import pytest

from splent_framework.db import db
from splent_io.splent_feature_captcha_image import throttle
from splent_io.splent_feature_captcha_image.services import (
    FIELD_NAME,
    SESSION_KEY,
    TEXT_LENGTH,
    ImageCaptchaService,
)

DIGITS = "482913"
LETTERS = "XK7Q2M"
# Bootstrap's display utilities: d-block, d-md-flex, d-print-none...
DISPLAY_UTILITY = re.compile(r"d(-[a-z]+)?-[a-z-]+")

# A new address for each account the tests open.
_emails = (f"listener{n}" for n in itertools.count())


@pytest.fixture(autouse=True)
def known_answers(test_app, monkeypatch):
    """Every image shows LETTERS and every recording says DIGITS, and the
    sign-up asks for an answer."""
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: LETTERS,
    )
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_audio_text",
        lambda self, length=TEXT_LENGTH: DIGITS,
    )
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["signup"])
    monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_ALTERNATIVE", "audio")


@pytest.fixture
def no_alternative(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_ALTERNATIVE", "none")


@pytest.fixture
def budget(test_app, monkeypatch):
    def set_budget(images):
        monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_MAX_IMAGES", images)

    return set_budget


def _widget(test_client):
    with test_client.application.test_request_context():
        return str(ImageCaptchaService().widget())


def _stored(test_client):
    with test_client.session_transaction() as session:
        return session.get(SESSION_KEY)


def _answers(test_client, typed):
    with test_client.application.test_request_context():
        from flask import session

        session[SESSION_KEY] = _stored(test_client)
        return ImageCaptchaService().verify(typed)


# ── Without JavaScript ──────────────────────────────────────────────────────


def test_without_javascript_the_widget_shows_the_image_by_url(test_client):
    noscript = re.search(r"<noscript>(.*?)</noscript>", _widget(test_client), re.S)

    assert noscript
    image = re.search(r"<img[^>]*>", noscript.group(1), re.S).group(0)
    assert 'src="/captcha/image"' in image
    assert re.search(r'\balt="[^"]+"', image)


def test_the_script_and_noscript_ask_the_same_address(test_client):
    """One route for the image, whether a script or the page loads it."""
    assert 'data-captcha-url="/captcha/image"' in _widget(test_client)


# ── /captcha/audio, for a visitor who cannot see the image ──────────────────


def test_the_recording_is_served_as_a_wav(test_client):
    response = test_client.get("/captcha/audio")

    assert response.status_code == 200
    assert response.mimetype == "audio/wav"
    assert response.data[:4] == b"RIFF"
    assert response.data[8:12] == b"WAVE"
    assert "no-store" in response.headers["Cache-Control"]


def test_the_digits_heard_are_the_answer(test_client):
    test_client.get("/captcha/audio")

    assert _answers(test_client, DIGITS) is True


def test_the_recording_replaces_the_answer_of_the_image(test_client):
    test_client.get("/captcha/image")
    test_client.get("/captcha/audio")

    assert _answers(test_client, LETTERS) is False


def test_a_new_image_replaces_the_answer_of_the_recording(test_client):
    test_client.get("/captcha/audio")
    test_client.get("/captcha/image")

    assert _answers(test_client, DIGITS) is False


def test_the_recording_spends_the_budget_of_images(test_client, budget, monkeypatch):
    counted = []
    monkeypatch.setattr(throttle, "take", lambda: counted.append(1) or 0)

    test_client.get("/captcha/audio")

    assert counted == [1]


def test_past_the_budget_no_recording_is_drawn(test_client, budget):
    budget(1)
    test_client.get("/captcha/image")
    before = _stored(test_client)

    response = test_client.get("/captcha/audio")

    assert response.status_code == 429
    assert _stored(test_client) == before


def test_a_product_can_turn_the_recording_off(test_client, no_alternative):
    assert test_client.get("/captcha/audio").status_code == 404
    assert test_client.head("/captcha/audio").status_code == 404


def test_head_draws_no_recording(test_client):
    """A link checker that follows the link <noscript> holds must not
    replace the answer on the page."""
    test_client.get("/captcha/image")
    before = _stored(test_client)

    response = test_client.head("/captcha/audio")

    assert response.status_code == 200
    assert response.mimetype == "audio/wav"
    assert _stored(test_client) == before


# ── The widget ──────────────────────────────────────────────────────────────


def test_the_widget_offers_to_listen_instead(test_client):
    widget = _widget(test_client)

    button = re.search(r"<button[^>]*data-captcha-listen[^>]*>", widget, re.S)
    assert button
    audio_id = re.search(r'aria-controls="([^"]+)"', button.group(0)).group(1)
    assert re.search(rf'<audio[^>]*id="{audio_id}"[^>]*controls', widget, re.S)
    assert 'data-captcha-audio-url="/captcha/audio"' in widget


def test_what_starts_hidden_stays_hidden_in_a_bootstrap_page(test_client):
    """Bootstrap's display utilities are !important and come after its
    [hidden] rule, so an element drawn hidden with one of them shows anyway.
    The player did: an empty recording sat under every sign-up's image."""
    widget = _widget(test_client)
    hidden = re.findall(r"<(?:img|span|button|audio)\b[^>]*\bhidden\b[^>]*>", widget)

    assert any("data-captcha-audio" in tag for tag in hidden)
    for tag in hidden:
        classes = re.search(r'class="([^"]*)"', tag)
        names = classes.group(1).split() if classes else []
        assert not [name for name in names if DISPLAY_UTILITY.fullmatch(name)], tag


def test_without_javascript_the_recording_is_downloaded(test_client):
    """The browser's own player, on a page of its own, would ask the route
    again to replay or seek, and get new digits. A download is asked for
    once, and the visitor's player replays it from the file."""
    noscript = re.search(r"<noscript>(.*?)</noscript>", _widget(test_client), re.S)

    link = re.search(r'<a[^>]*href="/captcha/audio"[^>]*>', noscript.group(1))
    assert link
    assert re.search(r'\bdownload="[^"]+\.wav"', link.group(0))
    assert "target=" not in link.group(0)


def test_the_box_says_digits_heard_are_typed_in_it(test_client):
    widget = _widget(test_client)

    label = re.search(r"<label[^>]*>(.*?)</label>", widget, re.S).group(1)
    assert "digits you hear" in label


def test_the_widget_without_the_recording_offers_none(test_client, no_alternative):
    widget = _widget(test_client)

    assert "data-captcha-listen" not in widget
    assert "<audio" not in widget
    assert "/captcha/audio" not in widget


def test_the_script_fetches_the_recording_whole(test_client):
    """Played from memory, the player never asks again for a part of it,
    which would draw new digits."""
    from splent_io.splent_feature_captcha_image.hooks import captcha_image_scripts

    with test_client.application.test_request_context():
        src = re.search(r'src="([^"]+)"', captcha_image_scripts()).group(1)
    script = test_client.get(src).get_data(as_text=True)

    assert "data-captcha-audio-url" in script
    assert ".blob()" in script
    assert "createObjectURL" in script


# ── The sign-up, answered by ear ────────────────────────────────────────────


@pytest.fixture
def bare_signup(test_app, monkeypatch):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product does not install signup")
    forms = pytest.importorskip("splent_io.splent_feature_signup.forms")
    signup_submitting = pytest.importorskip(
        "splent_io.splent_feature_signup.signals"
    ).signup_submitting
    from splent_io.splent_feature_auth.services import EMAIL_CONFIRMATION_SERVICE
    from splent_io.splent_feature_captcha.signals import check_signup

    monkeypatch.setattr(forms, "_registered", {})
    monkeypatch.delitem(
        test_app.splent_services, EMAIL_CONFIRMATION_SERVICE, raising=False
    )
    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_MIN_LENGTH", 8)
    monkeypatch.setitem(test_app.config, "AUTH_PASSWORD_CONFIRM", False)
    others = [
        receiver
        for receiver in signup_submitting.receivers_for(None)
        if receiver is not check_signup
    ]
    for receiver in others:
        signup_submitting.disconnect(receiver)
    try:
        yield
    finally:
        for receiver in others:
            signup_submitting.connect(receiver)


def _account(test_client, email):
    from splent_io.splent_feature_auth.models import User

    with test_client.application.app_context():
        return db.session.query(User).filter_by(email=email).first()


@pytest.mark.parametrize(
    "drawn, typed, opens",
    [
        (("/captcha/audio",), DIGITS, True),
        (("/captcha/image", "/captcha/audio"), DIGITS, True),
        (("/captcha/audio", "/captcha/image"), DIGITS, False),
        (("/captcha/image",), LETTERS, True),
    ],
    ids=["heard", "heard after an image", "image after hearing", "seen"],
)
def test_the_last_thing_drawn_is_the_one_answered(
    test_client, bare_signup, drawn, typed, opens
):
    email = f"{next(_emails)}@example.com"
    test_client.get("/signup/")
    for path in drawn:
        assert test_client.get(path).status_code == 200

    test_client.post(
        "/signup/",
        data={"email": email, "password": "analytical-engine", FIELD_NAME: typed},
    )

    assert (_account(test_client, email) is not None) is opens


def test_images_asked_for_at_once_do_not_pass_the_budget(
    test_client, budget, monkeypatch
):
    """Every request saw room before any of them counted."""
    from splent_framework.ratelimit import SharedThrottle

    budget(2)
    monkeypatch.setattr(SharedThrottle, "retry_after", lambda *a, **kw: 0)

    answers = [test_client.get("/captcha/image").status_code for _ in range(4)]

    assert answers == [200, 200, 429, 429]
