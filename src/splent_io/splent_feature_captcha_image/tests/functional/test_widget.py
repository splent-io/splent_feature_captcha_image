"""The widget, and how a form that wants a captcha gets it.

captcha_image is one of the providers of CaptchaService, next to recaptcha
and cloudflare. A form draws whichever is installed with captcha_widget(),
so the image captcha has to answer the same calls.
"""

import re

import pytest

from splent_framework.hooks.template_hooks import get_template_hooks
from splent_framework.services.service_locator import get_service_class
from splent_io.splent_feature_captcha_image import inject_context_vars
from splent_io.splent_feature_captcha_image.hooks import captcha_image_scripts
from splent_io.splent_feature_captcha_image.services import (
    DATA_URI_PREFIX,
    FIELD_NAME,
    SESSION_KEY,
    ImageCaptchaService,
)


@pytest.fixture
def widget(test_client):
    with test_client.application.test_request_context():
        return str(ImageCaptchaService().widget())


def test_it_is_the_registered_captcha_service(test_app):
    assert get_service_class(test_app, "CaptchaService") is ImageCaptchaService


def test_templates_get_the_generic_captcha_helpers(test_app):
    with test_app.test_request_context():
        helpers = inject_context_vars(test_app)

        assert f'name="{FIELD_NAME}"' in str(helpers["captcha_widget"]())
        assert str(helpers["captcha_script"]()) == ""


def test_the_first_image_comes_with_the_page(widget):
    """No script and no second request needed to see it."""
    assert f'src="{DATA_URI_PREFIX}' in widget


def test_the_box_has_a_label(widget):
    box_id = re.search(rf'<input[^>]*\bname="{FIELD_NAME}"[^>]*>', widget, re.S)
    assert box_id
    found = re.search(r'\bid="([^"]+)"', box_id.group(0))
    assert found
    assert f'<label for="{found.group(1)}"' in widget


def test_the_image_has_alternative_text(widget):
    image = re.search(r"<img[^>]*>", widget, re.S).group(0)

    alt = re.search(r'\balt="([^"]*)"', image)
    assert alt and alt.group(1).strip()


def test_the_box_is_required_and_not_autofilled(widget):
    box = re.search(rf'<input[^>]*\bname="{FIELD_NAME}"[^>]*>', widget, re.S).group(0)

    assert "required" in box
    assert 'autocomplete="off"' in box


def test_the_widget_carries_no_inline_script(widget):
    """A product with a Content-Security-Policy blocks inline scripts."""
    assert "<script" not in widget
    assert not re.search(r"\son[a-z]+=", widget)


def test_two_widgets_never_share_an_id(test_client):
    with test_client.application.test_request_context():
        first = str(ImageCaptchaService().widget())
        second = str(ImageCaptchaService().widget())

    def box_id(html):
        box = re.search(rf'<input[^>]*\bname="{FIELD_NAME}"[^>]*>', html, re.S)
        return re.search(r'\bid="([^"]+)"', box.group(0)).group(1)

    assert box_id(first) != box_id(second)


def test_the_widget_speaks_the_visitors_language(test_client, test_app, monkeypatch):
    supported = list(test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "es" not in supported:
        monkeypatch.setitem(
            test_app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"]
        )
    with test_client.session_transaction() as session:
        session["locale"] = "es"

    html = test_client.get("/signup/").get_data(as_text=True)
    if "data-captcha-widget" not in html:
        pytest.skip("the product has no sign-up page to draw the widget on")

    assert "Caracteres de la imagen" in html


def test_the_layout_loads_the_script(test_app):
    assert captcha_image_scripts in get_template_hooks("layout.scripts")


def test_the_script_is_served_from_the_features_assets(test_client):
    with test_client.application.test_request_context():
        tag = captcha_image_scripts()
    src = re.search(r'src="([^"]+)"', tag).group(1)

    response = test_client.get(src)

    assert response.status_code == 200
    assert b"data-captcha-widget" in response.data


# ── Past the budget of images ───────────────────────────────────────────────


def _spend_the_budget(test_client, test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_MAX_IMAGES", 1)
    test_client.get("/captcha/generate")


def test_past_the_budget_the_widget_comes_without_an_image(
    test_client, test_app, monkeypatch
):
    _spend_the_budget(test_client, test_app, monkeypatch)

    # The address the test client sends from.
    with test_app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
        html = str(ImageCaptchaService().widget())

    image = re.search(r"<img[^>]*>", html, re.S).group(0)
    assert "src=" not in image
    assert re.search(r"\shidden\b", image)
    assert "Too many images" in html


def test_past_the_budget_the_page_still_renders(test_client, test_app, monkeypatch):
    """A comment form under a post must not take the post down with it."""
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page to draw the widget on")
    _spend_the_budget(test_client, test_app, monkeypatch)
    with test_client.session_transaction() as session:
        before = session.get(SESSION_KEY)

    response = test_client.get("/signup/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "data-captcha-widget" in html
    assert "Too many images" in html
    with test_client.session_transaction() as session:
        assert session.get(SESSION_KEY) == before


def test_the_script_knows_what_to_say_on_a_429(widget):
    assert "data-captcha-limited=" in widget


# ── Only where the answer is checked ────────────────────────────────────────


def test_the_helper_draws_nothing_on_the_page_of_a_form_left_out(test_app, monkeypatch):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page")
    monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_FORMS", ["contact"])

    with test_app.test_request_context("/signup/"):
        helpers = inject_context_vars(test_app)

        assert str(helpers["captcha_widget"]()) == ""


def test_the_helper_draws_the_widget_where_the_form_is_checked(test_app):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page")

    with test_app.test_request_context("/signup/"):
        helpers = inject_context_vars(test_app)

        assert "data-captcha-widget" in str(helpers["captcha_widget"]())
