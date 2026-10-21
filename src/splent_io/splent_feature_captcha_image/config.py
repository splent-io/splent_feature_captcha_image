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

from splent_io.splent_feature_captcha_image.services import (
    DEFAULT_FORMS,
    DEFAULT_MAX_AGE,
    KNOWN_FORMS,
)
from splent_io.splent_feature_captcha_image.throttle import (
    DEFAULT_MAX_IMAGES,
    DEFAULT_WINDOW_SECONDS,
)

logger = logging.getLogger(__name__)


def inject_config(app):
    app.config.update(
        {
            # How long, in seconds, an image can be answered after it was
            # drawn. A form left open longer asks for a new image.
            "CAPTCHA_IMAGE_MAX_AGE": _seconds(
                os.getenv("CAPTCHA_IMAGE_MAX_AGE"), DEFAULT_MAX_AGE
            ),
            # The forms whose submissions are checked. A form left out goes
            # through without an answer, and its page draws no widget.
            "CAPTCHA_IMAGE_FORMS": _forms(os.getenv("CAPTCHA_IMAGE_FORMS")),
            # How many images one address can have drawn per window. 0
            # turns the budget off.
            "CAPTCHA_IMAGE_MAX_IMAGES": _count(
                os.getenv("CAPTCHA_IMAGE_MAX_IMAGES"), DEFAULT_MAX_IMAGES
            ),
            "CAPTCHA_IMAGE_WINDOW_SECONDS": _seconds(
                os.getenv("CAPTCHA_IMAGE_WINDOW_SECONDS"), DEFAULT_WINDOW_SECONDS
            ),
        }
    )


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


def _forms(value) -> list[str]:
    """The forms named in a comma separated list, in small letters.

    Unset or blank means every form this feature knows, since a captcha
    installed to protect nothing is more likely a typo than a wish. The
    brackets and quotes of a list written as in pyproject.toml are dropped.
    A name this feature does not know is kept, and logged, because it most
    likely means a form the product expected to be checked is not.
    """
    if value is None:
        return list(DEFAULT_FORMS)
    names = []
    for part in str(value).split(","):
        name = part.strip().strip("[]\"' ").lower()
        if name and name not in names:
            names.append(name)
    if not names:
        return list(DEFAULT_FORMS)
    unknown = [name for name in names if name not in KNOWN_FORMS]
    if unknown:
        logger.warning(
            "CAPTCHA_IMAGE_FORMS names %s, which captcha_image does not check. "
            "The forms it checks are %s.",
            ", ".join(unknown),
            ", ".join(KNOWN_FORMS),
        )
    return names
