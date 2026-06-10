"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import { ArrowLeft, Circle, ExternalLink, Sun, Moon } from "lucide-react";
import { useTheme } from "@/lib/theme";
import Breadcrumb from "@/components/ui/Breadcrumb";
import NologinLogo from "@/components/ui/NologinLogo";

const DISCOVERY_CONNECTION_ID = "$$discovery";
const CONNECTION_PRESET = {
  name: process.env.NEXT_PUBLIC_NEO4J_BROWSER_CONNECTION_NAME ?? "Skyfall Neo4j Read-Only",
  uri: process.env.NEXT_PUBLIC_NEO4J_BROWSER_URI ?? "bolt://localhost:7687",
  username: process.env.NEXT_PUBLIC_NEO4J_BROWSER_USER ?? "skyfall_readonly",
  password: "",
  database: process.env.NEXT_PUBLIC_NEO4J_BROWSER_DATABASE ?? "neo4j",
  type: "neo4j",
};

const NEO4J_BROWSER_SRC = (() => {
  const withUser = CONNECTION_PRESET.uri.replace("://", `://${CONNECTION_PRESET.username}@`);
  const params = new URLSearchParams({
    dbms: withUser,
    db: CONNECTION_PRESET.database,
  });
  return `/neo4j-browser/browser/?${params.toString()}`;
})();

function buildConnectionsState() {
  return {
    allConnectionIds: [DISCOVERY_CONNECTION_ID],
    connectionsById: {
      [DISCOVERY_CONNECTION_ID]: {
        id: DISCOVERY_CONNECTION_ID,
        host: CONNECTION_PRESET.uri,
        username: CONNECTION_PRESET.username,
        password: CONNECTION_PRESET.password,
        db: null,
        authEnabled: true,
        authenticationMethod: "NATIVE",
        requestedUseDb: CONNECTION_PRESET.database,
      },
    },
    activeConnection: null,
    connectionState: 0,
    lastUpdate: Date.now(),
    useDb: null,
    lastUseDb: CONNECTION_PRESET.database,
  };
}

function seedConnectionPreset() {
  try {
    window.localStorage.setItem("neo4j.connections", JSON.stringify(buildConnectionsState()));
  } catch {
    // Connection presets are best-effort.
  }

  try {
    const settingsRaw = window.localStorage.getItem("neo4j.settings");
    const settings = settingsRaw ? JSON.parse(settingsRaw) : {};
    window.localStorage.setItem(
      "neo4j.settings",
      JSON.stringify({
        ...settings,
        retainConnectionCredentials: true,
        playImplicitInitCommands: true,
      }),
    );
  } catch {
    // Connection presets are best-effort.
  }

  // Compatibility keys for older Browser builds.
  const listKeys = ["neo4j.connections", "neo4j-browser.connections", "browser.connections", "savedConnections"];

  for (const key of listKeys) {
    try {
      const currentRaw = window.localStorage.getItem(key);
      const currentList = currentRaw ? JSON.parse(currentRaw) : [];
      const safeList = Array.isArray(currentList) ? currentList : [];
      const withoutPreset = safeList.filter((item) => {
        if (!item || typeof item !== "object") {
          return true;
        }

        const candidate = item as Record<string, unknown>;
        return !(
          candidate.name === CONNECTION_PRESET.name ||
          (candidate.uri === CONNECTION_PRESET.uri && candidate.username === CONNECTION_PRESET.username)
        );
      });

      window.localStorage.setItem(key, JSON.stringify([CONNECTION_PRESET, ...withoutPreset]));
    } catch {
      // Connection presets are best-effort.
    }
  }

  for (const key of ["neo4j.defaultConnection", "neo4j:lastUsedConnection"]) {
    try {
      window.localStorage.setItem(key, JSON.stringify(CONNECTION_PRESET));
    } catch {
      // Connection presets are best-effort.
    }
  }
}

export default function ExplorerPage() {
  const { isDark, toggle } = useTheme();
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const intervalRef = useRef<number | null>(null);
  const clickedConnectRef = useRef(false);
  const lastConnectClickAtRef = useRef(0);
  const autoConnectErrorsRef = useRef(0);
  const [sessionReady, setSessionReady] = useState(false);
  const [autoConnectFailed, setAutoConnectFailed] = useState(false);
  const [iframeEpoch, setIframeEpoch] = useState(0);

  const sessionHint = useMemo(
    () => `${CONNECTION_PRESET.name} (${CONNECTION_PRESET.uri})`,
    [],
  );

  const clearConnectionLoop = useCallback(() => {
    if (intervalRef.current !== null) {
      window.clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  }, []);

  const writeInputValue = (input: HTMLInputElement, value: string) => {
    if (input.value === value) {
      return;
    }

    const view = input.ownerDocument.defaultView;
    const inputProto = view?.HTMLInputElement?.prototype;
    const nativeSetter = inputProto ? Object.getOwnPropertyDescriptor(inputProto, "value")?.set : undefined;

    input.focus();
    if (nativeSetter) {
      nativeSetter.call(input, value);
    } else {
      input.value = value;
    }
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    input.dispatchEvent(new Event("blur", { bubbles: true }));
  };

  const getLabeledInput = (doc: Document, pattern: RegExp) => {
    const labels = Array.from(doc.querySelectorAll("label"));
    for (const label of labels) {
      const text = (label.textContent ?? "").trim();
      if (!pattern.test(text)) {
        continue;
      }

      const htmlFor = label.getAttribute("for");
      if (htmlFor) {
        const byId = doc.getElementById(htmlFor);
        if (byId instanceof HTMLInputElement) {
          return byId;
        }
      }

      const nested = label.querySelector("input");
      if (nested instanceof HTMLInputElement) {
        return nested;
      }

      const parent = label.parentElement;
      const siblingInput = parent?.querySelector("input");
      if (siblingInput instanceof HTMLInputElement) {
        return siblingInput;
      }
    }

    return null;
  };

  const isVisibleElement = (element: Element | null) => {
    if (!(element instanceof HTMLElement)) {
      return false;
    }

    const style = element.ownerDocument.defaultView?.getComputedStyle(element);
    if (!style) {
      return false;
    }

    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }

    return element.getClientRects().length > 0;
  };

  const getVisibleInputByLabel = (root: ParentNode, pattern: RegExp) => {
    const labels = Array.from(root.querySelectorAll("label"));
    for (const label of labels) {
      const text = (label.textContent ?? "").trim();
      if (!pattern.test(text)) {
        continue;
      }

      const htmlFor = label.getAttribute("for");
      if (htmlFor) {
        const byId = label.ownerDocument.getElementById(htmlFor);
        if (byId instanceof HTMLInputElement && isVisibleElement(byId)) {
          return byId;
        }
      }

      const nested = label.querySelector("input");
      if (nested instanceof HTMLInputElement && isVisibleElement(nested)) {
        return nested;
      }

      const parent = label.parentElement;
      const siblingInput = parent?.querySelector("input");
      if (siblingInput instanceof HTMLInputElement && isVisibleElement(siblingInput)) {
        return siblingInput;
      }
    }

    return null;
  };

  const getConnectFormControls = (doc: Document) => {
    const connectButtonCandidates = [
      doc.querySelector('button[data-testid="connect"]'),
      ...Array.from(doc.querySelectorAll("button")).filter((btn) => /connect/i.test((btn.textContent ?? "").trim())),
    ];
    const connectButton =
      (connectButtonCandidates.find((btn) => isVisibleElement(btn)) as HTMLButtonElement | undefined) || null;

    const formScope: ParentNode = (connectButton?.closest("form") as HTMLFormElement | null) ?? doc;

    const hostInput =
      (formScope.querySelector('input[data-testid="boltaddress"]') as HTMLInputElement | null) ||
      getVisibleInputByLabel(formScope, /connection\s*url|connect\s*url|host|instance/i) ||
      getLabeledInput(doc, /connection\s*url|connect\s*url|host|instance/i);

    const usernameInput =
      (formScope.querySelector('input[data-testid="username"]') as HTMLInputElement | null) ||
      getVisibleInputByLabel(formScope, /database\s*user|username|user/i) ||
      getLabeledInput(doc, /database\s*user|username|user/i);

    const visiblePasswordInForm = Array.from(formScope.querySelectorAll('input[type="password"]')).find((input) => isVisibleElement(input));
    const passwordInput =
      (formScope.querySelector('input[data-testid="password"]') as HTMLInputElement | null) ||
      (visiblePasswordInForm as HTMLInputElement | undefined) ||
      getVisibleInputByLabel(formScope, /password/i) ||
      getLabeledInput(doc, /password/i);

    return {
      hostInput,
      usernameInput,
      passwordInput,
      connectButton,
    };
  };

  const isBrowserConnected = (doc: Document) => {
    const frameCommands = Array.from(doc.querySelectorAll('[data-testid="frameCommand"]'));
    const hasPlayFrame = frameCommands.some((node) => (node.textContent ?? "").includes(":play start"));
    const hasUserDetails = Boolean(doc.querySelector('[data-testid="user-details-username"]'));
    return hasPlayFrame || hasUserDetails;
  };

  const tryAutoConnect = useCallback(() => {
    try {
      const iframe = iframeRef.current;
      const doc = iframe?.contentDocument;
      if (!doc) {
        return;
      }

      if (isBrowserConnected(doc)) {
        setSessionReady(true);
        clearConnectionLoop();
        return;
      }

      const { hostInput, usernameInput, passwordInput, connectButton } = getConnectFormControls(doc);

      if (!hostInput || !usernameInput || !passwordInput || !connectButton) {
        return;
      }

      const hostWithoutScheme = CONNECTION_PRESET.uri.replace(/^\w+:\/\//, "");
      if (hostInput.value.includes("://")) {
        writeInputValue(hostInput, CONNECTION_PRESET.uri);
      } else {
        writeInputValue(hostInput, hostWithoutScheme);
      }
      writeInputValue(usernameInput, CONNECTION_PRESET.username);
      writeInputValue(passwordInput, CONNECTION_PRESET.password);

      const now = Date.now();
      const buttonDisabled = connectButton.matches(":disabled") || connectButton.getAttribute("aria-disabled") === "true";
      if (!buttonDisabled && (!clickedConnectRef.current || now - lastConnectClickAtRef.current > 2500)) {
        lastConnectClickAtRef.current = now;
        clickedConnectRef.current = true;
        connectButton.click();
      }
    } catch {
      autoConnectErrorsRef.current += 1;
      if (autoConnectErrorsRef.current >= 8) {
        setAutoConnectFailed(true);
        clearConnectionLoop();
      }
    }
  }, [clearConnectionLoop]);

  useEffect(() => {
    seedConnectionPreset();
    setAutoConnectFailed(false);
    setSessionReady(false);
    clickedConnectRef.current = false;
    autoConnectErrorsRef.current = 0;
  }, [iframeEpoch]);

  useEffect(() => {
    if (sessionReady || autoConnectFailed) {
      return;
    }

    let attempts = 0;
    const maxAttempts = 80;

    clearConnectionLoop();
    const watchdog = window.setTimeout(() => {
      setAutoConnectFailed(true);
      clearConnectionLoop();
    }, 25000);

    intervalRef.current = window.setInterval(() => {
      attempts += 1;
      try {
        tryAutoConnect();
      } catch {
        autoConnectErrorsRef.current += 1;
      }

      if (attempts >= maxAttempts) {
        setAutoConnectFailed(true);
        clearConnectionLoop();
      }
    }, 250);

    return () => {
      window.clearTimeout(watchdog);
      clearConnectionLoop();
    };
  }, [autoConnectFailed, clearConnectionLoop, sessionReady, tryAutoConnect]);

  useEffect(() => clearConnectionLoop, [clearConnectionLoop]);

  const retryAutoConnect = () => {
    setIframeEpoch((current) => current + 1);
  };

  const mono = "'JetBrains Mono','Fira Code','Courier New',monospace";
  const bg   = isDark ? "#000000" : "#F0EFE8";
  const text = isDark ? "#D4D4D4" : "#1A1A1A";
  const red  = "#E85419";
  const redDim = "rgba(232,84,25,0.22)";
  const muted  = isDark ? "rgba(212,212,212,0.45)" : "rgba(26,26,26,0.50)";
  const border = isDark ? "rgba(255,255,255,0.07)" : "rgba(0,0,0,0.09)";
  const surface = isDark ? "rgba(232,84,25,0.04)" : "rgba(0,0,0,0.04)";
  const green   = isDark ? "#00FF41" : "#007A20";

  return (
    <div style={{ minHeight: "100vh", background: bg, color: text, fontFamily: mono }}>
      <header style={{
        position: "sticky", top: 0, zIndex: 20,
        borderBottom: `1px solid ${redDim}`,
        background: surface, padding: "10px 24px 0",
        display: "flex", flexDirection: "column",
      }}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 12, paddingBottom: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <NologinLogo height={26} />
            <div style={{ width: 1, height: 24, background: border }} />
            <div>
              <p style={{ fontSize: 9, textTransform: "uppercase", letterSpacing: "0.22em", color: red, margin: 0 }}>Skyfall CTI</p>
              <h1 style={{ fontSize: 13, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.08em", color: text, margin: 0 }}>
                SKYFALL // SYSTEM_CORE // GRAPH_EXPLORER
              </h1>
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            <span style={{
              display: "inline-flex", alignItems: "center", gap: 6,
              border: `1px solid ${green}60`, background: `${green}10`,
              padding: "4px 12px", fontSize: 10, fontWeight: 700,
              textTransform: "uppercase", letterSpacing: "0.08em", color: green,
            }}>
              <Circle size={10} className="animate-pulseSoft" style={{ color: green }} />
              SERVICE: ACTIVE
            </span>

            <button
              onClick={toggle}
              style={{
                display: "inline-flex", alignItems: "center", gap: 5,
                border: `1px solid ${redDim}`, background: "transparent",
                color: muted, cursor: "pointer", padding: "5px 10px",
                fontFamily: mono, fontSize: 9, letterSpacing: "0.12em",
              }}
            >
              {isDark ? <Sun size={10} /> : <Moon size={10} />}
              {isDark ? "LIGHT" : "DARK"}
            </button>
          </div>
        </div>
        <div style={{ paddingBottom: 7, paddingLeft: 4 }}>
          <Breadcrumb />
        </div>
      </header>

      <main style={{ height: "calc(100vh - 62px)", padding: "12px 16px" }}>
        <motion.section
          initial={{ opacity: 0.2, scale: 0.995, filter: "brightness(1.4)" }}
          animate={{ opacity: 1, scale: 1, filter: "brightness(1)" }}
          transition={{ duration: 0.5, ease: "easeOut" }}
          className="explorer-crt-shell h-full w-full overflow-hidden rounded-xl border border-cyber-border bg-black/80 shadow-[0_0_28px_rgba(59,130,246,0.22)]"
        >
          <iframe
            key={`neo4j-browser-${iframeEpoch}`}
            ref={iframeRef}
            title="Neo4j Browser Embedded"
            src={NEO4J_BROWSER_SRC}
            className="h-full w-full border-0"
            referrerPolicy="no-referrer"
            onLoad={tryAutoConnect}
          />

          <div className="pointer-events-none absolute left-3 top-3 z-20">
            {!sessionReady && !autoConnectFailed && (
              <div className="rounded-md border border-cyber-green/40 bg-cyber-panel/85 px-3 py-2">
                <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-cyber-green">
                  Auto-login in progress...
                </p>
              </div>
            )}

            {!sessionReady && autoConnectFailed && (
              <div className="rounded-md border border-cyber-red/40 bg-cyber-panel/85 px-3 py-2">
                <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-cyber-red">
                  Auto-login failed. Check console logs.
                </p>
              </div>
            )}

            {sessionReady && (
              <div className="rounded-md border border-cyber-blue/40 bg-cyber-panel/85 px-3 py-2">
                <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-cyber-blue">
                  Auto-login connected.
                </p>
              </div>
            )}
          </div>
        </motion.section>

        <div style={{ marginTop: 8, display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8, paddingInline: 4 }}>
          <p style={{ fontFamily: mono, fontSize: 10, textTransform: "uppercase", letterSpacing: "0.08em", color: muted, margin: 0 }}>
            Connection preset seeded: {sessionHint}
          </p>
          <a
            href="/neo4j-browser/browser/"
            target="_blank"
            rel="noreferrer"
            style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 11, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.08em", color: "#3b82f6", textDecoration: "none" }}
          >
            Open Browser in New Tab <ExternalLink size={13} />
          </a>
        </div>
      </main>
    </div>
  );
}
