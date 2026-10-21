from markupsafe import Markup
from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.services.service_locator import register_service, service_proxy

from splent_io.splent_feature_captcha_image.services import (
    ImageCaptchaService,
    wanted_on_this_page,
)

captcha_image_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_io.splent_feature_captcha_image.config import inject_config

    inject_config(app)
    # Registered under the GENERIC "CaptchaService" name so consumers stay
    # provider-agnostic. This is the image implementation of the 'captcha'
    # alternative, next to recaptcha and cloudflare. It composes with them
    # instead of refining either: a product installs one of the three.
    register_service(app, "CaptchaService", ImageCaptchaService)


def inject_context_vars(app):
    # Generic captcha helpers so templates work with any provider:
    #   {{ captcha_script() }}  (once on the page)
    #   {{ captcha_widget() }}  (inside the form)
    def captcha_widget():
        # Nothing on the page of a form the product left out of
        # CAPTCHA_IMAGE_FORMS: its answer would never be checked.
        if not wanted_on_this_page():
            return Markup("")
        return service_proxy("CaptchaService").widget()

    def captcha_script():
        return service_proxy("CaptchaService").script_tag()

    return {"captcha_widget": captcha_widget, "captcha_script": captcha_script}
