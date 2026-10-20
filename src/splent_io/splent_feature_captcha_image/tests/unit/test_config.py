"""CAPTCHA_IMAGE_MAX_AGE reaches app.config as a positive number of seconds.

A typo in a .env must not stop the app starting, and a zero or a negative
value would refuse every answer, so anything that is not a positive whole
number falls back to the default.
"""

import pytest
from flask import Flask

from splent_io.splent_feature_captcha_image.config import inject_config
from splent_io.splent_feature_captcha_image.services import DEFAULT_MAX_AGE


def _configured(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("CAPTCHA_IMAGE_MAX_AGE", raising=False)
    else:
        monkeypatch.setenv("CAPTCHA_IMAGE_MAX_AGE", value)
    app = Flask(__name__)
    inject_config(app)
    return app.config["CAPTCHA_IMAGE_MAX_AGE"]


def test_unset_is_the_default(monkeypatch):
    assert _configured(monkeypatch, None) == DEFAULT_MAX_AGE


@pytest.mark.parametrize("value, seconds", [("600", 600), (" 90 ", 90)])
def test_a_whole_number_is_taken(monkeypatch, value, seconds):
    assert _configured(monkeypatch, value) == seconds


@pytest.mark.parametrize("value", ["", "ten minutes", "0", "-5", "1.5"])
def test_anything_else_is_the_default(monkeypatch, value):
    assert _configured(monkeypatch, value) == DEFAULT_MAX_AGE
