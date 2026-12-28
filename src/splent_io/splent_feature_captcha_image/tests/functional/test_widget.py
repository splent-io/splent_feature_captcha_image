"""The widget, and how a form that wants a captcha gets it.

captcha_image is one of the providers of captcha, next to recaptcha and
cloudflare. A form draws whichever is installed with captcha's
captcha_widget(), so the image captcha has to answer the same calls.
"""

import re

import pytest
from flask import session
from jinja2 import DictLoader

from splent_framework.hooks.template_hooks import get_template_hooks
from splent_framework.services.service_locator import get_service_class
from splent_io.splent_feature_captcha import inject_context_vars
from splent_io.splent_feature_captcha_image import throttle
from splent_io.splent_feature_captcha_image.hooks import captcha_image_scripts
from splent_io.splent_feature_captcha_image.services import (
    FIELD_NAME,
    SESSION_KEY,
    ImageCaptchaService,
)


@pytest.fixture(autouse=True)
def signup_protected(test_app, monkeypatch):
    """The sign-up asks for an answer, whatever the product chose. A test
    that wants other forms says so."""
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["signup"])


@pytest.fixture
def widget(test_client):
    with test_client.application.test_request_context():
        return str(ImageCaptchaService().widget())


def test_it_is_the_registered_captcha_service(test_app):
    assert get_service_class(test_app, "CaptchaService") is ImageCaptchaService


def test_captchas_helpers_draw_this_widget(test_app):
    with test_app.test_request_context():
        helpers = inject_context_vars(test_app)

        assert f'name="{FIELD_NAME}"' in str(helpers["captcha_widget"]())
        assert str(helpers["captcha_script"]()) == ""


def test_the_widget_comes_without_an_image(widget):
    """The script loads the first one when the visitor focuses the box."""
    image = re.search(r"<img[^>]*>", widget, re.S).group(0)

    assert "data:image" not in widget
    assert "src=" not in image
    assert re.search(r"\shidden\b", image)
    assert "data-captcha-url=" in widget
    assert "data-captcha-answer" in widget


@pytest.fixture
def counted(monkeypatch):
    """Every read and write of the budget, which lives in the database."""
    calls = []
    monkeypatch.setattr(throttle, "retry_after", lambda: calls.append("read") or 0)
    monkeypatch.setattr(throttle, "take", lambda: calls.append("write") or 0)
    return calls


def test_drawing_the_widget_reads_and_writes_nothing(test_client, counted):
    with test_client.application.test_request_context():
        ImageCaptchaService().widget()

        assert SESSION_KEY not in session
    assert counted == []


def test_a_page_view_spends_no_budget(test_client, test_app, counted):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page to draw the widget on")

    html = test_client.get("/signup/").get_data(as_text=True)

    assert "data-captcha-widget" in html
    assert counted == []
    with test_client.session_transaction() as stored:
        assert SESSION_KEY not in stored


def test_page_views_leave_the_whole_budget_to_the_form(
    test_client, test_app, monkeypatch
):
    """A crawler that views the page again and again spends nothing."""
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page to draw the widget on")
    monkeypatch.setitem(test_app.config, "CAPTCHA_IMAGE_MAX_IMAGES", 1)

    for _ in range(3):
        assert test_client.get("/signup/").status_code == 200

    assert test_client.get("/captcha/image").status_code == 200


def _script(test_client):
    with test_client.application.test_request_context():
        src = re.search(r'src="([^"]+)"', captcha_image_scripts()).group(1)
    return test_client.get(src).get_data(as_text=True)


def test_the_script_loads_the_first_image_when_the_box_is_focused(test_client):
    script = _script(test_client)

    assert 'addEventListener("focus"' in script
    assert "data-captcha-url" in script


def test_the_script_loads_the_image_by_url_not_as_a_data_uri(test_client):
    """A Content-Security-Policy then needs no data: images."""
    script = _script(test_client)

    assert "new Image()" in script
    assert "data:image" not in script


def test_the_script_asks_with_head_why_an_image_did_not_arrive(test_client):
    """An image cannot tell a spent budget (429) from a failure."""
    script = _script(test_client)

    assert 'method: "HEAD"' in script
    assert "data-captcha-limited" in script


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
    test_client.get("/captcha/image")


def test_past_the_budget_the_page_still_renders(test_client, test_app, monkeypatch):
    """A comment form under a post must not take the post down with it."""
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page to draw the widget on")
    _spend_the_budget(test_client, test_app, monkeypatch)
    with test_client.session_transaction() as stored:
        before = stored.get(SESSION_KEY)

    response = test_client.get("/signup/")

    assert response.status_code == 200
    assert "data-captcha-widget" in response.get_data(as_text=True)
    assert test_client.get("/captcha/image").status_code == 429
    with test_client.session_transaction() as stored:
        assert stored.get(SESSION_KEY) == before


def test_the_script_knows_what_to_say_on_a_429(widget):
    assert "data-captcha-limited=" in widget


# ── Only where the answer is checked ────────────────────────────────────────


def test_the_helper_draws_nothing_on_the_page_of_a_form_left_out(test_app, monkeypatch):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page")
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["contact"])

    with test_app.test_request_context("/signup/"):
        helpers = inject_context_vars(test_app)

        assert str(helpers["captcha_widget"]()) == ""


def test_the_helper_draws_the_widget_where_the_form_is_checked(test_app):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product has no sign-up page")

    with test_app.test_request_context("/signup/"):
        helpers = inject_context_vars(test_app)

        assert "data-captcha-widget" in str(helpers["captcha_widget"]())


# ── The comment thread, drawn on other features' pages ──────────────────────


def _render(test_app, template, path="/"):
    """``template`` drawing the widget as a feature's own template does."""
    env = test_app.jinja_env.overlay(
        loader=DictLoader({template: "{{ captcha_widget() }}"})
    )
    with test_app.test_request_context(path):
        helpers = inject_context_vars(test_app)
        return env.get_template(template).render(**helpers)


def test_a_comment_thread_left_out_draws_nothing(test_app, monkeypatch, counted):
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["signup"])

    assert _render(test_app, "comments/thread.html").strip() == ""


def test_a_comment_thread_that_is_checked_draws_the_widget(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["comment"])

    assert "data-captcha-widget" in _render(test_app, "comments/thread.html")


def test_a_form_of_the_products_own_draws_the_widget(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "CAPTCHA_PROTECTED_FORMS", ["signup"])

    assert "data-captcha-widget" in _render(test_app, "home/index.html")
