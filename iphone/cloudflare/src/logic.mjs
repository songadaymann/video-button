const JSON_HEADERS = { "Content-Type": "application/json", "Cache-Control": "no-store" };
export const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });

export async function matchesSecret(given, expected) {
  if (!given || !expected) return false;
  const encode = new TextEncoder();
  const [a, b] = await Promise.all([given, expected].map(value => crypto.subtle.digest("SHA-256", encode.encode(value))));
  const left = new Uint8Array(a), right = new Uint8Array(b);
  let difference = 0;
  for (let index = 0; index < left.length; index++) difference |= left[index] ^ right[index];
  return difference === 0;
}

export function validVideoURL(value) {
  if (typeof value !== "string" || value.length > 8192 || /[\x00-\x1f]/.test(value)) return false;
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
        (url.port && !["80", "443"].includes(url.port))) return false;
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    if (!host.includes(".") || host === "localhost" || /\.(?:local|localhost)$/.test(host) || host.includes(":")) return false;
    if (/^\d+(?:\.\d+){3}$/.test(host)) {
      const [a, b] = host.split(".").map(Number);
      if (a === 0 || a === 10 || a === 127 || a >= 224 || (a === 169 && b === 254) ||
          (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 100 && b >= 64 && b <= 127)) return false;
    }
    return true;
  } catch { return false; }
}

function setupHTML(downloadURL) {
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Video Button for iPhone</title>
<style>body{font:17px -apple-system,BlinkMacSystemFont,sans-serif;background:#f5f4f0;color:#222;margin:0;padding:52px 24px}main{max-width:470px;margin:auto}h1{font-size:38px;line-height:1.05;letter-spacing:-1.4px}p,li{line-height:1.6;color:#52524f}a.button{display:block;background:#202820;color:white;text-decoration:none;text-align:center;padding:17px;border-radius:15px;font-weight:650;margin:28px 0 12px}small{font-size:13px;color:#777}a{color:#32533c}ol{padding-left:23px}</style>
<main><small>VIDEO BUTTON · IPHONE</small><h1>A video you want.<br>Straight into Photos.</h1><p>Add this Shortcut once. Then share a video’s link and tap <strong>Save Video to Photos</strong>.</p>
<a class="button" href="${downloadURL}">Get the Shortcut</a><p>This is a one-time setup. If the import screen doesn’t open automatically, tap Safari’s downloads arrow and open <strong>Save Video to Photos.shortcut</strong>.</p>
<ol><li>Open this page in Safari on your iPhone.</li><li>Open the downloaded Shortcut and tap <strong>Add Shortcut</strong>. It is already set to show in the share sheet.</li><li>In a video app or Safari, use Share → <strong>Save Video to Photos</strong>. First use may ask to connect to your downloader and add to Photos; choose Allow.</li></ol>
<p>Use a video’s own post link. Keep the Shortcut running until it finishes. Public videos work where the site permits downloading; some sites block downloaders or require a sign-in.</p>
<small>This is your private installation link. Don’t post or share it publicly.</small></main></html>`;
}

export async function route(request, env, forward) {
  const url = new URL(request.url);
  const path = url.pathname;
  if (path === "/health" && request.method === "GET") return json({ service: "video-button-iphone", version: "0.3.0", ok: true });
  if (path === "/" && request.method === "GET") return new Response("Video Button for iPhone. Use your private installation link.", { headers: { "Content-Type": "text/plain", "Cache-Control": "no-store" } });
  const setup = path.match(/^\/setup\/([a-zA-Z0-9_-]{32,})(\/shortcut)?$/);
  if (setup) {
    if (!await matchesSecret(setup[1], env.INSTALL_TOKEN)) return new Response("Not found", { status: 404 });
    if (request.method !== "GET") return new Response("Method not allowed", { status: 405 });
    if (setup[2]) {
      const file = await env.INSTALL.get("photos.shortcut", "arrayBuffer");
      if (!file) return new Response("Installation is being prepared. Try again shortly.", { status: 503 });
      return new Response(file, { headers: { "Content-Type": "application/x-shortcut", "Content-Disposition": 'attachment; filename="Save Video to Photos.shortcut"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
    }
    return new Response(setupHTML(`${url.origin}${path}/shortcut`), { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'" } });
  }
  if (!/^\/v1\/jobs(?:\/[a-f0-9-]{36}(?:\/file)?)?$/.test(path)) return json({ status: "error", message: "Unknown action." }, 404);
  const token = request.headers.get("Authorization")?.replace(/^Bearer /, "");
  if (!await matchesSecret(token, env.DOWNLOAD_TOKEN)) return json({ status: "error", message: "This Shortcut isn't authorized. Reinstall it using your private setup link." }, 401);
  if (path === "/v1/jobs" && request.method === "POST") {
    if (Number(request.headers.get("Content-Length") || 0) > 16384) return json({ status: "error", message: "Share one video link at a time." }, 413);
    let body;
    try {
      const text = await request.text();
      if (text.length > 16384) throw new Error();
      body = JSON.parse(text);
    } catch { return json({ status: "error", message: "Share a video link." }, 400); }
    if (!validVideoURL(body?.url)) return json({ status: "error", message: "Share a public HTTP or HTTPS video link." }, 400);
    return forward(new Request(request.url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url: body.url }) }));
  }
  if (!["GET", "DELETE"].includes(request.method) || path === "/v1/jobs") return json({ status: "error", message: "Unknown action." }, 405);
  return forward(request);
}
