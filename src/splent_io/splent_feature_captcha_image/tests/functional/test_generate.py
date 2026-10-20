"""/captcha/generate hands the widget's button a new image.

It answers with the image as a PNG data URI, as the monolith's endpoint did,
and never from a cache: each call replaces the answer the session holds, so
a cached image would be one nobody can answer.
"""

from splent_io.splent_feature_captcha_image.services import DATA_URI_PREFIX


def test_it_returns_a_png_data_uri(test_client):
    response = test_client.get("/captcha/generate")

    assert response.status_code == 200
    assert response.get_data(as_text=True).startswith(DATA_URI_PREFIX)


def test_it_is_never_cached(test_client):
    response = test_client.get("/captcha/generate")

    assert "no-store" in response.headers["Cache-Control"]


def test_it_is_text_not_an_image(test_client):
    """The script puts the text in the image's src, so it is sent as text."""
    response = test_client.get("/captcha/generate")

    assert response.mimetype == "text/plain"


def test_each_call_draws_a_new_image(test_client):
    first = test_client.get("/captcha/generate").get_data(as_text=True)
    second = test_client.get("/captcha/generate").get_data(as_text=True)

    assert first != second
