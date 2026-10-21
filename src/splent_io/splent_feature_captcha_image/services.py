import base64
import hashlib
import hmac
import secrets
import time
from io import BytesIO

from flask import current_app, render_template, request, session, url_for
from markupsafe import Markup

from splent_io.splent_feature_captcha_image import throttle

# Visually unambiguous alphabet: no O/0, I/1 lookalikes.
ALLOWED_CHARACTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TEXT_LENGTH = 6
# The name of the box the widget draws, which the checks read back from the
# posted form.
FIELD_NAME = "captcha"
SESSION_KEY = "captcha_image"
# How long an image can be answered, in seconds, when the product does not
# say (CAPTCHA_IMAGE_MAX_AGE). Ten minutes is more than anyone needs to fill
# in one of the forms it protects, and it is also how long a solved image
# can be replayed with an old session cookie.
DEFAULT_MAX_AGE = 600
DATA_URI_PREFIX = "data:image/png;base64,"

# The forms this feature can check, by the name of their submitting signal
# (signup-submitting, contact-submitting, comment-submitting,
# careers-submitting). CAPTCHA_IMAGE_FORMS picks among them, all by default.
KNOWN_FORMS = ("signup", "contact", "comment", "careers")
DEFAULT_FORMS = KNOWN_FORMS

# The forms that draw the widget with captcha_widget(), by the folder of the
# template that calls it. The comment thread is comments/thread.html, drawn
# on other features' pages (a post, a project), so only its template tells
# it apart from a form of the product's own on the same page.
FORM_TEMPLATES = {
    "signup": "signup",
    "contact": "contact",
    "careers": "careers",
    "comments": "comment",
}

# The forms that have a page of their own, by the blueprint that serves it,
# for a widget drawn from a template not named above (a product's override
# under another name, a macro).
FORM_PAGES = {"signup": "signup", "contact": "contact", "careers": "careers"}


def protected_forms() -> tuple[str, ...]:
    """The forms whose submissions are checked (CAPTCHA_IMAGE_FORMS)."""
    forms = current_app.config.get("CAPTCHA_IMAGE_FORMS")
    if forms is None:
        return DEFAULT_FORMS
    if isinstance(forms, str):
        forms = forms.split(",")
    return tuple(str(name).strip().lower() for name in forms)


def is_protected(form: str) -> bool:
    return form in protected_forms()


def form_drawn_for(template: str | None = None) -> str | None:
    """The form a widget is drawn for, or None for one this feature does
    not know (a form of the product's own).

    Asked of the template that draws it first, then of the page.
    """
    form = FORM_TEMPLATES.get((template or "").partition("/")[0])
    return form or FORM_PAGES.get(request.blueprint or "")


def wanted_here(template: str | None = None) -> bool:
    """False for a form the product left out of CAPTCHA_IMAGE_FORMS, whose
    answer would never be checked. True for any other, a form of the
    product's own included.

    ``template`` is the name of the template that draws the widget.
    """
    form = form_drawn_for(template)
    return form is None or is_protected(form)


class ImageCaptchaService:
    """A captcha the product draws itself: an image of a few characters
    that the visitor types back.

    Registered under the generic ``CaptchaService`` name, next to recaptcha
    and cloudflare, with the same interface (enabled, widget, script_tag,
    verify), so a form that renders ``captcha_widget()`` works with any of
    them. It needs no keys and no third party.

    The answer is never kept in the clear. The session holds an HMAC of it,
    keyed with the app's SECRET_KEY, and the time the image was drawn. A
    product that keeps its sessions in the cookie hands that cookie to the
    visitor, and a plain answer there would be read back by any bot.
    """

    def enabled(self):
        return True

    def generate_captcha_text(self, length: int = TEXT_LENGTH) -> str:
        return "".join(secrets.choice(ALLOWED_CHARACTERS) for _ in range(length))

    def generate_captcha(self) -> str:
        """Draw a new image, remember its answer, and return it as a PNG
        data URI. The image drawn before it can no longer be answered."""
        # Imported here: the CLI container loads the app without this
        # feature's dependencies installed.
        from captcha.image import ImageCaptcha

        text = self.generate_captcha_text()
        session[SESSION_KEY] = {
            "digest": self._digest(text),
            "issued": int(time.time()),
        }
        buffered = BytesIO()
        ImageCaptcha().generate_image(text).save(buffered, format="PNG")
        encoded = base64.b64encode(buffered.getvalue()).decode("ascii")
        return f"{DATA_URI_PREFIX}{encoded}"

    def draw(self) -> tuple[str | None, int]:
        """A new image for this visitor, within their address's budget.

        ``(data URI, 0)`` when the image was drawn, and ``(None, seconds to
        wait)`` once the address has had CAPTCHA_IMAGE_MAX_IMAGES images in
        the window. A refused draw leaves the session as it was, so the
        image already on the page can still be answered.
        """
        wait = throttle.retry_after()
        if wait:
            return None, wait
        throttle.record()
        return self.generate_captcha(), 0

    def widget(self):
        """The box to type the characters in, the place of their image and
        a button that asks for another image.

        It comes without an image. Drawing one costs a read and a write in
        the product's database (the address's budget) and a write to the
        session, and a page with a form is viewed far more often than the
        form is filled in, by crawlers too. So the script the layout loads
        (assets/js/captcha_image.js) fetches the first image from
        /captcha/generate when the visitor focuses the box, and a page view
        draws nothing and writes nothing.

        One widget per page: each image drawn replaces the answer of the one
        before it.
        """
        return Markup(
            render_template(
                "captcha_image/widget.html",
                field_name=FIELD_NAME,
                length=TEXT_LENGTH,
                widget_id=f"captcha-image-{secrets.token_hex(4)}",
                reload_url=url_for("captcha_image.generate_captcha"),
            )
        )

    def script_tag(self):
        # The layout's scripts slot loads the script on every page (see
        # hooks.py), so a page that draws the widget needs nothing more.
        return Markup("")

    def verify(self, token, remoteip=None):
        """Whether ``token`` is the text of the last image drawn for this
        session, in capitals or not.

        One attempt per image: the answer is forgotten whether it matched or
        not, so a wrong guess cannot be followed by another one against the
        same image, and a right one cannot be used twice. An image older
        than CAPTCHA_IMAGE_MAX_AGE is refused, which also bounds how long a
        solved one can be replayed by a client that resends an old session
        cookie.
        """
        challenge = session.pop(SESSION_KEY, None)
        if not isinstance(challenge, dict):
            return False
        answer = (token or "").strip().upper()
        if not answer:
            return False
        issued = challenge.get("issued")
        if not isinstance(issued, int):
            return False
        age = time.time() - issued
        if age < 0 or age > self.max_age():
            return False
        expected = challenge.get("digest")
        if not isinstance(expected, str):
            return False
        return hmac.compare_digest(expected, self._digest(answer))

    def max_age(self) -> int:
        return current_app.config.get("CAPTCHA_IMAGE_MAX_AGE", DEFAULT_MAX_AGE)

    def _digest(self, text: str) -> str:
        key = current_app.secret_key or ""
        if isinstance(key, str):
            key = key.encode("utf-8")
        # The prefix keeps this digest apart from anything else the app
        # signs with the same key.
        message = f"captcha_image:{text}".encode("utf-8")
        return hmac.new(key, message, hashlib.sha256).hexdigest()
