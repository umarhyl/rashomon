import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { Dashboard, REFRESH_MS, App } from "../src/App.js";
import { policyMatches } from "../src/policy.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../../..");
const fixtures = path.join(root, "tests", "fixtures");

function readJsonl(file) {
  return fs
    .readFileSync(file, "utf8")
    .split("\n")
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line));
}

function policyMap() {
  const map = {};
  for (const raw of fs
    .readFileSync(path.join(root, "policies", "alert_policy.txt"), "utf8")
    .split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const [ref, type, body] = line.split("|");
    map[`${ref}|${type}`] = body;
  }
  return map;
}

function fixtureState() {
  const policies = policyMap();
  const alerts = readJsonl(path.join(fixtures, "alerts", "alerts.jsonl")).map(
    (alert) => ({
      ...alert,
      clause_text: policies[`${alert.policy_ref}|${alert.type}`],
    })
  );
  const tampered = {
    ...alerts[0],
    detected_at: "2026-12-14T11:00:00Z",
    policy_text: "TAMPERED alert body that does not match the frozen clause",
  };
  alerts.push(tampered);

  const snapSources = ["snap-app-01.json", "snap-db-01.json"].map((name) => {
    const snap = JSON.parse(
      fs.readFileSync(path.join(fixtures, "snapshots", name), "utf8")
    );
    const latest = snap.snapshots.map((s) => s.time).sort().at(-1);
    return { file: name, ...snap, latest_at: latest, age_seconds: 90000, fresh: true };
  });

  return {
    generated_at: "2026-12-14T10:26:30Z",
    snapshots: { sources: snapSources },
    change_rate: {
      available: false,
      reason: "no schema-shaped producer for a continuous change-rate series yet",
      threshold_files: 200,
      window_s: 600,
    },
    alerts,
    deny: readJsonl(path.join(fixtures, "deny", "deny.jsonl")),
    restore: {
      events: readJsonl(path.join(fixtures, "restore", "restore-latest.jsonl")),
      progress: {
        status: "ok",
        current_step: "report",
        started_at: "2026-12-14T10:15:00Z",
        last_ts: "2026-12-14T10:26:15Z",
        elapsed_s: 675,
        files_done: 500,
        files_total: 500,
        verified: true,
        rto_target_s: 1800,
        rto_ok: true,
      },
    },
  };
}

function renderDashboard(state) {
  return renderToStaticMarkup(React.createElement(Dashboard, { state }));
}

describe("policy comparison", () => {
  it("matches only on identical strings", () => {
    assert.equal(policyMatches("same clause", "same clause"), true);
    assert.equal(policyMatches("recorded", "frozen clause"), false);
    assert.equal(policyMatches("x", null), false);
    assert.equal(policyMatches(undefined, "x"), false);
  });
});

describe("four-panel dashboard from fixtures", () => {
  it("shows honest overview and empty states", () => {
    const html = renderDashboard({ generated_at: null, snapshots: { sources: [] }, alerts: [], deny: [], restore: { events: [], progress: { status: 'idle' } } });
    assert.ok(html.includes('data-testid="overview-metrics"'));
    assert.ok(html.includes('No snapshot caches yet.'));
    assert.ok(html.includes('No alerts.'));
    assert.ok(html.includes('No restore stream yet.'));
    assert.ok(!html.includes('All systems operational'));
  });
  it("renders all four panels with fixture data", () => {
    const html = renderDashboard(fixtureState());
    for (const id of [
      "panel-snapshots",
      "panel-change-rate",
      "panel-alerts",
      "panel-denied-restore",
    ]) {
      assert.ok(html.includes(`data-testid="${id}"`), `missing ${id}`);
    }
    const snapshots = html.slice(
      html.indexOf('data-testid="panel-snapshots"'),
      html.indexOf('data-testid="panel-change-rate"')
    );
    assert.ok(snapshots.includes("app-01"));
    assert.ok(snapshots.includes("Generations: 2"));
    const change = html.slice(
      html.indexOf('data-testid="panel-change-rate"'),
      html.indexOf('data-testid="panel-alerts"')
    );
    assert.ok(change.includes("unavailable"));
    assert.ok(change.includes("200"));
  });

  it("shows MATCH for matching alerts and MISMATCH for tampered policy text", () => {
    const html = renderDashboard(fixtureState());
    assert.equal((html.match(/>MATCH</g) || []).length, 7);
    assert.equal((html.match(/>MISMATCH</g) || []).length, 1);
    assert.ok(html.includes("TAMPERED alert body"));
    assert.ok(
      html.includes("An alert SHALL fire when more than 200 files change")
    );
  });

  it("renders DENIED rows and timed restore progress", () => {
    const html = renderDashboard(fixtureState());
    const panel = html.slice(html.indexOf('data-testid="panel-denied-restore"'));
    assert.ok(panel.includes("DeleteBlob"));
    assert.ok(panel.includes("BlobImmutabilityPolicyProtected (HTTP 409)"));
    assert.ok(panel.includes("500 / 500"));
    assert.ok(panel.includes("report"));
    assert.ok(panel.includes("11m 15s"));
  });
});

describe("change-rate sparkline", () => {
  function stateWithChangeRate(overrides = {}) {
    const samples = readJsonl(
      path.join(fixtures, "change-rate", "change-rate.jsonl")
    );
    const state = fixtureState();
    state.change_rate = {
      available: true,
      stale: false,
      reason: null,
      threshold_files: 200,
      window_s: 600,
      samples,
      latest: samples.at(-1),
      latest_ts: samples.at(-1).ts,
      file_count: samples.at(-1).file_count,
      age_seconds: 2,
      ...overrides,
    };
    return state;
  }

  it("renders the series and a red threshold line at 200 files / 600s", () => {
    const html = renderDashboard(stateWithChangeRate());
    const change = html.slice(
      html.indexOf('data-testid="panel-change-rate"'),
      html.indexOf('data-testid="panel-alerts"')
    );
    assert.ok(change.includes("unavailable") === false);
    assert.ok(change.includes('data-testid="change-rate-sparkline"'));
    assert.ok(change.includes('data-testid="change-rate-series"'));
    assert.ok(change.includes('data-testid="change-rate-threshold"'));
    const threshold = change.match(
      /<line[^>]*data-testid="change-rate-threshold"[^>]*>/
    );
    assert.ok(threshold, "threshold line element missing");
    assert.ok(/stroke="(red|#e[fF][0-9a-fA-F]{4}|#f[0-9a-fA-F]{2})"/.test(threshold[0]));
    assert.ok(change.includes("200"));
    assert.ok(change.includes("600"));
    assert.ok(change.includes("5"));
    assert.ok(change.includes("files in 600s"));
  });

  it("marks a stale series without hiding it", () => {
    const html = renderDashboard(
      stateWithChangeRate({
        stale: true,
        reason: "Latest change-rate sample is 615s old.",
        age_seconds: 615,
      })
    );
    const change = html.slice(
      html.indexOf('data-testid="panel-change-rate"'),
      html.indexOf('data-testid="panel-alerts"')
    );
    assert.ok(change.includes("stale"));
    assert.ok(change.includes("615"));
    assert.ok(change.includes('data-testid="change-rate-sparkline"'));
  });

  it("places points by time and breaks the line across missing polls", () => {
    const state = stateWithChangeRate({samples: [
      {ts: "2026-12-14T09:55:00Z", file_count: 1},
      {ts: "2026-12-14T09:55:30Z", file_count: 2},
      {ts: "2026-12-14T09:57:00Z", file_count: 3},
    ]});
    const html = renderDashboard(state);
    assert.equal((html.match(/data-testid="change-rate-series"/g) || []).length, 2);
    assert.ok(html.includes("84.0,"));
  });

  it("warns when the evaluator window is still warming up or unknown", () => {
    const html = renderDashboard(stateWithChangeRate({observed_s: 30}));
    assert.ok(html.includes("30s of 600s observed"));
    const unknown = renderDashboard(stateWithChangeRate({observed_s: null}));
    assert.ok(unknown.includes("observation coverage unknown"));
  });
});

describe("live refresh", () => {
  it("polls every five seconds", () => {
    assert.equal(REFRESH_MS, 5000);
    assert.equal(typeof App, "function");
  });
});
