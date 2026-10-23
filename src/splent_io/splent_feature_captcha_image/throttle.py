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

The count is auth's SharedThrottle, the one its login form counts failures
with, kept in the product's database so that every worker shares it. auth
is optional here. With an auth older than 1.19.0, or none at all, there is
no budget: the log says so once and images are drawn as they were before.
"""

from __future__ import annotations

import importlib
import logging
import threading

from flask import current_app, request

logger = logging.getLogger(__name__)

#: Images one address can have drawn per window (CAPTCHA_IMAGE_MAX_IMAGES).
#: 0 turns the budget off.
DEFAULT_MAX_IMAGES = 300
#: The window the budget is counted over, in seconds
#: (CAPTCHA_IMAGE_WINDOW_SECONDS).
DEFAULT_WINDOW_SECONDS = 600
#: Keeps these counts apart from the login form's in auth's table.
NAMESPACE = "captcha_image.images"

_lock = threading.Lock()
_throttle = None
_looked_up = False


def _build():
    try:
        # importlib rather than an import statement, because auth is an
        # optional dependency of this feature (requires.features_optional)
        # and an import statement would make the contract list it as a
        # required one.
        module = importlib.import_module("splent_io.splent_feature_auth.throttle")
        # SharedThrottle is new in auth 1.19.0. An older auth has no such
        # module (ImportError) or one without the class (AttributeError),
        # and either way images are drawn without a budget instead of the
        # app failing.
        shared_throttle = module.SharedThrottle
    except (ImportError, AttributeError):
        logger.warning(
            "captcha_image draws images without a budget per address: it "
            "counts with splent_feature_auth's SharedThrottle, which needs "
            "auth 1.19.0 or later."
        )
        return None
    return shared_throttle(NAMESPACE, DEFAULT_MAX_IMAGES, DEFAULT_WINDOW_SECONDS)


def _shared_throttle():
    """auth's SharedThrottle for this feature, or None without one. Looked
    up on first use, when every feature of the product has loaded."""
    global _throttle, _looked_up
    if not _looked_up:
        with _lock:
            if not _looked_up:
                _throttle = _build()
                _looked_up = True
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


def _address() -> str:
    return request.remote_addr or ""


def retry_after() -> int:
    """Seconds before this visitor's address can have another image drawn,
    or 0 when it can now."""
    throttle = _budget()
    if throttle is None:
        return 0
    return throttle.retry_after(_address())


def record() -> None:
    """Count one image drawn for this visitor's address.

    auth's throttle calls each entry a failure, since that is what its login
    form counts. Here each one is an image.
    """
    throttle = _budget()
    if throttle is not None:
        throttle.record_failure(_address())
