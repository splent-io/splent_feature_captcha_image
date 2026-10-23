"""The widget in Chrome, with JavaScript and without.

Run with:  splent feature:test splent_feature_captcha_image --e2e

What the script promises cannot be read in its source: that the first image
comes by URL when the box is focused, that a new image replaces the
recording, and above all that the recording is asked for once, however
often it is replayed or rewound, since each request draws new digits.
Without JavaScript the image has to load with the page and the recording
has to be a download, which the visitor's own player replays from the file.

The browser counts its own requests (the Resource Timing entries), so the
tests need nothing from the server but the sign-up page of the product
under test. A product that does not draw this widget there, or draws one
from before the recording, skips them.
"""

import os

import pytest
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from splent_framework.environment.host import get_host_for_selenium_testing
from splent_framework.selenium.common import close_driver, initialize_driver

WAIT = 20


def _without_javascript():
    """Chrome with JavaScript turned off. initialize_driver takes no options,
    so this builds the driver as it does, on the grid when one is set."""
    options = webdriver.ChromeOptions()
    options.add_experimental_option(
        "prefs", {"profile.managed_default_content_settings.javascript": 2}
    )
    grid = os.getenv("SELENIUM_GRID_URL")
    if grid:
        driver = webdriver.Remote(command_executor=grid, options=options)
    else:
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager

        driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()), options=options
        )
    driver.set_page_load_timeout(30)
    return driver


@pytest.fixture
def browser():
    driver = initialize_driver()
    try:
        yield driver
    finally:
        close_driver(driver)


@pytest.fixture
def browser_without_javascript():
    driver = _without_javascript()
    try:
        yield driver
    finally:
        driver.quit()


def _widget(driver, needs_recording=True):
    """The widget on the sign-up page, or a skip when the product draws
    none there."""
    driver.get(f"{get_host_for_selenium_testing()}/signup/")
    driver.implicitly_wait(0)
    try:
        widget = driver.find_element(By.CSS_SELECTOR, "[data-captcha-widget]")
    except NoSuchElementException:
        pytest.skip("the product draws no image captcha on its sign-up page")
    if needs_recording and not widget.get_attribute("data-captcha-audio-url"):
        pytest.skip("the widget offers no recording (CAPTCHA_IMAGE_ALTERNATIVE)")
    return widget


def _part(widget, name):
    return widget.find_element(By.CSS_SELECTOR, f"[data-captcha-{name}]")


def _state(widget):
    return widget.get_attribute("data-captcha-state") or ""


def _requests(driver, path):
    """How many times the page asked the server for ``path``."""
    return driver.execute_script(
        "var path = arguments[0];"
        "return performance.getEntriesByType('resource')"
        ".filter(function (e) { return e.name.indexOf(path) !== -1; })"
        ".length;",
        path,
    )


# ── With JavaScript ─────────────────────────────────────────────────────────


def test_the_first_image_comes_by_url_when_the_box_is_focused(browser):
    widget = _widget(browser, needs_recording=False)
    assert _requests(browser, "/captcha/image") == 0
    assert not _part(widget, "image").is_displayed()

    _part(widget, "answer").click()
    WebDriverWait(browser, WAIT).until(lambda d: _state(widget) == "ready")

    image = _part(widget, "image")
    assert image.is_displayed()
    assert "/captcha/image?n=" in image.get_attribute("src")
    assert browser.execute_script("return arguments[0].naturalWidth", image) > 0
    assert _requests(browser, "/captcha/image") == 1


def test_a_new_image_asks_a_new_address(browser):
    widget = _widget(browser, needs_recording=False)
    _part(widget, "answer").click()
    WebDriverWait(browser, WAIT).until(lambda d: _state(widget) == "ready")
    first = _part(widget, "image").get_attribute("src")
    _part(widget, "answer").send_keys("abc")

    _part(widget, "reload").click()
    WebDriverWait(browser, WAIT).until(
        lambda d: _part(widget, "image").get_attribute("src") != first
    )

    assert _requests(browser, "/captcha/image") == 2
    assert _part(widget, "answer").get_attribute("value") == ""


def test_the_recording_is_asked_for_once_however_often_it_is_played(browser):
    widget = _widget(browser)
    _part(widget, "answer").send_keys("abc")

    _part(widget, "listen").click()
    WebDriverWait(browser, WAIT).until(lambda d: _state(widget) == "audio")
    audio = _part(widget, "audio")
    WebDriverWait(browser, WAIT).until(
        lambda d: d.execute_script("return arguments[0].readyState", audio) >= 1
    )
    assert audio.is_displayed()
    assert audio.get_attribute("src").startswith("blob:")
    assert _part(widget, "answer").get_attribute("value") == ""
    assert browser.execute_script("return arguments[0].duration", audio) > 1

    # Played, rewound and played again, muted so no gesture is needed.
    browser.execute_script(
        "var a = arguments[0]; a.muted = true; a.currentTime = 0;"
        "return a.play().then(function () { a.currentTime = 1; a.pause();"
        " a.currentTime = 0; return a.play(); }).catch(function () {});",
        audio,
    )

    assert _requests(browser, "/captcha/audio") == 1
    # Focusing the box to type the digits does not load an image over them.
    images = _requests(browser, "/captcha/image")
    _part(widget, "answer").click()
    assert _state(widget) == "audio"
    assert _requests(browser, "/captcha/image") == images


def test_a_new_image_after_listening_puts_the_recording_away(browser):
    widget = _widget(browser)
    _part(widget, "listen").click()
    WebDriverWait(browser, WAIT).until(lambda d: _state(widget) == "audio")

    _part(widget, "reload").click()
    WebDriverWait(browser, WAIT).until(lambda d: _state(widget) == "ready")

    assert not _part(widget, "audio").is_displayed()
    assert _part(widget, "image").is_displayed()


# ── Without JavaScript ──────────────────────────────────────────────────────


def test_without_javascript_the_image_loads_with_the_page(
    browser_without_javascript,
):
    driver = browser_without_javascript
    widget = _widget(driver, needs_recording=False)

    shown = [
        image
        for image in widget.find_elements(By.TAG_NAME, "img")
        if image.is_displayed()
    ]

    assert len(shown) == 1
    assert shown[0].get_attribute("src").endswith("/captcha/image")
    assert driver.execute_script("return arguments[0].naturalWidth", shown[0]) > 0
    # The buttons work through the script, so none is shown.
    assert not [
        b for b in widget.find_elements(By.TAG_NAME, "button") if b.is_displayed()
    ]


def test_without_javascript_the_recording_is_a_download(browser_without_javascript):
    widget = _widget(browser_without_javascript)

    link = widget.find_element(By.CSS_SELECTOR, "a[href$='/captcha/audio']")

    assert link.is_displayed()
    assert link.get_attribute("download")
    assert not link.get_attribute("target")
