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

test("polling backs off 3 s, 10 s, 30 s and stops when every job ended", () => {
  assert.equal(pollInterval(["RUNNING"], 0), 3000);
  assert.equal(pollInterval(["QUEUED", "COMPLETED"], 9), 3000);
  assert.equal(pollInterval(["STARTING"], 10), 10000);
  assert.equal(pollInterval(["RUNNING"], 20), 30000);
  assert.equal(pollInterval(["COMPLETED", "FAILED"], 0), false);
  assert.equal(pollInterval([], 0), false);
  assert.equal(pollInterval(undefined, 0), false);
});
