"""Template hooks for splent_feature_captcha_image.

- layout.scripts: the script that loads the widget's images, the first
  when the visitor focuses the answer box and another for each press of
  "New image", and fetches the recording for "Listen instead".

The widget itself is drawn by captcha, in the slots of the forms it
protects and through captcha_widget(), whichever provider is installed.
"""

from flask import url_for

from splent_framework.hooks.template_hooks import register_template_hook


def captcha_image_scripts():
    src = url_for("captcha_image.assets", subfolder="js", filename="captcha_image.js")
    return f'<script src="{src}" defer></script>'


register_template_hook("layout.scripts", captcha_image_scripts)
