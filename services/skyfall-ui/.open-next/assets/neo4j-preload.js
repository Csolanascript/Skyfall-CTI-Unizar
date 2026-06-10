(function () {
  "use strict";

  if (window.__skyfallPreloadInjected) {
    return;
  }
  window.__skyfallPreloadInjected = true;

  function getUrl(input) {
    try {
      if (typeof input === "string") {
        return input;
      }
      if (input && typeof input.url === "string") {
        return input.url;
      }
    } catch (_err) {
      return "";
    }
    return "";
  }

  function isBlockedTelemetryEndpoint(url) {
    if (!url) {
      return false;
    }

    if (/https?:\/\/api\.segment\.io\/v1\/(?:t|batch)(?:$|[/?#])/i.test(url)) {
      return true;
    }

    if (/https?:\/\/[^/]*\.ingest\.[^/]*sentry\.io\/api\/\d+\/envelope(?:$|[/?#])/i.test(url)) {
      return true;
    }

    return false;
  }

  function buildNoContentResponse() {
    if (typeof Response !== "undefined") {
      return new Response("", { status: 204, statusText: "No Content" });
    }

    return {
      ok: true,
      status: 204,
      statusText: "No Content",
      text: function () { return Promise.resolve(""); },
      json: function () { return Promise.resolve({}); }
    };
  }

  if (typeof window.fetch === "function") {
    var originalFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      var url = getUrl(input);
      if (isBlockedTelemetryEndpoint(url)) {
        return Promise.resolve(buildNoContentResponse());
      }
      return originalFetch(input, init);
    };
  }

  if (typeof navigator !== "undefined" && typeof navigator.sendBeacon === "function") {
    var originalSendBeacon = navigator.sendBeacon.bind(navigator);
    navigator.sendBeacon = function (url, data) {
      if (isBlockedTelemetryEndpoint(url)) {
        return true;
      }
      return originalSendBeacon(url, data);
    };
  }

  if (typeof XMLHttpRequest !== "undefined") {
    var originalOpen = XMLHttpRequest.prototype.open;
    var originalSend = XMLHttpRequest.prototype.send;

    XMLHttpRequest.prototype.open = function (method, url) {
      try {
        this.__skyfallBlockedTelemetry = isBlockedTelemetryEndpoint(String(url || ""));
      } catch (_err) {
        this.__skyfallBlockedTelemetry = false;
      }
      return originalOpen.apply(this, arguments);
    };

    XMLHttpRequest.prototype.send = function (body) {
      if (this.__skyfallBlockedTelemetry) {
        try {
          Object.defineProperty(this, "readyState", { value: 4, configurable: true });
          Object.defineProperty(this, "status", { value: 204, configurable: true });
          Object.defineProperty(this, "responseText", { value: "", configurable: true });
        } catch (_err) {
          // Ignore readonly assignments in some engines.
        }

        if (typeof this.onreadystatechange === "function") {
          try { this.onreadystatechange(); } catch (_err) {}
        }
        if (typeof this.onload === "function") {
          try { this.onload(); } catch (_err) {}
        }
        return;
      }
      return originalSend.call(this, body);
    };
  }
})();
