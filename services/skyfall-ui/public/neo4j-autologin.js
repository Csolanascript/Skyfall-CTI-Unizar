(function () {
  "use strict";

  if (window.__skyfallAutologinInjected) {
    return;
  }
  window.__skyfallAutologinInjected = true;

  var DEBUG = true;
  var LOG_PREFIX = "[Skyfall AutoLogin]";
  var tickCount = 0;

  function log(level, message, meta) {
    if (!DEBUG || typeof console === "undefined") {
      return;
    }

    var fn = console.log;
    if (level === "warn" && typeof console.warn === "function") {
      fn = console.warn;
    }
    if (level === "error" && typeof console.error === "function") {
      fn = console.error;
    }

    if (typeof meta !== "undefined") {
      fn(LOG_PREFIX + " " + message, meta);
    } else {
      fn(LOG_PREFIX + " " + message);
    }
  }

  var preset = {
    host: "bolt://localhost:7687",
    username: "",
    password: "",
    database: "neo4j"
  };

  var ticketRequestStarted = false;
  var ticketRequestFailed = false;

  var discoveryId = "$$discovery";
  var lastClickAt = 0;
  var lastOpenModalAttemptAt = 0;

  try {
    var debugSetting = localStorage.getItem("skyfall.autologin.debug");
    if (debugSetting === "0") {
      DEBUG = false;
    }
    if (debugSetting === "1") {
      DEBUG = true;
    }
  } catch (_err) {
    // Ignore localStorage read errors.
  }

  log("log", "initialized", {
    host: preset.host,
    username: preset.username,
    database: preset.database,
    debug: DEBUG
  });

  function requestAutologinTicket() {
    if (ticketRequestStarted || ticketRequestFailed) {
      return;
    }

    ticketRequestStarted = true;
    log("log", "requesting autologin ticket from backend");

    fetch("/api/graph/autologin-ticket", {
      method: "GET",
      credentials: "same-origin",
      headers: {
        "Accept": "application/json"
      }
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("ticket endpoint responded " + response.status);
        }
        return response.json();
      })
      .then(function (ticket) {
        if (!ticket || !ticket.username || !ticket.password || !ticket.host) {
          throw new Error("ticket payload missing required fields");
        }

        preset.host = String(ticket.host);
        preset.username = String(ticket.username);
        preset.password = String(ticket.password);
        if (ticket.database) {
          preset.database = String(ticket.database);
        }

        log("log", "autologin ticket received", {
          host: preset.host,
          username: preset.username,
          database: preset.database,
          expiresIn: ticket.expires_in
        });

        sanitizeLocalStorageHostHints();
        seedConnections();
      })
      .catch(function (error) {
        ticketRequestFailed = true;
        log("error", "failed to request autologin ticket", { error: String(error) });
      });
  }

  function sanitizeLocalStorageHostHints() {
    var keys = [
      "neo4j.connections",
      "neo4j.settings",
      "neo4j-browser.connections",
      "browser.connections",
      "savedConnections"
    ];

    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      try {
        var raw = localStorage.getItem(key);
        if (!raw || raw.indexOf("neo4j.deployment.orb.local") === -1) {
          continue;
        }
        localStorage.setItem(key, raw.replace(/neo4j\.deployment\.orb\.local/g, "localhost"));
        log("warn", "sanitized stale orb.local host hint", { key: key });
      } catch (_err) {
        // Best effort.
      }
    }
  }

  function seedConnections() {
    try {
      localStorage.setItem(
        "neo4j.connections",
        JSON.stringify({
          allConnectionIds: [discoveryId],
          connectionsById: {
            [discoveryId]: {
              id: discoveryId,
              host: preset.host,
              username: preset.username,
              password: preset.password,
              db: null,
              authEnabled: true,
              authenticationMethod: "NATIVE",
              requestedUseDb: preset.database
            }
          },
          activeConnection: null,
          connectionState: 0,
          lastUpdate: Date.now(),
          useDb: null,
          lastUseDb: preset.database
        })
      );
      log("log", "seeded neo4j.connections", {
        id: discoveryId,
        host: preset.host,
        username: preset.username
      });
    } catch (_err) {
      log("warn", "failed to seed neo4j.connections", { error: String(_err) });
      // Best effort: keep Browser usable even if localStorage is unavailable.
    }

    try {
      var settings = {};
      try {
        settings = JSON.parse(localStorage.getItem("neo4j.settings") || "{}");
      } catch (_err) {
        settings = {};
      }
      settings.retainConnectionCredentials = true;
      settings.playImplicitInitCommands = true;
      localStorage.setItem("neo4j.settings", JSON.stringify(settings));
      log("log", "updated neo4j.settings", settings);
    } catch (_err) {
      log("warn", "failed to update neo4j.settings", { error: String(_err) });
      // Best effort.
    }
  }

  function isVisible(el) {
    if (!el || !(el instanceof HTMLElement)) {
      return false;
    }
    var style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }
    return el.getClientRects().length > 0;
  }

  function byLabel(root, pattern) {
    var labels = Array.from(root.querySelectorAll("label"));
    for (var i = 0; i < labels.length; i += 1) {
      var label = labels[i];
      var text = (label.textContent || "").trim();
      if (!pattern.test(text)) {
        continue;
      }

      var htmlFor = label.getAttribute("for");
      if (htmlFor) {
        var byId = document.getElementById(htmlFor);
        if (byId && byId.tagName === "INPUT" && isVisible(byId)) {
          return byId;
        }
      }

      var nested = label.querySelector("input");
      if (nested && isVisible(nested)) {
        return nested;
      }

      var sibling = label.parentElement && label.parentElement.querySelector("input");
      if (sibling && isVisible(sibling)) {
        return sibling;
      }
    }

    return null;
  }

  function getVisibleDialogScope() {
    var scopes = Array.from(document.querySelectorAll('[data-testid="connection-modal"],[role="dialog"]')).filter(function (el) {
      return isVisible(el);
    });

    if (scopes.length > 0) {
      return scopes[0];
    }

    return document;
  }

  function getLoginControls() {
    var scope = getVisibleDialogScope();
    var hostInput =
      scope.querySelector('input[name="hostname"]') ||
      scope.querySelector('input[aria-label="Connection URL"]') ||
      scope.querySelector('input[data-testid="boltaddress"]') ||
      byLabel(scope, /connection\s*url|connect\s*url|host|instance/i);

    var userInput =
      scope.querySelector('input[name="username"]') ||
      scope.querySelector('input[aria-label="Database user"]') ||
      scope.querySelector('input[data-testid="username"]') ||
      byLabel(scope, /database\s*user|username|user/i);

    var passwordInput =
      scope.querySelector('input[name="password"]') ||
      scope.querySelector('input[aria-label="Password"]') ||
      scope.querySelector('input[data-testid="password"]') ||
      scope.querySelector('input[type="password"]') ||
      byLabel(scope, /password/i);

    var connectButton =
      scope.querySelector('button[data-testid="connection-form-submit"]') ||
      scope.querySelector('button[type="submit"]') ||
      Array.from(scope.querySelectorAll("button")).find(function (btn) {
        return /connect/i.test((btn.textContent || "").trim()) && isVisible(btn);
      });

    var form = null;
    if (connectButton && connectButton.closest("form")) {
      form = connectButton.closest("form");
    } else if (passwordInput && passwordInput.closest("form")) {
      form = passwordInput.closest("form");
    }

    return {
      scope: scope,
      hostInput: hostInput,
      userInput: userInput,
      passwordInput: passwordInput,
      connectButton: connectButton,
      form: form
    };
  }

  function openConnectModalIfNeeded() {
    var controls = getLoginControls();
    if (controls.passwordInput || controls.connectButton) {
      return;
    }

    var now = Date.now();
    if (now - lastOpenModalAttemptAt < 1500) {
      return;
    }
    lastOpenModalAttemptAt = now;

    function isEnabledButton(btn) {
      if (!btn || !isVisible(btn)) {
        return false;
      }
      return !(btn.matches(":disabled") || btn.getAttribute("aria-disabled") === "true");
    }

    function clickIfEnabled(btn, reason) {
      if (!isEnabledButton(btn)) {
        return false;
      }
      log("log", "opening connect modal via " + reason);
      btn.click();
      return true;
    }

    var openButton =
      document.querySelector('button[aria-label="connect to instance"]') ||
      document.querySelector('button[data-testid="connection-form-cancel"]') ||
      Array.from(document.querySelectorAll("button")).find(function (btn) {
        var label = (btn.getAttribute("aria-label") || "") + " " + (btn.textContent || "");
        return /connect\s+to\s+instance|add\s+instance|new\s+instance/i.test(label) && isVisible(btn);
      });

    if (clickIfEnabled(openButton, "direct connect button")) {
      return;
    }

    var instanceMenuButton = document.querySelector('button[data-testid="instance-menu-button"]');
    if (instanceMenuButton && isVisible(instanceMenuButton)) {
      var expanded = instanceMenuButton.getAttribute("aria-expanded") === "true";
      if (!expanded) {
        if (clickIfEnabled(instanceMenuButton, "instance menu button")) {
          return;
        }
      } else {
        var menuConnectAction = Array.from(document.querySelectorAll('button,[role="menuitem"]')).find(function (el) {
          if (!(el instanceof HTMLElement) || !isVisible(el)) {
            return false;
          }
          if (el === instanceMenuButton) {
            return false;
          }
          var label = (el.getAttribute("aria-label") || "") + " " + (el.textContent || "");
          return /connect\s+to\s+instance|add\s+instance|new\s+instance|connect/i.test(label);
        });

        if (clickIfEnabled(menuConnectAction, "instance menu action")) {
          return;
        }
      }
    }

    // Last fallback: run :connect from the editor, which should open the connection modal.
    var cypherEditor = document.querySelector('[data-language="cypher"][contenteditable="true"]');
    var runButton = document.querySelector('button[data-testid="run-button"]');
    if (cypherEditor instanceof HTMLElement && runButton instanceof HTMLElement && isEnabledButton(runButton)) {
      try {
        cypherEditor.focus();
        cypherEditor.textContent = ":connect";
        cypherEditor.dispatchEvent(new Event("input", { bubbles: true }));
        log("warn", "fallback: running :connect from editor");
        runButton.click();
        return;
      } catch (_err) {
        log("warn", "failed running :connect fallback", { error: String(_err) });
      }
    }

      log("warn", "connect modal button not found");
  }

  function setInputValue(input, value) {
    if (!input || input.value === value) {
      return;
    }

    var descriptor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
    if (descriptor && descriptor.set) {
      descriptor.set.call(input, value);
    } else {
      input.value = value;
    }

    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    input.dispatchEvent(new Event("blur", { bubbles: true }));
  }

  function sendKey(input, key, code) {
    input.dispatchEvent(new KeyboardEvent("keydown", { key: key, code: code, bubbles: true, cancelable: true }));
    input.dispatchEvent(new KeyboardEvent("keyup", { key: key, code: code, bubbles: true, cancelable: true }));
  }

  function forceBoltProtocol(scope) {
    var protocolInput = scope.querySelector('input[name="protocol"]');
    if (protocolInput && protocolInput.value === "bolt:") {
      log("log", "protocol already bolt", { protocol: protocolInput.value });
      return true;
    }

    var combobox = scope.querySelector('input[role="combobox"]');
    if (combobox && isVisible(combobox)) {
      log("log", "forcing protocol via combobox");
      combobox.focus();
      combobox.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
      setInputValue(combobox, "bolt");
      combobox.dispatchEvent(new Event("input", { bubbles: true }));
      sendKey(combobox, "ArrowDown", "ArrowDown");
      sendKey(combobox, "Enter", "Enter");
    }

    if (protocolInput) {
      setInputValue(protocolInput, "bolt:");
      protocolInput.dispatchEvent(new Event("input", { bubbles: true }));
      protocolInput.dispatchEvent(new Event("change", { bubbles: true }));
      log("log", "protocol hidden input set", { protocol: protocolInput.value });
    }

    return !protocolInput || protocolInput.value === "bolt:";
  }

  function isConnected() {
    if (document.querySelector('[data-testid="user-details-username"]')) {
      log("log", "connection detected via user details");
      return true;
    }

    var statusIndicator = document.querySelector('[data-testid^="connection-status-indicator-"]');
    if (statusIndicator) {
      var indicatorId = statusIndicator.getAttribute("data-testid") || "";
      if (!/unknown|disconnected/i.test(indicatorId)) {
        log("log", "connection detected via status indicator", { indicator: indicatorId });
        return true;
      }
    }

    var instanceMenuButton = document.querySelector('button[data-testid="instance-menu-button"]');
    if (instanceMenuButton) {
      var instanceText = (instanceMenuButton.textContent || "").replace(/\s+/g, " ").trim().toLowerCase();
      if (instanceText && !/no instance connected|not connected|sin instancia conectada/.test(instanceText)) {
        log("log", "connection detected via instance menu label", { label: instanceText });
        return true;
      }
    }

    var userMenuButton = document.querySelector('button[data-testid="user-menu-button"]');
    if (userMenuButton) {
      var userText = (userMenuButton.textContent || "").replace(/\s+/g, " ").trim();
      if (userText && !/user:\s*-$/i.test(userText)) {
        log("log", "connection detected via user menu label", { label: userText });
        return true;
      }
    }

    var frameCommands = Array.from(document.querySelectorAll('[data-testid="frameCommand"]'));
    for (var i = 0; i < frameCommands.length; i += 1) {
      if ((frameCommands[i].textContent || "").indexOf(":play start") !== -1) {
        log("log", "connection detected via frame command");
        return true;
      }
    }

    return false;
  }

  function tryConnect() {
    tickCount += 1;

    if (!preset.password || !preset.username) {
      requestAutologinTicket();
      if (tickCount % 8 === 0) {
        log("warn", "waiting for autologin ticket", {
          tick: tickCount,
          requestStarted: ticketRequestStarted,
          requestFailed: ticketRequestFailed
        });
      }
      return false;
    }

    if (isConnected()) {
      return true;
    }

    openConnectModalIfNeeded();

    var controls = getLoginControls();
    var form = controls.form;
    var scope = controls.scope;
    var hostInput = controls.hostInput;
    var userInput = controls.userInput;
    var passwordInput = controls.passwordInput;
    var connectButton = controls.connectButton;

    if (!hostInput && !userInput && !passwordInput && !connectButton) {
      if (tickCount % 8 === 0) {
        log("warn", "connect controls still not available", { tick: tickCount });
      }
      return false;
    }

    if (!hostInput || !userInput || !passwordInput) {
      if (tickCount % 8 === 0) {
        log("warn", "missing login inputs", {
          tick: tickCount,
          hasHost: Boolean(hostInput),
          hasUser: Boolean(userInput),
          hasPassword: Boolean(passwordInput)
        });
      }
      return false;
    }

    forceBoltProtocol(scope);

    var hostValue = preset.host.replace(/^\w+:\/\//, "");

    setInputValue(hostInput, hostValue);
    setInputValue(userInput, preset.username);
    setInputValue(passwordInput, preset.password);

    if (tickCount % 8 === 0) {
      log("log", "login fields populated", {
        tick: tickCount,
        host: hostInput.value,
        username: userInput.value,
        passwordLength: (passwordInput.value || "").length
      });
    }

    if (!connectButton) {
      if (tickCount % 8 === 0) {
        log("warn", "connect button not found", { tick: tickCount });
      }
      return false;
    }

    var disabled = connectButton.matches(":disabled") || connectButton.getAttribute("aria-disabled") === "true";
    var now = Date.now();
    if (tickCount % 8 === 0) {
      log("log", "connect button state", {
        tick: tickCount,
        disabled: disabled,
        ariaDisabled: connectButton.getAttribute("aria-disabled")
      });
    }

    if (!disabled && now - lastClickAt > 2000) {
      lastClickAt = now;
      log("log", "submitting connection form", {
        tick: tickCount,
        submitMethod: form && typeof form.requestSubmit === "function" ? "requestSubmit" : "click"
      });
      if (form && typeof form.requestSubmit === "function") {
        form.requestSubmit(connectButton);
      } else {
        connectButton.click();
      }
    }

    return false;
  }

  sanitizeLocalStorageHostHints();
  requestAutologinTicket();

  var startedAt = Date.now();
  log("log", "autologin loop started");
  var timer = window.setInterval(function () {
    var connected = false;
    try {
      connected = tryConnect();
    } catch (_err) {
      connected = false;
      log("error", "autologin loop error", { error: String(_err) });
    }

    if (connected || Date.now() - startedAt > 25000) {
      log("warn", connected ? "autologin completed" : "autologin timed out", {
        connected: connected,
        elapsedMs: Date.now() - startedAt,
        ticks: tickCount
      });
      window.clearInterval(timer);
    }
  }, 250);
})();
