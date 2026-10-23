// The images of the image captcha widget.
//
// The widget comes without an image: drawing one spends one of the
// address's budget of images and writes to the product's database and the
// session, and a page view (a crawler's, a visitor who never fills in the
// form) must cost neither. This script loads the first image from
// /captcha/image, by URL like any other image, when the visitor focuses
// the answer box, and another one each time they press "New image".
// "Listen instead" fetches a few digits read out from /captcha/audio, for
// a visitor who cannot see the image, and plays them. Whatever was drawn
// last, an image or a recording, is the one to answer. The layout loads it
// on every page and it does nothing where no widget is drawn. Loading it
// twice is harmless: a widget already wired is left alone.
(function () {
  "use strict";

  // The attributes a new picture takes over from the one it replaces.
  var PICTURE = ["id", "class", "width", "height", "alt"];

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

  // A new question, an image or a recording, leaves nothing of the answer
  // typed for the one before it.
  function clearAnswer(widget) {
    var answer = part(widget, "answer");
    if (answer) {
      answer.value = "";
    }
  }

  function stopAudio(widget) {
    var audio = part(widget, "audio");
    if (audio && !audio.hidden) {
      audio.pause();
      audio.hidden = true;
    }
  }

  // "", "loading", "ready" or "audio": whether the widget has an image or a
  // recording, and whether one is on its way, so a box focused twice asks
  // once and a box focused after listening does not ask for an image.
  function state(widget) {
    return widget.getAttribute("data-captcha-state") || "";
  }

  // Every request draws a new image and forgets the previous answer, so
  // each one asks for an address of its own: one the browser has seen
  // could come back from its memory, an image nobody can answer any more.
  function fresh(url) {
    var nonce = Date.now().toString(36) + Math.random().toString(36).slice(2);
    return url + (url.indexOf("?") === -1 ? "?" : "&") + "n=" + nonce;
  }

  // An image that does not arrive says nothing of why. A HEAD request asks
  // the same address, which draws nothing for it, whether the address has
  // had its budget of images (429). The image on the page, if there is one,
  // can still be answered either way.
  function explain(widget, url) {
    var failed = function () {
      say(widget, "data-captcha-failed");
    };
    if (!window.fetch) {
      failed();
      return;
    }
    fetch(url, { method: "HEAD", cache: "no-store", credentials: "same-origin" })
      .then(function (response) {
        if (response.status === 429) {
          say(widget, "data-captcha-limited");
        } else {
          failed();
        }
      })
      .catch(failed);
  }

  function load(widget, replacing) {
    var url = widget.getAttribute("data-captcha-url");
    var image = part(widget, "image");
    if (!url || !image || state(widget) === "loading") {
      return;
    }
    var before = state(widget);
    widget.setAttribute("data-captcha-state", "loading");
    // The new image loads in a picture of its own and takes the place of
    // the one on the page once it has arrived, so one that fails leaves the
    // page as it was.
    var next = new Image();
    next.onload = function () {
      PICTURE.forEach(function (name) {
        if (image.hasAttribute(name)) {
          next.setAttribute(name, image.getAttribute(name));
        }
      });
      next.setAttribute("data-captcha-image", "");
      image.parentNode.replaceChild(next, image);
      var hint = part(widget, "hint");
      if (hint) {
        hint.hidden = true;
      }
      // The recording, if there was one, can no longer be answered.
      stopAudio(widget);
      // A new image is a new question. The first one leaves alone what
      // the visitor may have started typing while it arrived.
      if (replacing) {
        clearAnswer(widget);
      }
      widget.setAttribute("data-captcha-state", "ready");
      say(widget, "data-captcha-loaded");
      revealButton(widget);
    };
    next.onerror = function () {
      widget.setAttribute("data-captcha-state", before);
      explain(widget, url);
      revealButton(widget);
    };
    next.src = fresh(url);
  }

  // A few digits read out, for a visitor who cannot see the image. The
  // recording is fetched whole and played from memory, so the player never
  // asks the server again (to seek, to replay), which would draw new digits
  // each time.
  function listen(widget, play) {
    var url = widget.getAttribute("data-captcha-audio-url");
    var audio = part(widget, "audio");
    if (!url || !audio || state(widget) === "loading") {
      return;
    }
    var before = state(widget);
    widget.setAttribute("data-captcha-state", "loading");
    fetch(url, { cache: "no-store", credentials: "same-origin" })
      .then(function (response) {
        if (response.status === 429) {
          say(widget, "data-captcha-limited");
          return null;
        }
        if (!response.ok) {
          throw new Error("captcha: " + response.status);
        }
        return response.blob();
      })
      .then(function (recording) {
        if (recording === null) {
          widget.setAttribute("data-captcha-state", before);
          return;
        }
        if (audio.src && audio.src.indexOf("blob:") === 0) {
          URL.revokeObjectURL(audio.src);
        }
        audio.src = URL.createObjectURL(recording);
        audio.hidden = false;
        // The image, if there was one, can no longer be answered.
        var image = part(widget, "image");
        if (image) {
          image.hidden = true;
        }
        var hint = part(widget, "hint");
        if (hint) {
          hint.hidden = true;
        }
        clearAnswer(widget);
        widget.setAttribute("data-captcha-state", "audio");
        say(widget, "data-captcha-recorded");
        if (play) {
          var playing = audio.play();
          if (playing && playing.catch) {
            // A browser that refuses to play without a gesture leaves the
            // controls to the visitor.
            playing.catch(function () {});
          }
        }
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
    var listenButton = part(widget, "listen");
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
    if (listenButton) {
      listenButton.hidden = false;
      listenButton.addEventListener("click", function () {
        listen(widget, true);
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
  // or the recording it had, whose answer the session may have dropped
  // since (it was tried, or another page drew a new one). Ask for a fresh
  // one, without playing a recording nobody asked to hear. A widget that
  // had none still waits for its box to be focused.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) {
      return;
    }
    widgets().forEach(function (widget) {
      if (state(widget) === "ready") {
        load(widget, true);
      } else if (state(widget) === "audio") {
        listen(widget, false);
      }
    });
  });
})();
