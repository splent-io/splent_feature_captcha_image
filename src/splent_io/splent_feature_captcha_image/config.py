"""
captcha_image feature configuration.

Reads this feature's environment variables into Flask app.config, which is
what templates and services see.

Every variable read here belongs under [tool.splent.config] in
pyproject.toml as well, with the same default. That block is how a product
learns the knob exists and what happens if it leaves it alone, and the two
disagreeing means behaviour depends on whether product:env --merge has run.

To regenerate from source code: splent feature:inject-config splent_feature_captcha_image
"""

import logging
import os

from splent_io.splent_feature_captcha.config import SETTING as PROTECTED_FORMS
from splent_io.splent_feature_captcha.config import parse_forms
from splent_io.splent_feature_captcha.services import DEFAULT_FORMS
from splent_io.splent_feature_captcha_image.services import (
    ALTERNATIVES,
    DEFAULT_ALTERNATIVE,
    DEFAULT_MAX_AGE,
)
from splent_io.splent_feature_captcha_image.throttle import (
    DEFAULT_MAX_IMAGES,
    DEFAULT_WINDOW_SECONDS,
)

logger = logging.getLogger(__name__)

#: The setting this feature read the forms it checked from, before captcha
#: owned that choice as CAPTCHA_PROTECTED_FORMS. 0.2 still hands it over to
#: captcha, with a warning, and the next minor stops reading it.
OLD_FORMS = "CAPTCHA_IMAGE_FORMS"


def inject_config(app):
    app.config.update(
        {
            # How long, in seconds, an image can be answered after it was
            # drawn. A form left open longer asks for a new image.
            "CAPTCHA_IMAGE_MAX_AGE": _seconds(
                os.getenv("CAPTCHA_IMAGE_MAX_AGE"), DEFAULT_MAX_AGE
            ),
            # How many images one address can have drawn per window. 0
            # turns the budget off.
            "CAPTCHA_IMAGE_MAX_IMAGES": _count(
                os.getenv("CAPTCHA_IMAGE_MAX_IMAGES"), DEFAULT_MAX_IMAGES
            ),
            "CAPTCHA_IMAGE_WINDOW_SECONDS": _seconds(
                os.getenv("CAPTCHA_IMAGE_WINDOW_SECONDS"), DEFAULT_WINDOW_SECONDS
            ),
            # What the widget offers to a visitor who cannot see the image:
            # digits read out ("audio") or nothing ("none").
            "CAPTCHA_IMAGE_ALTERNATIVE": _alternative(
                os.getenv("CAPTCHA_IMAGE_ALTERNATIVE")
            ),
        }
    )
    _hand_over_the_old_forms(app)


def _hand_over_the_old_forms(app):
    """Read CAPTCHA_IMAGE_FORMS, which a product may still set, as captcha's
    CAPTCHA_PROTECTED_FORMS, and say it is obsolete.

    product:env --merge writes captcha's default (the sign-up alone) into
    the product's .env, so a CAPTCHA_PROTECTED_FORMS that holds that default
    may well be no choice at all, and the old list wins over it. One that
    holds anything else is the product's choice, and the old list is
    ignored. A value the product's config.py chose wins over both, since
    the framework keeps it over a feature's.
    """
    old = os.getenv(OLD_FORMS)
    if old is None or not old.strip():
        return
    # captcha loads first and has read its setting already. Without it yet,
    # the environment says what it will read.
    current = app.config.get(PROTECTED_FORMS)
    if current is None:
        current = os.getenv(PROTECTED_FORMS) or None
    if current is not None and parse_forms(current) != list(DEFAULT_FORMS):
        logger.warning(
            "%s is obsolete and ignored: %s chooses the forms the captcha "
            "checks. Remove %s from the product's configuration.",
            OLD_FORMS,
            PROTECTED_FORMS,
            OLD_FORMS,
        )
        return
    forms = parse_forms(old, setting=OLD_FORMS)
    logger.warning(
        "%s is obsolete: captcha_image reads it as %s = %s for now, and stops "
        "reading it in its next minor version. Name the forms in %s instead.",
        OLD_FORMS,
        PROTECTED_FORMS,
        forms,
        PROTECTED_FORMS,
    )
    app.config[PROTECTED_FORMS] = forms


def _whole_number(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _seconds(value, default: int) -> int:
    """A positive whole number of seconds, or the default when it is unset,
    blank, zero, negative or not a number. A typo in a .env must not stop
    the app starting, nor refuse every answer."""
    number = _whole_number(value)
    return number if number is not None and number > 0 else default


def _count(value, default: int) -> int:
    """A whole number of zero or more, or the default when it is unset,
    blank, negative or not a number."""
    number = _whole_number(value)
    return number if number is not None and number >= 0 else default


def _alternative(value) -> str:
    """One of ALTERNATIVES, or the default when it is unset, blank or a word
    this feature does not know, which is logged. An image with no
    alternative shuts out whoever cannot see it, so a typo must not do that
    without a word."""
    name = (value or "").strip().strip("\"'").lower()
    if not name:
        return DEFAULT_ALTERNATIVE
    if name not in ALTERNATIVES:
        logger.warning(
            "CAPTCHA_IMAGE_ALTERNATIVE is %s, which captcha_image does not "
            "offer. It offers %s, and %s is used.",
            name,
            ", ".join(ALTERNATIVES),
            DEFAULT_ALTERNATIVE,
        )
        return DEFAULT_ALTERNATIVE
    return name
