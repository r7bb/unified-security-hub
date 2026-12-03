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
