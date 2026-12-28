/**
 * SKxLinks — Permanent Link Landing Page (Cloudflare Worker)
 *
 * Route: https://your-domain.com/CODE
 * Shows a professional page + button to open Telegram bot deep link.
 * When you change bot username, only update BOT_USERNAME env here —
 * all old permanent links keep working.
 *
 * Setup:
 * 1. Cloudflare → Workers → Create → paste this file → Deploy
 * 2. Settings → Variables:
 *      BOT_USERNAME   = SKxLinksBot          (current bot, change when bot changes)
 *      API_BASE       = https://your-app.onrender.com   (Render URL, for live title/size)
 *      OWNER_USERNAME = SunilChoudhary08
 *      BRAND_NAME     = SKxLinks
 *      (optional) AUTO_REDIRECT_SEC = 0     (set 3 to auto-open Telegram after 3s)
 * 3. Triggers → Custom Domains → add files.yourdomain.com (or workers.dev URL)
 * 4. Bot env: PUBLIC_DOMAIN=https://files.yourdomain.com
 */

const DEFAULTS = {
  BOT_USERNAME: "SKxLinksBot",
  OWNER_USERNAME: "SunilChoudhary08",
  BRAND_NAME: "SKxLinks",
  AUTO_REDIRECT_SEC: "0",
};

function esc(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function humanSize(bytes) {
  if (!bytes || bytes <= 0) return "";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  let n = Number(bytes);
  while (n >= 1024 && i < u.length - 1) {
    n /= 1024;
    i++;
  }
  return n.toFixed(i === 0 ? 0 : 1) + " " + u[i];
}

function pageHtml({ brand, title, filesCount, sizeLabel, deepLink, owner, channels, autoSec, code }) {
  const chLinks = (channels || [])
    .map(
      (c) =>
        `<a class="chip" href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.title || "Channel")}</a>`
    )
    .join("");

  const autoScript =
    autoSec > 0
      ? `<script>
      let t = ${autoSec};
      const el = document.getElementById('cd');
      const iv = setInterval(() => {
        t--;
        if (el) el.textContent = t;
        if (t <= 0) { clearInterval(iv); window.location.href = ${JSON.stringify(deepLink)}; }
      }, 1000);
    </script>`
      : "";

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
  <meta property="og:title" content="${esc(title)} | ${esc(brand)}" />
  <meta property="og:description" content="${filesCount} file(s) ready on Telegram" />
  <title>${esc(title)} | ${esc(brand)}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Outfit:wght@600;700&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #0b0d12;
      --surface: #141820;
      --border: rgba(255,255,255,0.08);
      --text: #f1f3f7;
      --muted: #9aa3b5;
      --accent: #e8a838;
      --accent-2: #c17f1a;
      --radius: 16px;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: Inter, system-ui, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 24px 16px;
      -webkit-font-smoothing: antialiased;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 36px 28px 28px;
      max-width: 420px;
      width: 100%;
      text-align: center;
      box-shadow: 0 20px 50px rgba(0,0,0,0.35);
    }
    .brand {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 12px;
      margin-bottom: 22px;
      font-family: Outfit, sans-serif;
      font-weight: 700;
      font-size: 1.2rem;
      letter-spacing: -0.02em;
    }
    .brand-mark {
      width: 40px; height: 40px;
      border-radius: 11px;
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      display: grid; place-items: center;
      font-size: 1.15rem;
      color: #111;
      box-shadow: 0 4px 16px rgba(232,168,56,0.35);
    }
    h1 {
      font-size: 1.15rem;
      font-weight: 600;
      line-height: 1.35;
      margin-bottom: 10px;
      word-break: break-word;
    }
    .meta {
      color: var(--muted);
      font-size: 0.9rem;
      margin-bottom: 22px;
    }
    .meta span { margin: 0 6px; }
    a.btn {
      display: block;
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: #111;
      font-weight: 700;
      font-size: 1rem;
      padding: 15px 20px;
      border-radius: 12px;
      text-decoration: none;
      transition: filter .15s, transform .15s;
      box-shadow: 0 6px 20px rgba(232,168,56,0.25);
    }
    a.btn:hover { filter: brightness(1.08); transform: translateY(-1px); }
    a.btn:active { transform: translateY(0); }
    .hint {
      margin-top: 14px;
      font-size: 0.8rem;
      color: var(--muted);
    }
    .chips {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      justify-content: center;
      margin-top: 22px;
    }
    .chip {
      font-size: 0.78rem;
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 6px 12px;
      border-radius: 999px;
      transition: color .15s, border-color .15s;
    }
    .chip:hover { color: var(--accent); border-color: rgba(232,168,56,0.4); }
    .footer {
      margin-top: 28px;
      font-size: 0.82rem;
      color: #6b7385;
    }
    .footer a { color: var(--accent); text-decoration: none; }
    .code {
      margin-top: 16px;
      font-size: 0.72rem;
      color: #555c6b;
      font-family: ui-monospace, monospace;
    }
  </style>
</head>
<body>
  <div class="card">
    <div class="brand">
      <div class="brand-mark">▶</div>
      <span>${esc(brand)}</span>
    </div>
    <h1>${esc(title)}</h1>
    <p class="meta">
      ${filesCount ? `<span>📁 ${filesCount} file${filesCount > 1 ? "s" : ""}</span>` : ""}
      ${sizeLabel ? `<span>·</span><span>${esc(sizeLabel)}</span>` : ""}
    </p>
    <a class="btn" href="${esc(deepLink)}">Open in Telegram</a>
    ${
      autoSec > 0
        ? `<p class="hint">Opening automatically in <strong id="cd">${autoSec}</strong>s…</p>`
        : `<p class="hint">Tap the button to get your files on Telegram</p>`
    }
    ${chLinks ? `<div class="chips">${chLinks}</div>` : ""}
    <div class="footer">
      Owner · <a href="https://t.me/${esc(owner)}" target="_blank" rel="noopener">@${esc(owner)}</a>
    </div>
    <div class="code">${esc(code)}</div>
  </div>
  ${autoScript}
</body>
</html>`;
}

function errorHtml(brand, message, owner) {
  return `<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Link | ${esc(brand)}</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap" rel="stylesheet">
<style>
body{font-family:Inter,sans-serif;background:#0b0d12;color:#f1f3f7;min-height:100vh;display:flex;align-items:center;justify-content:center;margin:0}
.card{background:#141820;border:1px solid rgba(255,255,255,.08);border-radius:16px;padding:32px;max-width:400px;width:90%;text-align:center}
p{color:#9aa3b5;margin:12px 0 0} a{color:#e8a838}
</style></head>
<body><div class="card"><h1 style="font-size:1.1rem;margin:0">${esc(message)}</h1>
<p>Owner · <a href="https://t.me/${esc(owner)}">@${esc(owner)}</a></p></div></body></html>`;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/^\/+|\/+$/g, "");

    const botUser = (env.BOT_USERNAME || DEFAULTS.BOT_USERNAME).replace(/^@/, "");
    const owner = (env.OWNER_USERNAME || DEFAULTS.OWNER_USERNAME).replace(/^@/, "");
    const brand = env.BRAND_NAME || DEFAULTS.BRAND_NAME;
    const apiBase = (env.API_BASE || "").replace(/\/+$/, "");
    const autoSec = parseInt(env.AUTO_REDIRECT_SEC || DEFAULTS.AUTO_REDIRECT_SEC, 10) || 0;

    // Health / root
    if (!path || path === "health") {
      return new Response("SKxLinks Permanent Link Worker OK", { status: 200 });
    }

    // Only allow simple codes (letters, numbers, - _)
    if (!/^[A-Za-z0-9_-]{4,64}$/.test(path)) {
      return new Response(errorHtml(brand, "Invalid link", owner), {
        status: 400,
        headers: { "content-type": "text/html; charset=utf-8" },
      });
    }

    const code = path;
    const deepLink = `https://t.me/${botUser}?start=${code}`;

    let title = `Files · ${code}`;
    let filesCount = 0;
    let sizeLabel = "";
    let channels = [];

    // Optional: live metadata from Render bot API
    if (apiBase) {
      try {
        const controller = new AbortController();
        const t = setTimeout(() => controller.abort(), 6000);
        const resp = await fetch(`${apiBase}/api/link/${encodeURIComponent(code)}`, {
          signal: controller.signal,
        });
        clearTimeout(t);
        if (resp.ok) {
          const data = await resp.json();
          if (data && data.ok) {
            title = data.title || title;
            filesCount = data.files_count || 0;
            sizeLabel = humanSize(data.total_size);
            if (Array.isArray(data.channels)) channels = data.channels;
          } else if (data && data.error === "paused") {
            return new Response(errorHtml(brand, "This link is paused by the owner", owner), {
              status: 403,
              headers: { "content-type": "text/html; charset=utf-8" },
            });
          } else if (data && data.error === "not_found") {
            return new Response(errorHtml(brand, "Link not found or expired", owner), {
              status: 404,
              headers: { "content-type": "text/html; charset=utf-8" },
            });
          }
        }
      } catch (_) {
        // Fall back to generic page — still works via deep link
      }
    }

    const html = pageHtml({
      brand,
      title,
      filesCount,
      sizeLabel,
      deepLink,
      owner,
      channels,
      autoSec,
      code,
    });

    return new Response(html, {
      status: 200,
      headers: {
        "content-type": "text/html; charset=utf-8",
        "cache-control": "public, max-age=60",
      },
    });
  },
};
