from flask import make_response

from splent_io.splent_feature_captcha_image import captcha_image_bp
from splent_io.splent_feature_captcha_image.services import ImageCaptchaService


@captcha_image_bp.route("/captcha/generate", methods=["GET"])
def generate_captcha():
    """A new image for the widget's button, as a PNG data URI.

    Each call draws a new image and forgets the previous answer, so the
    response must never come from a cache: an old image would be one whose
    answer the session no longer holds. The widget only calls this when the
    visitor asks for another image, since the first one comes with the page.
    """
    response = make_response(ImageCaptchaService().generate_captcha())
    response.mimetype = "text/plain"
    response.headers["Cache-Control"] = "no-store"
    return response
