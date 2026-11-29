import test from "node:test";
import assert from "node:assert/strict";
import { route, validVideoURL } from "../cloudflare/src/logic.mjs";

const env = { DOWNLOAD_TOKEN: "private-test-token", INSTALL_TOKEN: "s".repeat(40),
  INSTALL: { async get() { return new Uint8Array([1, 2, 3]).buffer; } } };

test("unauthorized requests never wake a container", async () => {
  let calls = 0;
  const response = await route(new Request("https://video.test/v1/jobs", { method: "POST", body: '{}' }), env, () => { calls++; });
  assert.equal(response.status, 401);
  assert.equal(calls, 0);
});

test("invalid URLs are rejected before starting a download", async () => {
  for (const url of ["file:///etc/passwd", "https://127.0.0.1/a", "https://2130706433/a", "https://10.0.0.1/a", "https://192.168.1.1/a", "http://169.254.169.254/", "https://user:secret@video.example/a", "http://localhost/a", "http://server.local/a", "https://video.example:8080/a"]) {
    assert.equal(validVideoURL(url), false, url);
    const response = await route(new Request("https://video.test/v1/jobs", { method: "POST",
      headers: { Authorization: `Bearer ${env.DOWNLOAD_TOKEN}` }, body: JSON.stringify({ url }) }), env,
      () => assert.fail("must not start a container"));
    assert.equal(response.status, 400);
  }
});

test("authorized public video creates a job without forwarding the credential", async () => {
  const response = await route(new Request("https://video.test/v1/jobs", { method: "POST",
    headers: { Authorization: `Bearer ${env.DOWNLOAD_TOKEN}` }, body: JSON.stringify({ url: "https://www.youtube.com/watch?v=example", ignored: "not sent" }) }), env,
    async request => {
      assert.equal(request.headers.has("Authorization"), false);
      assert.deepEqual(await request.json(), { url: "https://www.youtube.com/watch?v=example" });
      return new Response("created", { status: 202 });
    });
  assert.equal(response.status, 202);
});

test("private installation URL protects the credential-bearing Shortcut", async () => {
  const wrong = await route(new Request(`https://video.test/setup/${"x".repeat(40)}/shortcut`), env, () => assert.fail());
  assert.equal(wrong.status, 404);
  const right = await route(new Request(`https://video.test/setup/${env.INSTALL_TOKEN}/shortcut`), env, () => assert.fail());
  assert.equal(right.status, 200);
  assert.equal(right.headers.get("Content-Type"), "application/x-shortcut");
  assert.equal(right.headers.get("Cache-Control"), "no-store");
});

test("health and setup don't start the downloader", async () => {
  for (const path of ["/health", `/setup/${env.INSTALL_TOKEN}`]) {
    const response = await route(new Request(`https://video.test${path}`), env, () => assert.fail());
    assert.equal(response.status, 200);
  }
});
