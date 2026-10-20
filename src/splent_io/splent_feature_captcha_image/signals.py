"""Anti-spam: check the image captcha on the forms that ask for one.

Listens to the ``*-submitting`` signals of signup, contact, comments and
careers. There is NO hard dependency on any of them: a signal whose producer
is not installed is never defined and its handler simply never runs.

Each handler returns False, which refuses the submission, unless the posted
answer matches the image drawn for this session.
"""

from splent_framework.signals.signal_utils import connect_signal


def _answer_is_right(form, remoteip):
    from splent_io.splent_feature_captcha_image.services import (
        FIELD_NAME,
        ImageCaptchaService,
    )

    token = form.get(FIELD_NAME) if form else None
    return ImageCaptchaService().verify(token, remoteip)


@connect_signal("signup-submitting", "splent_feature_captcha_image")
def validate_captcha_signup(sender, form=None, remoteip=None, **kwargs):
    return _answer_is_right(form, remoteip)


@connect_signal("contact-submitting", "splent_feature_captcha_image")
def validate_captcha_contact(sender, form=None, remoteip=None, **kwargs):
    return _answer_is_right(form, remoteip)


@connect_signal("comment-submitting", "splent_feature_captcha_image")
def validate_captcha_comment(sender, form=None, remoteip=None, **kwargs):
    return _answer_is_right(form, remoteip)


@connect_signal("careers-submitting", "splent_feature_captcha_image")
def validate_captcha_careers(sender, form=None, remoteip=None, **kwargs):
    return _answer_is_right(form, remoteip)
