# splent_feature_captcha_image

The `captcha_image` feature of a [SPLENT](https://splent.io) product line.

An image captcha the product draws itself. The visitor sees a few distorted
characters and types them back. It needs no keys, no account with anybody and
no request to a third party, so it works offline, behind a firewall and in
development without any setup.

It is one of the three providers of `CaptchaService`, next to
`splent_feature_recaptcha` (Google reCAPTCHA) and `splent_feature_cloudflare`
(Turnstile). A product installs one of them. They answer the same calls, so a
form that asks for a captcha works with whichever is installed.

A SPLENT feature is a Python package that a product composes with others.
Its models, routes, services, templates and hooks are registered when the
product starts. What this feature provides and requires is listed in the
`[tool.splent.contract]` section of `pyproject.toml`, which
`splent feature:contract --write` keeps in sync with the source.

## The forms it protects

It protects every form below that the product installs and names in
`CAPTCHA_IMAGE_FORMS` (all four by default), and none of them is required.

| Form | Its name in `CAPTCHA_IMAGE_FORMS` | Where the widget is drawn | The check |
|---|---|---|---|
| Sign-up (`signup`) | `signup` | This feature fills the `signup.form_fields` slot | `signup-submitting` |
| Contact (`contact`) | `contact` | The form calls `captcha_widget()` | `contact-submitting` |
| Comments (`comments`) | `comment` | The form calls `captcha_widget()` | `comment-submitting` |
| Careers (`careers`) | `careers` | The form calls `captcha_widget()` | `careers-submitting` |

A check returns `False` unless the posted answer matches the image drawn for
the visitor's session, and the form then refuses the submission. A form whose
feature is not installed never sends its signal, and its check never runs.

Protecting the sign-up needs the signup released with this version, the
first that opens the `signup.form_fields` slot and sends `signup-submitting`.
An older signup (0.2.0 and before) has neither, so its form draws no widget
and every sign-up goes through unchecked. Nothing in the log says so, since
nothing is ever asked of this feature.

A form left out of `CAPTCHA_IMAGE_FORMS` is not checked. Its check returns
`None`, which lets the submission through, and it leaves the image drawn for
another form answerable. Its widget is not drawn either. The comment thread
sits on other features' pages (a post, a project), so `captcha_widget()`
tells it apart by the template that calls it, `comments/thread.html`. A form
of the product's own draws the widget whatever the setting says.

```toml
[tool.splent.config]
# Only the sign-up asks for an answer.
CAPTCHA_IMAGE_FORMS = ["signup"]
```

## How an answer is checked

1. The widget comes without an image. When the visitor selects the box,
   `assets/js/captcha_image.js` fetches one from `/captcha/generate`. The
   session keeps an HMAC of its text, keyed with `SECRET_KEY`, and the time
   it was drawn. The text itself is never stored.
2. The visitor types the characters in the box, in capitals or not.
3. On submit, the check takes the stored answer out of the session and
   compares it with what was typed.

| Case | Result |
|---|---|
| The right characters, in any case and with spaces around them | Accepted |
| Wrong characters, an empty box, or no image drawn for this session | Refused |
| The same answer a second time | Refused, an image is answered once |
| A second guess after a wrong one | Refused, the wrong guess spent the image |
| An image older than `CAPTCHA_IMAGE_MAX_AGE` | Refused |

A refused form comes back with the widget, and a new image arrives when the
visitor selects the box again. The "New image" button asks
`/captcha/generate` for another one, and the image it replaces can no longer
be answered.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `CAPTCHA_IMAGE_MAX_AGE` | `600` | Seconds an image can be answered after it was drawn. A value that is not a positive whole number falls back to the default |
| `CAPTCHA_IMAGE_FORMS` | `["signup", "contact", "comment", "careers"]` | The forms whose submissions are checked, by the name of their signal. Blank means all four, and a name the feature does not know is logged |
| `CAPTCHA_IMAGE_MAX_IMAGES` | `300` | Images one address can have drawn per window, counting the widget's first image and every "New image". `0` turns the budget off |
| `CAPTCHA_IMAGE_WINDOW_SECONDS` | `600` | The window that budget is counted over |

```toml
[tool.splent.config]
CAPTCHA_IMAGE_MAX_AGE = 300
CAPTCHA_IMAGE_MAX_IMAGES = 100
```

## What an image costs

Every image drawn costs some drawing, a write to the visitor's session and
two statements on the product's database, in auth's throttle table. A
`SELECT` reads what is left of the address's budget and an `INSERT` counts
the image. A refused image costs the `SELECT` alone, and without auth's
throttle (see below) there are no statements at all.

A page view costs none of it. The widget comes without an image and draws
the first one only when the visitor selects the box, so a crawler, or a
visitor who reads the page and never fills in the form, spends no budget
and writes nothing.

## How many images an address can ask for

`/captcha/generate` needs no account, so each address has a budget,
`CAPTCHA_IMAGE_MAX_IMAGES` images in `CAPTCHA_IMAGE_WINDOW_SECONDS`.

| Past the budget | What happens |
|---|---|
| `GET /captcha/generate` | `429` with `Retry-After` and a short message, and the session is left alone |
| A page with the widget | The page renders as usual. When the visitor selects the box the widget says why no image comes, and the box or the button can fetch one once the budget allows it |

The budget is counted per address, never per session, because a client that
drops its cookie gets a new session with every request. The address is
`request.remote_addr`, so a product behind a reverse proxy sets
`SPLENT_TRUSTED_PROXIES`, as for auth's login throttle. The default sits far
above what a classroom or an office behind one address asks for, because a
spent budget refuses everyone behind it.

The count lives in auth's throttle table, so every worker of the product
shares it. It needs `splent_feature_auth` 1.19.0 or later. With an older auth,
or none, images are drawn without a budget and the log says so once.

## Draw it on a form of your own

A template calls the two helpers every captcha provider gives it, and a check
listens to the form's submitting signal.

```html
<form method="post">
  ...
  {% if captcha_widget is defined %}
    {{ captcha_script() }}
    {{ captcha_widget() }}
  {% endif %}
  <button type="submit">Send</button>
</form>
```

`captcha_script()` returns nothing with this provider, because the layout's
`layout.scripts` slot already loads `assets/js/captcha_image.js`. The call is
still worth keeping, since recaptcha and cloudflare need it.

The widget posts its answer as `captcha`. A route that checks it itself goes
through the service locator, so it keeps working with the other providers.

```python
from flask import request
from splent_framework.services.service_locator import service_proxy

captcha = service_proxy("CaptchaService")

if not captcha.verify(request.form.get("captcha"), request.remote_addr):
    ...
```

## The endpoint

| Route | Answer |
|---|---|
| `GET /captcha/generate` | A new image as a `data:image/png;base64,...` text, sent with `Cache-Control: no-store`. `429` with `Retry-After` past the address's budget |

Every image it draws replaces the answer the session holds. The widget calls
it when the visitor first selects the box and for every "New image", never
on page load.

## Accessibility

The widget is a labelled group with a visible label on the box, alternative
text on the image and a line of help tied to the box with
`aria-describedby`. The image arrives when the box gets the focus, by
keyboard or by pointer, and a polite live region says so. The button is
announced as controlling the image. It has no inline script and no inline
event handler, so it works under a strict `Content-Security-Policy` once
`img-src` allows `data:` images and `connect-src` allows the product itself.

Without JavaScript there is no image, so the form cannot be answered, and
the widget says that it needs JavaScript.

An image captcha cannot be solved by someone who cannot see it. A product
whose visitors include blind people should prefer one of the other
providers, or offer another way to get an account.

## Change how it looks

The widget is `templates/captcha_image/widget.html`, with Bootstrap class
names that the admin shell styles natively and the public theme styles
itself. A product that wants other markup puts its own
`captcha_image/widget.html` in `src/<product>/templates/`. It keeps the
`data-captcha-*` attributes, which the script looks for, and posts the answer
as `captcha`.

## Special cases

- One widget per page. Each widget drawn replaces the answer of the one
  before it, so with two on a page only the last can be answered.
- Single use depends on where the sessions live. With server-side sessions
  (`session_redis`, `session_filesystem`) a spent image is gone. With the
  default cookie session, a client can resend an old cookie together with an
  answer it already knows. `CAPTCHA_IMAGE_MAX_AGE` bounds how long that
  works.
- A browser that restores a page from its back-forward cache would show an
  image already spent. The script asks for a new one when that happens, and
  a widget that had no image yet waits for its box to be selected.

## Use it in a product

```bash
splent feature:add splent_feature_captcha_image
```

## Develop

```bash
splent feature:test splent_feature_captcha_image
splent feature:contract splent_feature_captcha_image
```

## Release

```bash
splent feature:release splent_feature_captcha_image --dry-run --bump patch
splent feature:release splent_feature_captcha_image
```

The first command rehearses the release and changes nothing. The second
publishes it to the git forge and to PyPI, and a PyPI version is permanent.
