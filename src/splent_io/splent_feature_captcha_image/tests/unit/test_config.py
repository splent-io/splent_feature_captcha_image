"""This feature's settings reach app.config in a form the code can trust.

A typo in a .env must not stop the app starting, and a value that would
refuse every answer or open every form is replaced by the default.
"""

import logging

import pytest
from flask import Flask

from splent_io.splent_feature_captcha.config import inject_config as captchas_config
from splent_io.splent_feature_captcha_image.config import inject_config
from splent_io.splent_feature_captcha_image.services import DEFAULT_MAX_AGE
from splent_io.splent_feature_captcha_image.throttle import (
    DEFAULT_MAX_IMAGES,
    DEFAULT_WINDOW_SECONDS,
)

SETTINGS = (
    "CAPTCHA_IMAGE_MAX_AGE",
    "CAPTCHA_IMAGE_MAX_IMAGES",
    "CAPTCHA_IMAGE_WINDOW_SECONDS",
    "CAPTCHA_IMAGE_ALTERNATIVE",
    "CAPTCHA_IMAGE_FORMS",
    "CAPTCHA_PROTECTED_FORMS",
)


def _configured(monkeypatch, name, value):
    for setting in SETTINGS:
        monkeypatch.delenv(setting, raising=False)
    if value is not None:
        monkeypatch.setenv(name, value)
    app = Flask(__name__)
    inject_config(app)
    return app.config[name]


# ── CAPTCHA_IMAGE_MAX_AGE ───────────────────────────────────────────────────


def test_unset_is_the_default(monkeypatch):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_AGE", None) == DEFAULT_MAX_AGE


def test_an_image_can_be_answered_for_ten_minutes_by_default(monkeypatch):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_AGE", None) == 600


@pytest.mark.parametrize("value, seconds", [("600", 600), (" 90 ", 90)])
def test_a_whole_number_is_taken(monkeypatch, value, seconds):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_AGE", value) == seconds


@pytest.mark.parametrize("value", ["", "ten minutes", "0", "-5", "1.5"])
def test_anything_else_is_the_default(monkeypatch, value):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_AGE", value) == DEFAULT_MAX_AGE


# ── CAPTCHA_IMAGE_MAX_IMAGES and CAPTCHA_IMAGE_WINDOW_SECONDS ───────────────


def test_the_budget_defaults_to_three_hundred_images_in_ten_minutes(monkeypatch):
    images = _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_IMAGES", None)
    window = _configured(monkeypatch, "CAPTCHA_IMAGE_WINDOW_SECONDS", None)

    assert (images, window) == (DEFAULT_MAX_IMAGES, DEFAULT_WINDOW_SECONDS)
    assert (images, window) == (300, 600)


@pytest.mark.parametrize("value, images", [("50", 50), (" 7 ", 7), ("0", 0)])
def test_a_budget_of_zero_or_more_is_taken(monkeypatch, value, images):
    """0 turns the budget off."""
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_IMAGES", value) == images


@pytest.mark.parametrize("value", ["", "many", "-1", "2.5"])
def test_any_other_budget_is_the_default(monkeypatch, value):
    images = _configured(monkeypatch, "CAPTCHA_IMAGE_MAX_IMAGES", value)

    assert images == DEFAULT_MAX_IMAGES


@pytest.mark.parametrize("value, seconds", [("60", 60), ("0", 600), ("x", 600)])
def test_the_window_is_a_positive_number_of_seconds(monkeypatch, value, seconds):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_WINDOW_SECONDS", value) == seconds


# ── CAPTCHA_IMAGE_ALTERNATIVE ───────────────────────────────────────────────


def test_the_recording_is_offered_by_default(monkeypatch):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_ALTERNATIVE", None) == "audio"


@pytest.mark.parametrize(
    "value, alternative",
    [("audio", "audio"), ("none", "none"), (" None ", "none"), ('"audio"', "audio")],
)
def test_an_alternative_it_offers_is_taken(monkeypatch, value, alternative):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_ALTERNATIVE", value) == alternative


@pytest.mark.parametrize("value", ["", "   "])
def test_a_blank_alternative_is_the_default(monkeypatch, value):
    assert _configured(monkeypatch, "CAPTCHA_IMAGE_ALTERNATIVE", value) == "audio"


def test_an_alternative_it_does_not_offer_is_the_default_and_logged(
    monkeypatch, caplog
):
    """An image with no alternative shuts out whoever cannot see it, so a
    typo must not do that."""
    with caplog.at_level(logging.WARNING):
        alternative = _configured(monkeypatch, "CAPTCHA_IMAGE_ALTERNATIVE", "nnone")

    assert alternative == "audio"
    assert "CAPTCHA_IMAGE_ALTERNATIVE is nnone" in caplog.text


# ── CAPTCHA_IMAGE_FORMS, handed over to captcha ─────────────────────────────


def _forms(monkeypatch, old=None, protected=None, config=None):
    """CAPTCHA_PROTECTED_FORMS once captcha and this feature have loaded,
    in that order, as the product's load order puts them."""
    for setting in SETTINGS:
        monkeypatch.delenv(setting, raising=False)
    if old is not None:
        monkeypatch.setenv("CAPTCHA_IMAGE_FORMS", old)
    if protected is not None:
        monkeypatch.setenv("CAPTCHA_PROTECTED_FORMS", protected)
    app = Flask(__name__)
    if config is not None:
        app.config["CAPTCHA_PROTECTED_FORMS"] = config
    captchas_config(app)
    inject_config(app)
    return app.config["CAPTCHA_PROTECTED_FORMS"]


def test_the_feature_reads_the_forms_from_captcha_alone(monkeypatch):
    app = Flask(__name__)
    for setting in SETTINGS:
        monkeypatch.delenv(setting, raising=False)

    inject_config(app)

    assert "CAPTCHA_IMAGE_FORMS" not in app.config
    assert "CAPTCHA_PROTECTED_FORMS" not in app.config


def test_without_the_old_setting_captcha_decides(monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        forms = _forms(monkeypatch, protected="signup,contact")

    assert forms == ["signup", "contact"]
    assert "CAPTCHA_IMAGE_FORMS" not in caplog.text


def test_the_old_setting_is_read_as_captchas(monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        forms = _forms(monkeypatch, old="signup,comment")

    assert forms == ["signup", "comment"]
    assert "CAPTCHA_IMAGE_FORMS is obsolete" in caplog.text
    assert "CAPTCHA_PROTECTED_FORMS" in caplog.text


def test_the_old_setting_wins_over_captchas_default(monkeypatch):
    """product:env --merge writes captcha's default into every product's
    .env, so the default there is no choice of the product's."""
    assert _forms(monkeypatch, old="contact", protected="signup") == ["contact"]


def test_a_list_chosen_in_captchas_setting_wins(monkeypatch, caplog):
    with caplog.at_level(logging.WARNING):
        forms = _forms(monkeypatch, old="contact", protected="signup,reset")

    assert forms == ["signup", "reset"]
    assert "CAPTCHA_IMAGE_FORMS is obsolete and ignored" in caplog.text


def test_a_list_the_products_config_chose_wins(monkeypatch):
    assert _forms(monkeypatch, old="contact", config=["reset"]) == ["reset"]


@pytest.mark.parametrize("old", ["", "   "])
def test_a_blank_old_setting_is_no_setting(monkeypatch, caplog, old):
    with caplog.at_level(logging.WARNING):
        forms = _forms(monkeypatch, old=old)

    assert forms == ["signup"]
    assert "CAPTCHA_IMAGE_FORMS" not in caplog.text


def test_a_form_the_old_setting_names_wrongly_is_logged_under_its_name(
    monkeypatch, caplog
):
    with caplog.at_level(logging.WARNING):
        forms = _forms(monkeypatch, old="signup,comments")

    assert forms == ["signup", "comments"]
    assert "CAPTCHA_IMAGE_FORMS names comments" in caplog.text
