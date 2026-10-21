// The images of the image captcha widget.
//
// The widget comes without an image: drawing one spends one of the
// address's budget of images and writes to the product's database and the
// session, and a page view (a crawler's, a visitor who never fills in the
// form) must cost neither. This script fetches the first image from
// /captcha/generate when the visitor focuses the answer box, and another
// one each time they press "New image". The layout loads it on every page
// and it does nothing where no widget is drawn. Loading it twice is
// harmless: a widget already wired is left alone.
(function () {
  "use strict";

  var PNG_DATA_URI = "data:image/png;base64,";

  function part(widget, name) {
    return widget.querySelector("[data-captcha-" + name + "]");
  }

  function say(widget, key) {
    var status = part(widget, "status");
    if (status) {
      status.textContent = widget.getAttribute(key) || "";
    }
  }

  function revealButton(widget) {
    var button = part(widget, "reload");
    if (button) {
      button.hidden = false;
    }
  }

  // "", "loading" or "ready": whether the widget has an image, and whether
  // one is on its way, so a box focused twice asks once.
  function state(widget) {
    return widget.getAttribute("data-captcha-state") || "";
  }

  function load(widget, replacing) {
    var url = widget.getAttribute("data-captcha-url");
    var image = part(widget, "image");
    if (!url || !image || state(widget) === "loading") {
      return;
    }
    var before = state(widget);
    widget.setAttribute("data-captcha-state", "loading");
    // Every call draws a new image and forgets the previous answer, so a
    // cached response would be an image nobody can answer any more.
    fetch(url, { cache: "no-store", credentials: "same-origin" })
      .then(function (response) {
        if (response.status === 429) {
          // The address has had its budget of images for now. The image
          // on the page, if there is one, can still be answered.
          say(widget, "data-captcha-limited");
          return null;
        }
        if (!response.ok) {
          throw new Error("captcha: " + response.status);
        }
        return response.text();
      })
      .then(function (dataUri) {
        if (dataUri === null) {
          widget.setAttribute("data-captcha-state", before);
          return;
        }
        if (dataUri.indexOf(PNG_DATA_URI) !== 0) {
          throw new Error("captcha: not an image");
        }
        image.src = dataUri;
        image.hidden = false;
        var hint = part(widget, "hint");
        if (hint) {
          hint.hidden = true;
        }
        // A new image is a new question. The first one leaves alone what
        // the visitor may have started typing while it arrived.
        var answer = part(widget, "answer");
        if (replacing && answer) {
          answer.value = "";
        }
        widget.setAttribute("data-captcha-state", "ready");
        say(widget, "data-captcha-loaded");
      })
      .catch(function () {
        widget.setAttribute("data-captcha-state", before);
        say(widget, "data-captcha-failed");
      })
      .then(function () {
        revealButton(widget);
      });
  }

  function firstImage(widget) {
    if (state(widget) === "") {
      load(widget, false);
    }
  }

  function wire(widget) {
    if (widget.hasAttribute("data-captcha-wired")) {
      return;
    }
    widget.setAttribute("data-captcha-wired", "");
    var answer = part(widget, "answer");
    var button = part(widget, "reload");
    var hint = part(widget, "hint");
    if (hint) {
      hint.hidden = false;
    }
    if (answer) {
      answer.addEventListener("focus", function () {
        firstImage(widget);
      });
      // Focused before this script ran (it loads deferred).
      if (document.activeElement === answer) {
        firstImage(widget);
      }
    }
    if (button) {
      button.addEventListener("click", function () {
        load(widget, true);
      });
    }
  }

  function widgets() {
    return Array.prototype.slice.call(
      document.querySelectorAll("[data-captcha-widget]")
    );
  }

  function init() {
    widgets().forEach(wire);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  // A page the browser restores from its back-forward cache shows the image
  // it had, whose answer the session may have dropped since (it was tried,
  // or another page drew a new one). Ask for a fresh one. A widget that had
  // none still waits for its box to be focused.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) {
      return;
    }
    widgets().forEach(function (widget) {
      if (state(widget) === "ready") {
        load(widget, true);
      }
    });
  });
})();
