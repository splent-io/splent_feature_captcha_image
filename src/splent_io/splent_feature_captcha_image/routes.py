from flask import render_template
from splent_io.splent_feature_captcha_image import captcha_image_bp


@captcha_image_bp.route("/captcha_image", methods=["GET"])
def index():
    return render_template("captcha_image/index.html")
