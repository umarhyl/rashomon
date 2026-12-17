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
    { className: "panel panel-snapshots", id: "backups", "data-testid": "panel-snapshots" },
    h("div", { className: "panel-heading" }, h("div", null, h("div", { className: "eyebrow" }, "RECOVERY POINTS"), h("h2", null, "Backup generations")), h("span", { className: "panel-count" }, `${sources.length} sources`)),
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
                  { className: src.ok && src.fresh ? "badge ok" : "badge warn" },
                  !src.ok ? "error" : src.fresh ? "fresh" : "stale"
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

const SPARK_WIDTH = 320;
const SPARK_HEIGHT = 120;
const SPARK_PAD_X = 8;
const SPARK_PAD_TOP = 8;
const SPARK_PAD_BOTTOM = 8;

function ChangeRateSparkline({ samples, threshold }) {
  const values = samples.map((sample) => Number(sample.file_count) || 0);
  const yMax = Math.max(threshold, ...values, 1) * 1.15;
  const plotWidth = SPARK_WIDTH - SPARK_PAD_X * 2;
  const plotHeight = SPARK_HEIGHT - SPARK_PAD_TOP - SPARK_PAD_BOTTOM;
  const times = samples.map((sample) => Date.parse(sample.ts));
  const span = times.at(-1) - times[0];
  const xAt = (index) =>
    !span
      ? SPARK_PAD_X + plotWidth / 2
      : SPARK_PAD_X + ((times[index] - times[0]) / span) * plotWidth;
  const yAt = (value) =>
    SPARK_PAD_TOP + (1 - Math.min(value, yMax) / yMax) * plotHeight;
  const segments = [];
  values.forEach((value, index) => {
    if (index === 0 || times[index] - times[index - 1] > 60000) segments.push([]);
    segments.at(-1).push(`${xAt(index).toFixed(1)},${yAt(value).toFixed(1)}`);
  });
  const thresholdY = yAt(threshold).toFixed(1);
  return h(
    "svg",
    {
      className: "sparkline",
      "data-testid": "change-rate-sparkline",
      viewBox: `0 0 ${SPARK_WIDTH} ${SPARK_HEIGHT}`,
      role: "img",
      "aria-label": `Live change rate with red threshold line at ${threshold} files`,
    },
    h("line", {
      className: "threshold-line",
      "data-testid": "change-rate-threshold",
      "data-threshold": threshold,
      x1: SPARK_PAD_X,
      x2: SPARK_WIDTH - SPARK_PAD_X,
      y1: thresholdY,
      y2: thresholdY,
      stroke: "red",
      strokeWidth: 1.5,
      strokeDasharray: "4 4",
    }),
    ...segments.map((points, index) => h("polyline", {
      key: index,
      className: "sparkline-line",
      "data-testid": "change-rate-series",
      fill: "none",
      stroke: "#7ef0a8",
      strokeWidth: 2,
      points: points.join(" "),
    })),
    ...values.map((value, index) => h("circle", {
      key: index, cx: xAt(index), cy: yAt(value), r: 2, fill: "#7ef0a8",
    }))
  );
}

function ChangeRatePanel({ changeRate }) {
  const available = changeRate?.available === true;
  const samples =
    available && Array.isArray(changeRate.samples) ? changeRate.samples : [];
  const threshold = changeRate?.threshold_files ?? 200;
  const windowS = changeRate?.window_s ?? 600;
  const stale = changeRate?.stale === true;
  const latestCount =
    changeRate?.file_count ?? changeRate?.latest?.file_count ?? 0;
  return h(
    "section",
    { className: "panel panel-change", id: "detection", "data-testid": "panel-change-rate" },
    h("div", { className: "panel-heading" }, h("div", null, h("div", { className: "eyebrow" }, "DETECTION"), h("h2", null, "Live change rate")), h("span", { className: available ? "badge ok" : "badge neutral" }, available ? "AVAILABLE" : "UNAVAILABLE")),
    available
      ? h(
          "div",
          null,
          h(
            "div",
            { className: "row" },
            h(
              "span",
              null,
              h("strong", null, latestCount),
              ` files in ${windowS}s`
            ),
            h(
              "span",
              { className: stale ? "badge warn" : "badge ok" },
              stale ? "stale" : "live"
            )
          ),
          h(ChangeRateSparkline, { samples, threshold }),
          changeRate?.observed_s == null
            ? h("p", { className: "muted small" }, "observation coverage unknown")
            : changeRate.observed_s < windowS
              ? h("p", { className: "muted small" }, `${changeRate.observed_s}s of ${windowS}s observed`)
              : null,
          h(
            "div",
            { className: "muted small" },
            `Red threshold line: ${threshold} files / ${windowS}s (${
              Math.round(windowS / 60)
            } min)`
          )
        )
      : h("p", { className: "muted" }, "change rate panel unavailable"),
    h(
      "div",
      { className: "muted" },
      `Threshold: more than ${threshold} files / ${windowS}s`
    ),
    changeRate?.reason
      ? h("p", { className: "muted small" }, changeRate.reason)
      : null
  );
}

function AlertsPanel({ alerts }) {
  return h(
    "section",
    { className: "panel panel-alerts", id: "alerts", "data-testid": "panel-alerts" },
    h("div", { className: "panel-heading" }, h("div", null, h("div", { className: "eyebrow" }, "POLICY MONITOR"), h("h2", null, "Alert feed")), h("span", { className: "panel-count" }, `${alerts.length} events`)),
    alerts.length === 0
      ? h("p", { className: "muted" }, "No alerts.")
      : h(
          "ul",
          { className: "list scroll-list", tabIndex: 0, "aria-label": "Alert events" },
          [...alerts].reverse().map((alert, index) => {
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
    { className: "panel panel-response", id: "response", "data-testid": "panel-denied-restore" },
    h("div", { className: "panel-heading" }, h("div", null, h("div", { className: "eyebrow" }, "RESPONSE & RECOVERY"), h("h2", null, "Denied actions & restore progress"))),
    h(
      "div",
      { className: "subpanel" },
      h("h3", null, "DENIED"),
      deny.length === 0
        ? h("p", { className: "muted" }, "No denial rows.")
        : h(
            "ul",
            { className: "list deny-list", tabIndex: 0, "aria-label": "Denied events" },
            [...deny].reverse().map((row, index) =>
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
        h("span", { className: `badge ${progress.status === "ok" ? "ok" : progress.status === "fail" || progress.status === "aborted" ? "bad" : "neutral"}` }, progress.status || "idle")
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
  const sources = state?.snapshots?.sources || [];
  const matching = alerts.filter((alert) => policyMatches(alert.policy_text, alert.clause_text)).length;
  const metrics = [
    ["BACKUP SOURCES", sources.length, `${sources.filter((source) => source.ok && source.fresh).length} fresh`],
    ["POLICY MATCHES", alerts.length ? `${matching} / ${alerts.length}` : "—", alerts.length ? "recorded alerts" : "no alerts yet"],
    ["DENIED EVENTS", deny.length, "recorded attempts"],
    ["LAST RESTORE", restore.progress?.status === "ok" ? formatElapsed(restore.progress.elapsed_s) : "—", restore.progress?.status === "ok" ? "completed" : (restore.progress?.status || "no restore yet")],
  ];
  return h("div", { className: "app-shell" },
    h("aside", { className: "sidebar" },
      h("div", { className: "brand" }, h("span", { className: "brand-mark", "aria-hidden": "true" }, "R"), h("div", null, h("strong", null, "RASHOMON"), h("small", null, "BACKUP SECURITY"))),
      h("div", { className: "nav-label" }, "WORKSPACE"),
      h("nav", { "aria-label": "Dashboard sections", className: "navigation" },
        h("a", { href: "#overview", className: "nav-active" }, h("span", { "aria-hidden": "true" }, "▦"), "Overview"),
        h("a", { href: "#backups" }, h("span", { "aria-hidden": "true" }, "◫"), "Backups"),
        h("a", { href: "#alerts" }, h("span", { "aria-hidden": "true" }, "◇"), "Alerts"),
        h("a", { href: "#response" }, h("span", { "aria-hidden": "true" }, "↗"), "Recovery")
      ),
      h("div", { className: "sidebar-foot" }, h("span", { className: "status-dot" }), h("div", null, h("strong", null, "Management console"), h("small", null, "Local read-only view")))
    ),
    h("main", { className: "dashboard", id: "overview" },
    h(
      "header",
      { className: "topbar" },
      h(
        "div",
        null,
        h("div", { className: "breadcrumb" }, "WORKSPACE / ", h("span", null, "OVERVIEW")),
        h("h1", null, "Security overview"),
        h(
          "p",
          { className: "muted" },
          "Backup resilience, detection and recovery in one view."
        )
      ),
      h("div", { className: "updated" }, h("span", { className: "status-dot" }), h("div", null, h("strong", null, "LOCAL VIEW"), h("small", null, `Updated: ${state?.generated_at || "—"}`)))
    ),
    h("section", { className: "overview-metrics", "aria-label": "Overview metrics", "data-testid": "overview-metrics" }, metrics.map(([label, value, detail]) => h("div", { className: "metric", key: label }, h("span", { className: "metric-label" }, label), h("strong", { className: "metric-value" }, value), h("span", { className: "metric-detail" }, detail)))),
    h("div", { className: "section-title" }, h("div", null, h("div", { className: "eyebrow" }, "LIVE MONITORING"), h("h2", null, "Operational details")), h("span", null, "Refreshes every 5 seconds")),
    h(
      "div",
      { className: "grid" },
      h(SnapshotsPanel, { snapshots: state?.snapshots }),
      h(ChangeRatePanel, { changeRate: state?.change_rate }),
      h(AlertsPanel, { alerts }),
      h(DeniedRestorePanel, { deny, restore })
    ), h("footer", { className: "footer" }, "RASHOMON  /  RANSOMWARE-READY BACKUP", h("span", null, "READ-ONLY CONSOLE"))
  ));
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
