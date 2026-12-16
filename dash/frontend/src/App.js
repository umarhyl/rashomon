import React, { useEffect, useState } from "react";

import { policyMatches } from "./policy.js";

export const REFRESH_MS = 5000;
const h = React.createElement;

function formatElapsed(seconds) {
  const total = Number(seconds) || 0;
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${minutes}m ${rest}s`;
}

function SnapshotsPanel({ snapshots }) {
  const sources = snapshots?.sources || [];
  return h(
    "section",
    { className: "panel", "data-testid": "panel-snapshots" },
    h("h2", null, "Backup generations"),
    sources.length === 0
      ? h("p", { className: "muted" }, "No snapshot caches yet.")
      : h(
          "ul",
          { className: "list" },
          sources.map((src) =>
            h(
              "li",
              { key: src.file || src.vm, className: "card" },
              h(
                "div",
                { className: "row" },
                h("strong", null, src.vm || src.file),
                h(
                  "span",
                  { className: src.fresh ? "badge ok" : "badge warn" },
                  src.fresh ? "fresh" : "stale"
                )
              ),
              h("div", null, `Generations: ${src.generations}`),
              h(
                "div",
                { className: "muted" },
                `Latest snapshot: ${src.latest_at || "unknown"}`
              ),
              src.error ? h("div", { className: "error" }, src.error) : null
            )
          )
        )
  );
}

function ChangeRatePanel({ changeRate }) {
  const available = changeRate?.available === true;
  return h(
    "section",
    { className: "panel", "data-testid": "panel-change-rate" },
    h("h2", null, "Live change rate"),
    available
      ? h(
          "div",
          null,
          h("strong", null, changeRate.files_done ?? 0),
          ` files in ${changeRate.window_s}s`
        )
      : h("p", { className: "muted" }, "change rate panel unavailable"),
    h(
      "div",
      { className: "muted" },
      `Threshold: more than ${changeRate?.threshold_files ?? 200} files / ${
        changeRate?.window_s ?? 600
      }s`
    ),
    !available && changeRate?.reason
      ? h("p", { className: "muted small" }, changeRate.reason)
      : null
  );
}

function AlertsPanel({ alerts }) {
  return h(
    "section",
    { className: "panel", "data-testid": "panel-alerts" },
    h("h2", null, "Alert feed"),
    alerts.length === 0
      ? h("p", { className: "muted" }, "No alerts.")
      : h(
          "ul",
          { className: "list" },
          alerts.map((alert, index) => {
            const match = policyMatches(alert.policy_text, alert.clause_text);
            return h(
              "li",
              {
                key: `${alert.detected_at}-${alert.type}-${index}`,
                className: "card alert",
              },
              h(
                "div",
                { className: "row" },
                h("strong", null, `${alert.policy_ref} · ${alert.type}`),
                h(
                  "span",
                  { className: match ? "badge ok" : "badge bad" },
                  match ? "MATCH" : "MISMATCH"
                )
              ),
              h(
                "div",
                { className: "muted" },
                `${alert.vm} · ${alert.watched_tree} · ${alert.detected_at}`
              ),
              h(
                "div",
                { className: "policy-grid" },
                h(
                  "div",
                  null,
                  h("div", { className: "label" }, "Recorded text"),
                  h("p", null, alert.policy_text)
                ),
                h(
                  "div",
                  null,
                  h("div", { className: "label" }, "Policy clause (rendered)"),
                  h("p", null, alert.clause_text ?? "(no clause available)")
                )
              )
            );
          })
        )
  );
}

function DeniedRestorePanel({ deny, restore }) {
  const progress = restore?.progress || {};
  const events = restore?.events || [];
  return h(
    "section",
    { className: "panel", "data-testid": "panel-denied-restore" },
    h("h2", null, "Denied actions & restore progress"),
    h(
      "div",
      { className: "subpanel" },
      h("h3", null, "DENIED"),
      deny.length === 0
        ? h("p", { className: "muted" }, "No denial rows.")
        : h(
            "ul",
            { className: "list" },
            deny.map((row, index) =>
              h(
                "li",
                { key: `${row.ts}-${row.action}-${index}`, className: "card" },
                h(
                  "div",
                  { className: "row" },
                  h("strong", null, row.result),
                  h("span", { className: "badge warn" }, row.card)
                ),
                h("div", null, `${row.action} · ${row.src} → ${row.dst}`),
                h("div", { className: "muted" }, row.detail)
              )
            )
          )
    ),
    h(
      "div",
      { className: "subpanel" },
      h("h3", null, "Restore (RTO authority)"),
      h(
        "div",
        { className: "row" },
        h("span", null, "Step: ", h("strong", null, progress.current_step || "idle")),
        h("span", { className: "badge ok" }, progress.status || "idle")
      ),
      h(
        "div",
        null,
        "Progress: ",
        h(
          "strong",
          null,
          `${progress.files_done ?? 0} / ${progress.files_total ?? 0}`
        )
      ),
      h(
        "div",
        null,
        "Elapsed: ",
        h("strong", null, formatElapsed(progress.elapsed_s)),
        " (target ≤30m)"
      ),
      h(
        "div",
        { className: "muted" },
        `Started: ${progress.started_at || "—"} · Last: ${progress.last_ts || "—"}`
      ),
      events.length > 0
        ? h(
            "ol",
            { className: "timeline" },
            events.map((event, index) =>
              h(
                "li",
                { key: `${event.ts}-${event.step}-${index}` },
                `${event.ts} · ${event.step} · ${event.status}` +
                  (event.files_total !== undefined
                    ? ` · ${event.files_done ?? 0}/${event.files_total}`
                    : "") +
                  (event.detail ? ` · ${event.detail}` : "")
              )
            )
          )
        : h("p", { className: "muted" }, "No restore stream yet.")
    )
  );
}

export function Dashboard({ state }) {
  const alerts = state?.alerts || [];
  const deny = state?.deny || [];
  const restore = state?.restore || { events: [], progress: {} };
  return h(
    "main",
    { className: "dashboard" },
    h(
      "header",
      { className: "topbar" },
      h(
        "div",
        null,
        h("h1", null, "Rashomon — Ransomware-Ready Backup"),
        h(
          "p",
          { className: "muted" },
          "A clean copy survives, and the restore is timed. Local view of /var/lib/rrb."
        )
      ),
      h("div", { className: "muted" }, `Updated: ${state?.generated_at || "—"}`)
    ),
    h(
      "div",
      { className: "grid" },
      h(SnapshotsPanel, { snapshots: state?.snapshots }),
      h(ChangeRatePanel, { changeRate: state?.change_rate }),
      h(AlertsPanel, { alerts }),
      h(DeniedRestorePanel, { deny, restore })
    )
  );
}

export function App() {
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    async function load() {
      try {
        const response = await fetch("/api/state", {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!response.ok) {
          throw new Error(`API HTTP ${response.status}`);
        }
        const data = await response.json();
        if (active) {
          setState(data);
          setError(null);
        }
      } catch (err) {
        if (active && err.name !== "AbortError") {
          setError(err.message || String(err));
        }
      }
    }

    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => {
      active = false;
      clearInterval(timer);
      controller.abort();
    };
  }, []);

  if (!state) {
    return h(
      "main",
      { className: "dashboard" },
      h("p", null, error ? `Dashboard unavailable: ${error}` : "Loading dashboard…")
    );
  }
  return h(
    React.Fragment,
    null,
    error ? h("p", { className: "error banner" }, `Refresh error: ${error}`) : null,
    h(Dashboard, { state })
  );
}
