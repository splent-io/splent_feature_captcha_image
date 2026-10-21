"""Anti-spam: check the image captcha on the forms that ask for one.

Listens to the ``*-submitting`` signals of signup, contact, comments and
careers. There is NO hard dependency on any of them: a signal whose producer
is not installed is never defined and its handler simply never runs.

Each handler first reads CAPTCHA_IMAGE_FORMS. For a form the product left
out it returns None, which lets the submission through, since the forms
only refuse on an explicit False. For a form that is checked it returns
False, which refuses the submission, unless the posted answer matches the
image drawn for this session.
"""

from splent_framework.signals.signal_utils import connect_signal


def _check(form_name, form, remoteip):
    from splent_io.splent_feature_captcha_image.services import (
        FIELD_NAME,
        ImageCaptchaService,
        is_protected,
    )

    if not is_protected(form_name):
        # Nothing to say about a form that is not checked. The image drawn
        # for another form, if any, stays answerable.
        return None
    token = form.get(FIELD_NAME) if form else None
    return ImageCaptchaService().verify(token, remoteip)


@connect_signal("signup-submitting", "splent_feature_captcha_image")
def validate_captcha_signup(sender, form=None, remoteip=None, **kwargs):
    return _check("signup", form, remoteip)


@connect_signal("contact-submitting", "splent_feature_captcha_image")
def validate_captcha_contact(sender, form=None, remoteip=None, **kwargs):
    return _check("contact", form, remoteip)


@connect_signal("comment-submitting", "splent_feature_captcha_image")
def validate_captcha_comment(sender, form=None, remoteip=None, **kwargs):
    return _check("comment", form, remoteip)


@connect_signal("careers-submitting", "splent_feature_captcha_image")
def validate_captcha_careers(sender, form=None, remoteip=None, **kwargs):
    return _check("careers", form, remoteip)
