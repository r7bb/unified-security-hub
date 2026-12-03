import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import ts from "typescript";

async function load(name) {
  const source = readFileSync(new URL(`../lib/${name}.ts`, import.meta.url), "utf8");
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } });
  return import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
}

const { csvCell, toCsv } = await load("csv");
const { pollInterval } = await load("polling");
const { isHttps } = await load("format");
const { branchOptions, projectOptions } = await load("options");
const { hubHeaders } = await load("api/client");
const { axisFor, scanPoints, summarize } = await load("trends");

test("csv cells that start like formulas are marked as text", () => {
  for (const value of ["=SUM(A1)", "+1", "-1", "@cmd", "\tx"]) {
    assert.ok(csvCell(value).includes(`'${value}`), value);
  }
});

test("csv quotes commas, quotes and newlines", () => {
  assert.equal(csvCell('a,"b"'), '"a,""b"""');
  assert.equal(csvCell("one\ntwo"), '"one\ntwo"');
  assert.equal(csvCell(null), "");
  assert.equal(toCsv(["a", "b"], [[1, "x,y"]]), 'a,b\r\n1,"x,y"');
});

const NOW = Date.parse("2026-12-02T12:00:00Z");
const job = (status, secondsAgo, extra = {}) => ({ status, created_at: new Date(NOW - secondsAgo * 1000).toISOString(), ...extra });

test("polling backs off 3 s, 10 s, 30 s by the age of the newest live job and stops when every job ended", () => {
  assert.equal(pollInterval([job("RUNNING", 0)], NOW), 3000);
  assert.equal(pollInterval([job("QUEUED", 29), job("COMPLETED", 900)], NOW), 3000);
  assert.equal(pollInterval([job("STARTING", 30)], NOW), 10000);
  assert.equal(pollInterval([job("RUNNING", 130)], NOW), 30000);
  assert.equal(pollInterval([job("COMPLETED", 0), job("FAILED", 0)], NOW), false);
  assert.equal(pollInterval([], NOW), false);
  assert.equal(pollInterval(undefined, NOW), false);
});

test("a new scan next to old finished ones is polled at 3 s again", () => {
  assert.equal(pollInterval([job("QUEUED", 1), job("COMPLETED", 3600), job("RUNNING", 600)], NOW), 3000);
});

test("a job with no usable timestamp counts as new, and a stale upload stops polling", () => {
  assert.equal(pollInterval([{ status: "RUNNING" }], NOW), 3000);
  assert.equal(pollInterval([{ status: "RUNNING", created_at: "not a date" }], NOW), 3000);
  assert.equal(pollInterval([job("AWAITING_UPLOAD", 60)], NOW), 10000);
  assert.equal(pollInterval([job("AWAITING_UPLOAD", 20 * 60)], NOW), false);
});

test("only https report links are rendered", () => {
  assert.equal(isHttps("https://bucket.s3.amazonaws.com/report?X-Amz=1"), true);
  assert.equal(isHttps("javascript:alert(1)"), false);
  assert.equal(isHttps("http://example.com/x"), false);
  assert.equal(isHttps("/relative"), false);
});

const listed = [
  { project: "demo", branches: ["main", "feature/x"] },
  { project: "juice", branches: ["main"] },
];

test("project options come from the API once it answers, so a stale remembered project is not offered", () => {
  assert.deepEqual(projectOptions(listed, ["gone/after-destroy"]), ["demo", "juice"]);
  assert.deepEqual(projectOptions([], ["gone/after-destroy"]), []);
});

test("project options fall back to this browser's history while the API list is missing", () => {
  assert.deepEqual(projectOptions(undefined, ["a", "b", "a"]), ["a", "b"]);
  assert.deepEqual(projectOptions(undefined, undefined), []);
});

test("branch options are the project's scanned branches plus the usual ones, without repeats", () => {
  assert.deepEqual(branchOptions(listed, "demo", ["stale"]), ["main", "feature/x", "master", "develop"]);
  assert.deepEqual(branchOptions(listed, " demo ", []), ["main", "feature/x", "master", "develop"]);
  assert.deepEqual(branchOptions(listed, "new/project", ["stale"]), ["main", "master", "develop"]);
});

test("branch options fall back to recent branches when the API list is missing", () => {
  assert.deepEqual(branchOptions(undefined, "demo", ["topic", "main"]), ["topic", "main", "master", "develop"]);
});

test("a write with no body is still sent as JSON, because the BFF refuses a POST that is not (start and verify)", () => {
  assert.deepEqual(hubHeaders({ method: "POST" }), { "content-type": "application/json" });
  assert.deepEqual(hubHeaders({ method: "post" }), { "content-type": "application/json" });
  assert.deepEqual(hubHeaders({ method: "POST", body: "{}" }), { "content-type": "application/json" });
  assert.deepEqual(hubHeaders(undefined), {});
  assert.deepEqual(hubHeaders({ method: "GET" }), {});
});

const done = (id, createdAt, results, status = "COMPLETED") => ({ job_id: id, status, created_at: createdAt, scan_types: Object.keys(results), results });
const counts = (c) => ({ counts: { NEW: 0, OPEN: 0, FIXED: 0, REGRESSED: 0, SUPPRESSED: 0, ...c } });

test("trend points come out oldest first, from finished jobs only, with scan types added together", () => {
  const jobs = [
    done("c", "2026-12-03T10:00:00Z", { sast: { ...counts({ NEW: 1, OPEN: 2 }), gate_passed: false }, pentest: { ...counts({ REGRESSED: 1, FIXED: 3 }), gate_passed: true } }),
    { job_id: "r", status: "RUNNING", created_at: "2026-12-03T09:30:00Z" },
    { job_id: "f", status: "FAILED", created_at: "2026-12-03T09:00:00Z" },
    done("a", "2026-12-02T10:00:00Z", { sast: { ...counts({ NEW: 4 }), gate_passed: false } }),
  ];
  const points = scanPoints(jobs);
  assert.deepEqual(points.map((p) => p.jobId), ["a", "c"]);
  assert.equal(points[1].newOrRegressed, 2);
  assert.equal(points[1].open, 2);
  assert.equal(points[1].fixed, 3);
  assert.equal(points[1].gate, "failed", "one failed scan type fails the whole job");
});

test("a job with no gate result is shown but not judged, and only the newest scans are kept", () => {
  const many = Array.from({ length: 30 }, (_, i) => done(`j${i}`, `2026-12-01T00:${String(i).padStart(2, "0")}:00Z`, { sast: counts({ OPEN: 1 }) }));
  const points = scanPoints(many, 20);
  assert.equal(points.length, 20);
  assert.equal(points[0].jobId, "j19", "the 20 newest, oldest of them first");
  assert.equal(points[0].gate, "none");
  assert.equal(summarize(many, points).gatePassRate, null);
});

test("summary counts the gate pass rate, the latest scan and failed jobs", () => {
  const jobs = [
    done("3", "2026-12-03T00:00:00Z", { sast: { ...counts({ NEW: 2 }), gate_passed: false } }),
    done("2", "2026-12-02T00:00:00Z", { sast: { ...counts({ OPEN: 2, FIXED: 1 }), gate_passed: true } }),
    done("1", "2026-12-01T00:00:00Z", { sast: { ...counts({ NEW: 2 }), gate_passed: true } }),
    { job_id: "x", status: "FAILED" },
  ];
  const summary = summarize(jobs, scanPoints(jobs));
  assert.equal(summary.completed, 3);
  assert.equal(summary.failed, 1);
  assert.ok(Math.abs(summary.gatePassRate - 2 / 3) < 1e-9);
  assert.equal(summary.latestNewOrRegressed, 2);
  assert.equal(summary.fixedInRange, 1);
  assert.equal(summarize([], []).latestNewOrRegressed, null);
});

test("the chart axis is four equal whole-number steps that hold the tallest bar", () => {
  assert.deepEqual(axisFor(0), { ceiling: 4, ticks: [0, 1, 2, 3, 4] });
  assert.deepEqual(axisFor(3), { ceiling: 4, ticks: [0, 1, 2, 3, 4] });
  assert.deepEqual(axisFor(21), { ceiling: 24, ticks: [0, 6, 12, 18, 24] });
  for (const max of [1, 7, 9, 21, 99, 150, 1000]) {
    const { ceiling, ticks } = axisFor(max);
    assert.ok(ceiling >= max, `${max} fits under ${ceiling}`);
    assert.ok(ticks.every((t) => Number.isInteger(t)));
  }
});
