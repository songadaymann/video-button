import { DurableObject } from "cloudflare:workers";
import { route, json } from "./logic.mjs";

export class VideoDownloader extends DurableObject {
  starting;

  async ready() {
    const container = this.ctx.container;
    if (!container.running) container.start({ enableInternet: true });
    await container.setInactivityTimeout(90_000);
    const port = container.getTcpPort(8080);
    for (let attempt = 0; attempt < 100; attempt++) {
      try {
        const response = await port.fetch("http://container/health", { signal: AbortSignal.timeout(1000) });
        await response.body?.cancel();
        if (response.ok) return;
      } catch { /* Wait only for the internal server's readiness. */ }
      await scheduler.wait(200);
    }
    throw new Error("The downloader is still starting. Try again shortly.");
  }

  async fetch(request) {
    if (!this.ctx.container.running && request.method === "DELETE") return json({ ok: true });
    if (!this.ctx.container.running && request.method === "GET") return json({ status: "error", message: "This download expired. Share the link again to restart it." }, 410);
    if (new URL(request.url).pathname === "/v1/jobs" && request.method === "POST") {
      const today = new Date().toISOString().slice(0, 10);
      const allowed = await this.ctx.storage.transaction(async storage => {
        const prior = await storage.get("daily") || { day: today, count: 0 };
        const count = prior.day === today ? prior.count : 0;
        if (count >= 40) return false;
        await storage.put("daily", { day: today, count: count + 1 });
        return true;
      });
      if (!allowed) return json({ status: "error", message: "The daily download limit has been reached. Try again tomorrow." }, 429);
    }
    try {
      this.starting ??= this.ready().finally(() => { this.starting = undefined; });
      await this.starting;
      await this.ctx.container.setInactivityTimeout(90_000);
      const url = new URL(request.url);
      url.protocol = "http:";
      url.host = "container";
      const forwarded = new Request(url, request);
      forwarded.headers.delete("host");
      forwarded.headers.delete("authorization");
      return await this.ctx.container.getTcpPort(8080).fetch(forwarded);
    } catch (error) {
      console.error("Container runtime:", String(error?.message || error).slice(0, 240));
      return json({ status: "error", message: "The downloader is waking up or temporarily unavailable. Try again in a moment." }, 503);
    }
  }
}

export default {
  async fetch(request, env) {
    return route(request, env, incoming => env.DOWNLOADER.getByName("personal").fetch(incoming));
  },
};
