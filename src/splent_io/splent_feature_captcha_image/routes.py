from flask import abort, make_response
from flask_babel import gettext as _

from splent_io.splent_feature_captcha_image import captcha_image_bp
from splent_io.splent_feature_captcha_image.services import ImageCaptchaService


@captcha_image_bp.route("/captcha/generate", methods=["GET"])
def generate_captcha():
    """A new image for the widget's button, as a PNG data URI.

    Each call draws a new image and forgets the previous answer, so the
    response must never come from a cache: an old image would be one whose
    answer the session no longer holds. The widget comes without an image
    and calls this for its first one when the visitor focuses the answer
    box, and again for each "New image", so a page view draws nothing.

    It needs no account, so each address has a budget of images per window
    (CAPTCHA_IMAGE_MAX_IMAGES, CAPTCHA_IMAGE_WINDOW_SECONDS). Past it the
    answer is 429 with Retry-After, and the session is not touched.
    """
    image, wait = ImageCaptchaService().draw()
    if image is None:
        return _limited(wait)
    return _fresh(make_response(image), "text/plain")


@captcha_image_bp.route("/captcha/image", methods=["GET"])
def image():
    """A new image, as the PNG itself, for a browser without JavaScript.

    The widget puts it in <noscript>, which a browser that runs scripts
    skips, so they keep fetching /captcha/generate when the box is focused
    and a page view still draws nothing for them. The rest is as there: a
    new answer each time, never cached, from the same budget.
    """
    service = ImageCaptchaService()
    png, wait = service.draw(service.generate_image)
    if png is None:
        return _limited(wait)
    return _fresh(make_response(png), "image/png")


@captcha_image_bp.route("/captcha/audio", methods=["GET"])
def audio():
    """A few digits read out, as a WAV, for a visitor who cannot see the
    image. They are typed in the same box, and they replace the answer of
    the image, as a new image does.

    The widget's "Listen" button fetches it, and without JavaScript a link
    opens it. It comes from the same budget, and 404 when the product turned
    the alternative off (CAPTCHA_IMAGE_ALTERNATIVE = "none").
    """
    service = ImageCaptchaService()
    if service.alternative() != "audio":
        abort(404)
    wav, wait = service.draw(service.generate_audio)
    if wav is None:
        return _limited(wait)
    return _fresh(make_response(wav), "audio/wav")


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
