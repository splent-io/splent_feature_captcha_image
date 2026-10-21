from flask import make_response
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
        # The widget says the same when it comes without an image
        # (templates/captcha_image/widget.html).
        message = _(
            "Too many images have been asked for from your connection. Wait "
            "a few minutes and try again."
        )
        response = make_response(message, 429)
        response.headers["Retry-After"] = str(wait)
    else:
        response = make_response(image)
    response.mimetype = "text/plain"
    response.headers["Cache-Control"] = "no-store"
    return response
