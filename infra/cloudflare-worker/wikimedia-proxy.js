const UPSTREAM = "https://api.wikimedia.org";

function jsonResponse(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*" },
  });
}

export default {
  async fetch(request) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "access-control-allow-origin": "*",
          "access-control-allow-methods": "GET, OPTIONS",
          "access-control-allow-headers": "accept, content-type",
        },
      });
    }
    if (request.method !== "GET") return jsonResponse({ error: "method_not_allowed" }, 405);
    if (url.pathname === "/health") {
      return jsonResponse({ ok: true, upstream: UPSTREAM, allow: "/feed/v1/wikipedia/*" });
    }
    const batch = url.pathname.match(/^\/batch-selected\/(\d{1,2})$/);
    if (batch) {
      const month = Number(batch[1]);
      if (month < 1 || month > 12) return jsonResponse({ error: "bad_month" }, 400);
      const days = new Date(Date.UTC(2024, month, 0)).getUTCDate();
      const jobs = [];
      for (let day = 1; day <= days; day++) {
        const target = `${UPSTREAM}/feed/v1/wikipedia/zh/onthisday/selected/${month}/${day}`;
        jobs.push(
          fetch(target, {
            headers: {
              "user-agent": "history-timeline-wikimedia-proxy/1.0 (personal research; contact: zdbpython@users.noreply.github.com)",
              accept: "application/json",
            },
          })
            .then(async (r) => ({ day, status: r.status, body: await r.json() }))
            .catch((e) => ({ day, error: String(e) }))
        );
      }
      const results = await Promise.all(jobs);
      return jsonResponse({ month, days: results });
    }
    const range = url.pathname.match(/^\/batch-range\/(\d{1,2})\/(\d{1,2})\/(\d{1,2})$/);
    if (range) {
      const month = Number(range[1]);
      const start = Number(range[2]);
      const end = Number(range[3]);
      if (month < 1 || month > 12 || start < 1 || end < start || end - start > 9) {
        return jsonResponse({ error: "bad_range" }, 400);
      }
      const jobs = [];
      for (let day = start; day <= end; day++) {
        const target = `${UPSTREAM}/feed/v1/wikipedia/zh/onthisday/selected/${month}/${day}`;
        jobs.push(
          fetch(target, {
            headers: {
              "user-agent": "history-timeline-wikimedia-proxy/1.0 (personal research; contact: zdbpython@users.noreply.github.com)",
              accept: "application/json",
            },
          })
            .then(async (r) => ({ day, status: r.status, body: await r.json() }))
            .catch((e) => ({ day, error: String(e) }))
        );
      }
      return jsonResponse({ month, start, end, days: await Promise.all(jobs) });
    }
    if (!url.pathname.startsWith("/feed/v1/wikipedia/")) {
      return jsonResponse({ error: "path_not_allowed", allow: "/feed/v1/wikipedia/*" }, 404);
    }

    const target = UPSTREAM + url.pathname + url.search;
    try {
      const upstream = await fetch(target, {
        headers: {
          "user-agent": "history-timeline-wikimedia-proxy/1.0 (personal research; contact: zdbpython@users.noreply.github.com)",
          accept: "application/json",
        },
      });
      const headers = new Headers(upstream.headers);
      headers.set("access-control-allow-origin", "*");
      headers.set("cache-control", "public, max-age=3600");
      headers.delete("set-cookie");
      return new Response(upstream.body, { status: upstream.status, headers });
    } catch (err) {
      return jsonResponse({ error: "upstream_failed", detail: String(err) }, 502);
    }
  },
};
