"""Template hooks for splent_feature_captcha_image.

- signup.form_fields: the widget on the sign-up page, whose answer the
  signup-submitting check in signals.py reads, unless the product left
  signup out of CAPTCHA_IMAGE_FORMS. The contact, comment and careers forms
  draw it themselves through captcha_widget().
- layout.scripts: the script that fetches the widget's images, the first
  when the visitor focuses the answer box and another for each press of
  "New image".
"""

from flask import url_for

from splent_framework.hooks.template_hooks import register_template_hook
from splent_io.splent_feature_captcha_image.services import (
    ImageCaptchaService,
    is_protected,
)


def signup_captcha():
    # A sign-up that is not checked asks for no answer.
    if not is_protected("signup"):
        return ""
    # This feature's own widget, not whichever CaptchaService is
    # registered: the check on signup-submitting is this feature's too, and
    # the two must agree on what was drawn.
    return ImageCaptchaService().widget()


def captcha_image_scripts():
    src = url_for("captcha_image.assets", subfolder="js", filename="captcha_image.js")
    return f'<script src="{src}" defer></script>'


# Late in the slot, so the check sits last, right above the button, after
# any field another feature adds.
register_template_hook("signup.form_fields", signup_captcha, order=900)
register_template_hook("layout.scripts", captcha_image_scripts)
