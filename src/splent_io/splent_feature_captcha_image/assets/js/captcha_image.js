// The "New image" button of the image captcha widget.
//
// The widget comes with its first image, so this script only matters when
// the visitor asks for another one. The layout loads it on every page and
// it does nothing where no widget is drawn. Loading it twice is harmless:
// a button already wired is left alone.
(function () {
  "use strict";

  var PNG_DATA_URI = "data:image/png;base64,";

  function say(widget, key) {
    var status = widget.querySelector("[data-captcha-status]");
    if (status) {
      status.textContent = widget.getAttribute(key) || "";
    }
  }

  function reload(widget) {
    var url = widget.getAttribute("data-captcha-url");
    var image = widget.querySelector("[data-captcha-image]");
    var answer = widget.querySelector("[data-captcha-answer]");
    if (!url || !image) {
      return;
    }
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
          return;
        }
        if (dataUri.indexOf(PNG_DATA_URI) !== 0) {
          throw new Error("captcha: not an image");
        }
        image.src = dataUri;
        // A widget drawn past the budget came without an image.
        image.hidden = false;
        if (answer) {
          answer.value = "";
        }
        say(widget, "data-captcha-loaded");
      })
      .catch(function () {
        say(widget, "data-captcha-failed");
      });
  }

  function wire(widget) {
    var button = widget.querySelector("[data-captcha-reload]");
    if (!button || button.hasAttribute("data-captcha-wired")) {
      return;
    }
    button.setAttribute("data-captcha-wired", "");
    button.hidden = false;
    button.addEventListener("click", function () {
      reload(widget);
    });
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
  // or another page drew a new one). Ask for a fresh one.
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      widgets().forEach(reload);
    }
  });
})();
