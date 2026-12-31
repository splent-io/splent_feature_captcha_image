"""The visitor's side of the captcha: the challenge their session holds and
the widget their page draws."""

import secrets

from flask import render_template, session, url_for
from markupsafe import Markup


def keep_in_session(key: str, challenge: dict) -> None:
    session[key] = challenge


def take_from_session(key: str):
    """What the session held under ``key``, which it forgets."""
    return session.pop(key, None)


def draw_widget(field_name: str, length: int, audio: bool) -> Markup:
    return Markup(
        render_template(
            "captcha_image/widget.html",
            field_name=field_name,
            length=length,
            widget_id=f"captcha-image-{secrets.token_hex(4)}",
            image_url=url_for("captcha_image.image"),
            audio_url=url_for("captcha_image.audio") if audio else None,
        )
    )
