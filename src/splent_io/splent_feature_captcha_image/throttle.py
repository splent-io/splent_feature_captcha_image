"""The budget of images one address can have drawn in a window.

Neither the widget nor /captcha/image and /captcha/audio ask who the visitor
is, and every image or recording costs a few milliseconds of drawing and a
write to the visitor's session. Without a budget one client could keep a worker busy drawing and,
with server-side sessions, fill their store with sessions it never comes back
to.

The budget is per address (``request.remote_addr``), not per session. A
client that drops its cookie starts a new session with every request, so a
budget per session would never be spent. Behind a reverse proxy the address
is the proxy's unless the product sets SPLENT_TRUSTED_PROXIES, as for every
other limit per address. The default sits far above what the people behind
one campus or office address ask for in a window (a sign-up draws one image,
two or three after a refused attempt or a new image), because a spent budget
refuses every one of them.

The count is the framework's (splent_framework.ratelimit), shared by every
worker in the table the product counts in (auth's, when it has auth), and
in each worker without one.
"""

from __future__ import annotations

from flask import current_app
from splent_framework.ratelimit import SharedThrottle, client_ip

#: Images one address can have drawn per window (CAPTCHA_IMAGE_MAX_IMAGES).
#: 0 turns the budget off.
DEFAULT_MAX_IMAGES = 300
#: The window the budget is counted over, in seconds
#: (CAPTCHA_IMAGE_WINDOW_SECONDS).
DEFAULT_WINDOW_SECONDS = 600
#: Keeps these counts apart from every other budget of the product.
NAMESPACE = "captcha_image.images"

_throttle = SharedThrottle(NAMESPACE, DEFAULT_MAX_IMAGES, DEFAULT_WINDOW_SECONDS)


def _shared_throttle():
    return _throttle


def _budget():
    throttle = _shared_throttle()
    if throttle is not None:
        # Read on every call, so the budget is the current app's. config.py
        # has made both whole numbers.
        throttle.max_attempts = current_app.config.get(
            "CAPTCHA_IMAGE_MAX_IMAGES", DEFAULT_MAX_IMAGES
        )
        throttle.window_seconds = current_app.config.get(
            "CAPTCHA_IMAGE_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS
        )
    return throttle


def retry_after() -> int:
    """Seconds before this visitor's address can have another image drawn,
    or 0 when it can now."""
    throttle = _budget()
    if throttle is None:
        return 0
    return throttle.retry_after(client_ip())


def take() -> int:
    """Count one image for this visitor's address and answer 0, or the
    seconds to wait when it has had its budget."""
    throttle = _budget()
    if throttle is None:
        return 0
    return throttle.take(client_ip())
