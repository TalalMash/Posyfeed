import html from "./index.html";
import etag from "./etag.txt";
const headers = {
  "Content-Type": "text/html; charset=utf-8",
  "ETag": `"${etag.trim()}"`,
  "Cache-Control": "public, max-age=300, stale-while-revalidate=3600",
  "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
};
const ROBOTS = "User-agent: *\nAllow: /\n";
const FAVICON_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" rx="5" fill="#2c4033"/><g fill="#eef3ef" transform="translate(12 12) scale(0.76) translate(-12 -12)"><path d="M13.35 10.65V6.7a4.5 4.5 0 0 1 4.5-4.5h2.95q1 0 1 1v2.95a4.5 4.5 0 0 1-4.5 4.5z"/><path transform="rotate(90 12 12)" d="M13.35 10.65V6.7a4.5 4.5 0 0 1 4.5-4.5h2.95q1 0 1 1v2.95a4.5 4.5 0 0 1-4.5 4.5z"/><path transform="rotate(180 12 12)" d="M13.35 10.65V6.7a4.5 4.5 0 0 1 4.5-4.5h2.95q1 0 1 1v2.95a4.5 4.5 0 0 1-4.5 4.5z"/><path transform="rotate(270 12 12)" d="M13.35 10.65V6.7a4.5 4.5 0 0 1 4.5-4.5h2.95q1 0 1 1v2.95a4.5 4.5 0 0 1-4.5 4.5z"/></g></svg>';
const FAVICON_PNG = Uint8Array.from(atob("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"), (c) => c.charCodeAt(0));
const asset = (data, type, method) => new Response(method === "HEAD" ? null : data, {
  headers: { "Content-Type": type, "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff" },
});
export default {
  fetch(req) {
    if (req.method !== "GET" && req.method !== "HEAD") return new Response("method not allowed\n", { status: 405, headers: { Allow: "GET, HEAD" } });
    const url = new URL(req.url);
    let redir = false;
    if (url.hostname.startsWith("www.")) {
      url.hostname = url.hostname.slice(4);
      redir = true;
    }
    if (url.pathname === "/index.html") {
      url.pathname = "/";
      redir = true;
    }
    if (redir) return new Response(null, { status: 301, headers: { Location: url.toString() } });
    if (url.pathname === "/robots.txt") return asset(ROBOTS, "text/plain; charset=utf-8", req.method);
    if (url.pathname === "/favicon.svg") return asset(FAVICON_SVG, "image/svg+xml", req.method);
    if (url.pathname === "/favicon.png" || url.pathname === "/apple-touch-icon.png") return asset(FAVICON_PNG, "image/png", req.method);
    if (url.pathname !== "/") return new Response("not found\n", { status: 404 });
    const body = (data) => (req.method === "HEAD" ? null : data);
    const seen = (req.headers.get("If-None-Match") || "").split(",").map((t) => t.trim().replace(/^W\//, ""));
    if (seen.includes(headers.ETag)) return new Response(null, { status: 304, headers });
    return new Response(body(html), { headers });
  },
};
