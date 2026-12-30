from flask import abort, make_response, request
from flask_babel import gettext as _

from splent_io.splent_feature_captcha_image import captcha_image_bp, throttle
from splent_io.splent_feature_captcha_image.services import ImageCaptchaService
from splent_framework.front import guarded_form


@captcha_image_bp.route("/captcha/image", methods=["GET"])
@guarded_form
def image():
    """A new image, as the PNG itself, served by URL like any other image.

    The widget comes without one. Its script points the picture here when
    the visitor focuses the answer box, and again for each "New image", so
    a page view draws nothing. A browser without JavaScript loads it from
    the widget's <noscript> with the page.

    Each request draws a new image and forgets the previous answer, so the
    response must never come from a cache: an old image would be one whose
    answer the session no longer holds. It needs no account, so each
    address has a budget of images per window (CAPTCHA_IMAGE_MAX_IMAGES,
    CAPTCHA_IMAGE_WINDOW_SECONDS). Past it the answer is 429 with
    Retry-After, and the session is not touched.

    HEAD draws nothing (see _budget_only).
    """
    if request.method == "HEAD":
        return _budget_only("image/png")
    service = ImageCaptchaService()
    png, wait = service.draw(service.generate_image)
    if png is None:
        return _limited(wait)
    return _fresh(make_response(png), "image/png")


@captcha_image_bp.route("/captcha/audio", methods=["GET"])
@guarded_form
def audio():
    """A few digits read out, as a WAV, for a visitor who cannot see the
    image. They are typed in the same box, and they replace the answer of
    the image, as a new image does.

    The widget's "Listen instead" button fetches it whole and plays it from
    memory, and without JavaScript a link downloads it, so a player that
    seeks or replays never asks again and draws new digits. It comes from
    the same budget, and 404 when the product turned the alternative off
    (CAPTCHA_IMAGE_ALTERNATIVE = "none"). HEAD draws nothing.
    """
    service = ImageCaptchaService()
    if service.alternative() != "audio":
        abort(404)
    if request.method == "HEAD":
        return _budget_only("audio/wav")
    wav, wait = service.draw(service.generate_audio)
    if wav is None:
        return _limited(wait)
    return _fresh(make_response(wav), "audio/wav")


def _budget_only(mimetype: str):
    """What a HEAD request gets: whether the address can have one drawn
    now (200) or has had its budget (429 with Retry-After), and nothing
    drawn, counted or stored.

    Flask answers HEAD with the GET view, which would draw a new challenge
    and replace the answer on the page. A link checker or a prefetch must
    not do that, and the widget's script asks this way why an image did not
    arrive, which an image cannot tell it.
    """
    wait = throttle.retry_after()
    if wait:
        return _limited(wait)
    return _fresh(make_response(b""), mimetype)


def _limited(wait: int):
    """429 for an address past its budget, with when to come back."""
    # The widget says the same when it comes without an image
    # (templates/captcha_image/widget.html).
    message = _(
        "Too many images have been asked for from your connection. Wait "
        "a few minutes and try again."
    )
    response = make_response(message, 429)
    response.headers["Retry-After"] = str(wait)
    return _fresh(response, "text/plain")


def _fresh(response, mimetype: str):
    """Each response is a new answer, which a cache would hand out again."""
    response.mimetype = mimetype
    response.headers["Cache-Control"] = "no-store"
    return response
