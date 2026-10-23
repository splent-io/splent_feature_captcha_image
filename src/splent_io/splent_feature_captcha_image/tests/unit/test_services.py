"""ImageCaptchaService draws an image and checks the answer typed back.

The monolith this captcha comes from tested that the image is a PNG data
URI and that the stored answer is accepted and a wrong one refused. Its
port had only a placeholder. These run on a bare Flask app: a session is all
the service needs.
"""

import base64

import pytest
from flask import Flask, session

from splent_io.splent_feature_captcha_image.services import (
    ALLOWED_CHARACTERS,
    AUDIO_CHARACTERS,
    DATA_URI_PREFIX,
    DEFAULT_MAX_AGE,
    SESSION_KEY,
    TEXT_LENGTH,
    ImageCaptchaService,
)

ANSWER = "XK7Q2M"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.secret_key = "a secret for the unit tests"
    return app


@pytest.fixture
def request_context(app):
    with app.test_request_context():
        yield


@pytest.fixture
def service(request_context, monkeypatch):
    """The service, drawing ANSWER whenever it draws an image."""
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: ANSWER,
    )
    return ImageCaptchaService()


# ── The text ────────────────────────────────────────────────────────────────


def test_the_text_has_the_default_length():
    assert len(ImageCaptchaService().generate_captcha_text()) == TEXT_LENGTH == 6


def test_the_text_honours_a_custom_length():
    assert len(ImageCaptchaService().generate_captcha_text(10)) == 10


def test_the_text_uses_only_allowed_characters():
    text = ImageCaptchaService().generate_captcha_text(200)

    assert set(text) <= set(ALLOWED_CHARACTERS)


def test_the_alphabet_leaves_out_lookalikes():
    assert not set("O0I1") & set(ALLOWED_CHARACTERS)


def test_two_texts_differ():
    texts = {ImageCaptchaService().generate_captcha_text() for _ in range(20)}

    assert len(texts) > 1


# ── The image ───────────────────────────────────────────────────────────────


def test_the_image_is_a_png_data_uri(request_context):
    data_uri = ImageCaptchaService().generate_captcha()

    assert data_uri.startswith(DATA_URI_PREFIX)
    png = base64.b64decode(data_uri.removeprefix(DATA_URI_PREFIX))
    assert png.startswith(b"\x89PNG\r\n\x1a\n")


def test_drawing_an_image_remembers_its_answer(request_context):
    ImageCaptchaService().generate_captcha()

    assert session[SESSION_KEY]


def test_the_session_never_holds_the_answer_in_the_clear(service):
    """A product that keeps its sessions in the cookie hands them to the
    visitor, and a bot would read the answer back."""
    service.generate_captcha()

    stored = repr(session[SESSION_KEY])
    assert ANSWER not in stored
    assert ANSWER.lower() not in stored


# ── The answer ──────────────────────────────────────────────────────────────


def test_the_right_answer_is_accepted(service):
    service.generate_captcha()

    assert service.verify(ANSWER) is True


@pytest.mark.parametrize("typed", ["xk7q2m", "Xk7Q2m", "  XK7Q2M  "])
def test_capitals_and_surrounding_spaces_do_not_matter(service, typed):
    service.generate_captcha()

    assert service.verify(typed) is True


def test_a_wrong_answer_is_refused(service):
    service.generate_captcha()

    assert service.verify("ABCDEF") is False


@pytest.mark.parametrize("typed", [None, "", "   "])
def test_an_empty_answer_is_refused(service, typed):
    service.generate_captcha()

    assert service.verify(typed) is False


def test_without_an_image_nothing_is_accepted(service):
    assert service.verify(ANSWER) is False


def test_a_right_answer_works_once(service):
    service.generate_captcha()
    service.verify(ANSWER)

    assert service.verify(ANSWER) is False


def test_a_wrong_guess_spends_the_image(service):
    """One attempt per image: a bot cannot keep guessing against it."""
    service.generate_captcha()
    service.verify("ABCDEF")

    assert service.verify(ANSWER) is False


def test_a_new_image_replaces_the_answer_of_the_last_one(request_context, monkeypatch):
    texts = iter(["AAAAAA", "BBBBBB"])
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: next(texts),
    )
    service = ImageCaptchaService()
    service.generate_captcha()
    service.generate_captcha()

    assert service.verify("AAAAAA") is False


def test_the_last_image_drawn_is_the_one_answered(request_context, monkeypatch):
    texts = iter(["AAAAAA", "BBBBBB"])
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_captcha_text",
        lambda self, length=TEXT_LENGTH: next(texts),
    )
    service = ImageCaptchaService()
    service.generate_captcha()
    service.generate_captcha()

    assert service.verify("BBBBBB") is True


def test_an_image_older_than_the_limit_is_refused(service, app):
    app.config["CAPTCHA_IMAGE_MAX_AGE"] = 60
    service.generate_captcha()
    session[SESSION_KEY]["issued"] -= 61

    assert service.verify(ANSWER) is False


def test_an_image_within_the_limit_is_accepted(service, app):
    app.config["CAPTCHA_IMAGE_MAX_AGE"] = 60
    service.generate_captcha()
    session[SESSION_KEY]["issued"] -= 59

    assert service.verify(ANSWER) is True


def test_the_limit_defaults_to_ten_minutes(service):
    assert service.max_age() == DEFAULT_MAX_AGE == 600


def test_an_answer_signed_with_another_key_is_refused(service, app):
    """The stored digest is keyed with SECRET_KEY, so a session forged
    without it never matches."""
    service.generate_captcha()
    app.secret_key = "another secret"

    assert service.verify(ANSWER) is False


@pytest.mark.parametrize(
    "stored",
    ["XK7Q2M", {"digest": "x"}, {"issued": 0}, {"digest": None, "issued": 0}],
)
def test_a_tampered_session_is_refused(service, stored):
    session[SESSION_KEY] = stored

    assert service.verify(ANSWER) is False


# ── The rest of the CaptchaService interface ────────────────────────────────


def test_it_is_always_enabled():
    assert ImageCaptchaService().enabled() is True


def test_the_script_comes_with_the_layout_not_with_the_page():
    assert ImageCaptchaService().script_tag() == ""


# ── The image as PNG bytes, and the recording ───────────────────────────────


def test_the_image_can_be_had_as_png_bytes(service):
    png = service.generate_image()

    assert png.startswith(b"\x89PNG")
    assert service.verify(ANSWER) is True


def test_the_recording_reads_digits_alone():
    """The voices the captcha package ships say the ten digits."""
    text = ImageCaptchaService().generate_audio_text(200)

    assert AUDIO_CHARACTERS == "0123456789"
    assert set(text) <= set(AUDIO_CHARACTERS)
    assert len(ImageCaptchaService().generate_audio_text()) == TEXT_LENGTH


def test_the_recording_is_a_wav_whose_digits_are_the_answer(
    request_context, monkeypatch
):
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_audio_text",
        lambda self, length=TEXT_LENGTH: "482913",
    )
    service = ImageCaptchaService()

    wav = service.generate_audio()

    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    assert service.verify("482913") is True


def test_the_recording_replaces_the_answer_of_the_image(service, monkeypatch):
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_audio_text",
        lambda self, length=TEXT_LENGTH: "482913",
    )
    service.generate_captcha()
    service.generate_audio()

    assert service.verify(ANSWER) is False


def test_the_session_never_holds_the_digits_in_the_clear(service, monkeypatch):
    monkeypatch.setattr(
        ImageCaptchaService,
        "generate_audio_text",
        lambda self, length=TEXT_LENGTH: "482913",
    )
    service.generate_audio()

    assert "482913" not in str(dict(session))


def test_the_alternative_is_the_recording_by_default(app, request_context):
    assert ImageCaptchaService().alternative() == "audio"
