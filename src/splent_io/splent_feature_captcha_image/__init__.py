from splent_framework.blueprints.base_blueprint import create_blueprint

from splent_io.splent_feature_captcha import register_captcha_provider
from splent_io.splent_feature_captcha_image.services import ImageCaptchaService

captcha_image_bp = create_blueprint(__name__)


def init_feature(app):
    # The image provider of captcha, next to recaptcha and cloudflare. It
    # composes with them instead of refining either: a product installs one
    # of the three. captcha draws its widget on the forms it protects
    # (CAPTCHA_PROTECTED_FORMS) and asks it to verify their answers.
    register_captcha_provider(app, ImageCaptchaService)


def inject_context_vars(app):
    # captcha_widget() and captcha_script() are captcha's, the same for
    # every provider.
    return {}
