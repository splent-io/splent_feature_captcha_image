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

import os

from splent_io.splent_feature_captcha_image.services import DEFAULT_MAX_AGE


def inject_config(app):
    app.config.update(
        {
            # How long, in seconds, an image can be answered after it was
            # drawn. A form left open longer asks for a new image.
            "CAPTCHA_IMAGE_MAX_AGE": _seconds(
                os.getenv("CAPTCHA_IMAGE_MAX_AGE"), DEFAULT_MAX_AGE
            ),
        }
    )


def _seconds(value, default: int) -> int:
    """A positive whole number of seconds, or the default when it is unset,
    blank, zero, negative or not a number. A typo in a .env must not stop
    the app starting, nor refuse every answer."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default
