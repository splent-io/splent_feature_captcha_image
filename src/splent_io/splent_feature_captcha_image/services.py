import base64
import hashlib
import hmac
import secrets
import time
from io import BytesIO

from flask import current_app, render_template, session, url_for
from markupsafe import Markup

from splent_io.splent_feature_captcha import CaptchaService
from splent_io.splent_feature_captcha_image import throttle

# Visually unambiguous alphabet: no O/0, I/1 lookalikes.
ALLOWED_CHARACTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TEXT_LENGTH = 6
# The name of the box the widget draws, which captcha reads the answer from
# in the posted form.
FIELD_NAME = "captcha"
SESSION_KEY = "captcha_image"
# How long an image can be answered, in seconds, when the product does not
# say (CAPTCHA_IMAGE_MAX_AGE). Ten minutes is more than anyone needs to fill
# in one of the forms it protects, and it is also how long a solved image
# can be replayed with an old session cookie.
DEFAULT_MAX_AGE = 600
DATA_URI_PREFIX = "data:image/png;base64,"
# What the widget offers, next to the image, to a visitor who cannot see it
# (CAPTCHA_IMAGE_ALTERNATIVE). "audio" reads a few digits out, which are
# typed in the same box, and "none" offers nothing.
ALTERNATIVES = ("audio", "none")
DEFAULT_ALTERNATIVE = "audio"
# The voices the captcha package ships say the ten digits and nothing else.
AUDIO_CHARACTERS = "0123456789"


class ImageCaptchaService(CaptchaService):
    """A captcha the product draws itself: an image of a few characters
    that the visitor types back, or a few digits read out for a visitor who
    cannot see the image.

    The image provider of captcha, next to recaptcha and cloudflare. It
    implements captcha's CaptchaService, and captcha draws its widget on the
    forms it protects (CAPTCHA_PROTECTED_FORMS) and asks verify() for their
    answers. It needs no keys and no third party.

    The answer is never kept in the clear. The session holds an HMAC of it,
    keyed with the app's SECRET_KEY, and the time it was drawn. A
    product that keeps its sessions in the cookie hands that cookie to the
    visitor, and a plain answer there would be read back by any bot.
    """

    field_name = FIELD_NAME

    def enabled(self):
        return True

    def generate_captcha_text(self, length: int = TEXT_LENGTH) -> str:
        return "".join(secrets.choice(ALLOWED_CHARACTERS) for _ in range(length))

    def generate_audio_text(self, length: int = TEXT_LENGTH) -> str:
        return "".join(secrets.choice(AUDIO_CHARACTERS) for _ in range(length))

    def generate_image(self) -> bytes:
        """Draw a new image, remember its answer, and return it as PNG
        bytes. The image or the audio drawn before it can no longer be
        answered."""
        # Imported here: the CLI container loads the app without this
        # feature's dependencies installed.
        from captcha.image import ImageCaptcha

        text = self.generate_captcha_text()
        self._remember(text)
        buffered = BytesIO()
        ImageCaptcha().generate_image(text).save(buffered, format="PNG")
        return buffered.getvalue()

    def generate_captcha(self) -> str:
        """Draw a new image, remember its answer, and return it as a PNG
        data URI, which the widget's script puts in its picture."""
        encoded = base64.b64encode(self.generate_image()).decode("ascii")
        return f"{DATA_URI_PREFIX}{encoded}"

    def generate_audio(self) -> bytes:
        """Read a few new digits out, remember them as the answer, and
        return the recording as WAV bytes. Like a new image, it replaces the
        answer of what was drawn before it."""
        from captcha.audio import AudioCaptcha

        text = self.generate_audio_text()
        self._remember(text)
        return bytes(AudioCaptcha().generate(text))

    def draw(self, make=None) -> tuple[str | bytes | None, int]:
        """A new challenge for this visitor, within their address's budget.

        ``make`` draws it: ``generate_captcha`` (the default, a data URI),
        ``generate_image`` or ``generate_audio``. ``(what it drew, 0)`` when
        it was drawn, and ``(None, seconds to wait)`` once the address has
        had CAPTCHA_IMAGE_MAX_IMAGES images and recordings in the window. A
        refused draw leaves the session as it was, so what is already on the
        page can still be answered.
        """
        wait = throttle.retry_after()
        if wait:
            return None, wait
        throttle.record()
        return (make or self.generate_captcha)(), 0

    def alternative(self) -> str:
        """What the widget offers to a visitor who cannot see the image
        (CAPTCHA_IMAGE_ALTERNATIVE), one of ALTERNATIVES."""
        return current_app.config.get("CAPTCHA_IMAGE_ALTERNATIVE", DEFAULT_ALTERNATIVE)

    def widget(self):
        """The box to type the characters in, the place of their image, a
        button that asks for another image and, unless the product turned
        it off, one that reads digits out instead.

        It comes without an image. Drawing one costs a read and a write in
        the product's database (the address's budget) and a write to the
        session, and a page with a form is viewed far more often than the
        form is filled in, by crawlers too. So the script the layout loads
        (assets/js/captcha_image.js) fetches the first image from
        /captcha/generate when the visitor focuses the box, and a page view
        draws nothing and writes nothing.

        Without JavaScript the picture is an image served by URL,
        /captcha/image, that only a browser without scripts loads, and the
        recording a link to /captcha/audio. A browser that runs scripts
        never asks for either, since it skips what <noscript> holds.

        One widget per page: each image or recording drawn replaces the
        answer of the one before it.
        """
        audio = self.alternative() == "audio"
        return Markup(
            render_template(
                "captcha_image/widget.html",
                field_name=FIELD_NAME,
                length=TEXT_LENGTH,
                widget_id=f"captcha-image-{secrets.token_hex(4)}",
                reload_url=url_for("captcha_image.generate_captcha"),
                image_url=url_for("captcha_image.image"),
                audio_url=url_for("captcha_image.audio") if audio else None,
            )
        )

    def script_tag(self):
        # The layout's scripts slot loads the script on every page (see
        # hooks.py), so a page that draws the widget needs nothing more.
        return Markup("")

    def verify(self, token, remoteip=None):
        """Whether ``token`` is the text of the last image drawn for this
        session, in capitals or not, or the digits of the last recording.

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

    def _remember(self, text: str) -> None:
        """Keep the answer of what was just drawn, and forget the last."""
        session[SESSION_KEY] = {
            "digest": self._digest(text),
            "issued": int(time.time()),
        }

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
