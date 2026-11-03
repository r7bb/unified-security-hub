import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import ts from "typescript";

// Use the existing compiler so the same Node test command works on Node 22 and newer.
const source = readFileSync(new URL("../lib/http.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext } });
const {
  clientAddress,
  clearSignInFailures,
  cookieIsSecure,
  postFromThisSite,
  recordSignInFailure,
  signInBlocked,
} = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);

function request(headers = {}, url = "http://console.test/login/session") {
  return new Request(url, { headers });
}

test("changing a forged forwarding prefix cannot evade the sign-in limit", () => {
  const actual = "192.0.2.10";
  clearSignInFailures(actual);
  try {
    for (let i = 0; i < 8; i++) {
      const address = clientAddress(request({ "x-forwarded-for": `198.51.100.${i}, ${actual}` }));
      recordSignInFailure(address);
    }
    const ninth = clientAddress(request({ "x-forwarded-for": `198.51.100.99, ${actual}` }));
    assert.equal(signInBlocked(ninth), true);
    assert.equal(ninth, actual);
  } finally {
    clearSignInFailures(actual);
  }
});

test("the ALB-added address is the final hop, including IPv6", () => {
  assert.equal(clientAddress(request({ "x-forwarded-for": "forged, 2001:db8::1" })), "2001:db8::1");
  assert.equal(clientAddress(request()), "unknown");
  assert.equal(clientAddress(request({ "x-forwarded-for": "forged, " })), "unknown");
});

test("the eight-failure window expires and successful login can clear it", () => {
  const address = "192.0.2.20";
  try {
    for (let i = 0; i < 8; i++) recordSignInFailure(address, 1000);
    assert.equal(signInBlocked(address, 1001), true);
    assert.equal(signInBlocked(address, 601000), false);
    recordSignInFailure(address, 601000);
    assert.equal(signInBlocked(address, 601001), false);
    clearSignInFailures(address);
    assert.equal(signInBlocked(address, 601001), false);
  } finally {
    clearSignInFailures(address);
  }
});

test("cookie security follows the ALB protocol and falls back to the request URL", () => {
  assert.equal(cookieIsSecure(request({ "x-forwarded-proto": "http" })), false);
  assert.equal(cookieIsSecure(request({ "x-forwarded-proto": "https" })), true);
  assert.equal(cookieIsSecure(request({}, "https://console.test/login/session")), true);
});

test("POSTs require JSON and an Origin matching the public host and protocol", () => {
  const valid = { "content-type": "application/json; charset=utf-8", origin: "https://console.test",
    host: "console.test", "x-forwarded-proto": "https" };
  assert.equal(postFromThisSite(request(valid)), true);
  assert.equal(postFromThisSite(request({ ...valid, origin: "https://elsewhere.test" })), false);
  assert.equal(postFromThisSite(request({ ...valid, origin: "" })), false);
  assert.equal(postFromThisSite(request({ ...valid, "content-type": "text/plain" })), false);
});
