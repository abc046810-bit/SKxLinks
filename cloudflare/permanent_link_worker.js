/**
 * SKxLinks — Premium Permanent Link Landing Page
 * Cloudflare Worker (complete, no placeholders)
 *
 * Setup Variables:
 *   BOT_USERNAME      = SKxLinksBot
 *   API_BASE          = https://your-app.onrender.com
 *   OWNER_USERNAME    = SunilChoudhary08
 *   BRAND_NAME        = SKxLinks
 *   AUTO_REDIRECT_SEC = 0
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
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let n = Number(bytes);
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i++;
  }
  return n.toFixed(i === 0 ? 0 : 1) + " " + units[i];
}

function pageHtml(opts) {
  const brand = opts.brand;
  const title = opts.title;
  const filesCount = opts.filesCount;
  const sizeLabel = opts.sizeLabel;
  const deepLink = opts.deepLink;
  const owner = opts.owner;
  const channels = opts.channels || [];
  const autoSec = opts.autoSec || 0;
  const code = opts.code;

  let chLinks = "";
  for (let i = 0; i < channels.length; i++) {
    const c = channels[i];
    chLinks +=
      '<a class="chip" href="' +
      esc(c.url) +
      '" target="_blank" rel="noopener">' +
      esc(c.title || "Channel") +
      "</a>";
  }

  let autoScript = "";
  if (autoSec > 0) {
    autoScript =
      "<script>" +
      "let t=" +
      autoSec +
      ";" +
      "const el=document.getElementById('cd');" +
      "const iv=setInterval(function(){" +
      "t--;" +
      "if(el)el.textContent=t;" +
      "if(t<=0){clearInterval(iv);location.href=" +
      JSON.stringify(deepLink) +
      ";}" +
      "},1000);" +
      "</script>";
  }

  const metaFiles = filesCount
    ? "<span>📁 " + filesCount + " file" + (filesCount > 1 ? "s" : "") + "</span>"
    : "";
  const metaSize = sizeLabel
    ? "<span>·</span><span>" + esc(sizeLabel) + "</span>"
    : "";
  const hint =
    autoSec > 0
      ? '<p class="hint">Opening in <strong id="cd">' +
        autoSec +
        "</strong>s…</p>"
      : '<p class="hint">Tap to get your files on Telegram</p>';
  const chipsBlock = chLinks
    ? '<div class="chips">' + chLinks + "</div>"
    : "";

  return (
    "<!DOCTYPE html>" +
    '<html lang="en">' +
    "<head>" +
    '<meta charset="UTF-8"/>' +
    '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1"/>' +
    '<meta property="og:title" content="' +
    esc(title) +
    " | " +
    esc(brand) +
    '"/>' +
    '<meta property="og:description" content="' +
    (filesCount || "") +
    ' file(s) ready on Telegram"/>' +
    "<title>" +
    esc(title) +
    " | " +
    esc(brand) +
    "</title>" +
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Outfit:wght@600;700&display=swap" rel="stylesheet">' +
    "<style>" +
    ":root{" +
    "--bg:#07090f;" +
    "--surface:rgba(20,24,36,.78);" +
    "--border:rgba(255,255,255,.09);" +
    "--text:#f3f5f9;" +
    "--muted:#9aa3b5;" +
    "--accent:#e8a838;" +
    "--accent2:#c17f1a;" +
    "}" +
    "*{box-sizing:border-box;margin:0;padding:0}" +
    "html,body{min-height:100%}" +
    "body{" +
    "font-family:Inter,system-ui,sans-serif;" +
    "color:var(--text);" +
    "display:flex;" +
    "align-items:center;" +
    "justify-content:center;" +
    "padding:28px 16px;" +
    "overflow-x:hidden;" +
    "background:var(--bg);" +
    "}" +
    ".bg{" +
    "position:fixed;" +
    "inset:0;" +
    "z-index:-1;" +
    "overflow:hidden;" +
    "background:" +
    "radial-gradient(1200px 600px at 10% -10%,rgba(232,168,56,.18),transparent 55%)," +
    "radial-gradient(900px 500px at 90% 10%,rgba(80,120,255,.12),transparent 50%)," +
    "radial-gradient(700px 400px at 50% 100%,rgba(232,168,56,.08),transparent 45%)," +
    "var(--bg);" +
    "}" +
    ".orb{" +
    "position:absolute;" +
    "border-radius:50%;" +
    "filter:blur(40px);" +
    "opacity:.55;" +
    "animation:float 14s ease-in-out infinite;" +
    "}" +
    ".orb.a{" +
    "width:280px;" +
    "height:280px;" +
    "left:-40px;" +
    "top:20%;" +
    "background:rgba(232,168,56,.25);" +
    "}" +
    ".orb.b{" +
    "width:220px;" +
    "height:220px;" +
    "right:-30px;" +
    "bottom:15%;" +
    "background:rgba(90,130,255,.2);" +
    "animation-delay:-4s;" +
    "}" +
    ".orb.c{" +
    "width:160px;" +
    "height:160px;" +
    "left:40%;" +
    "top:60%;" +
    "background:rgba(240,193,75,.12);" +
    "animation-delay:-7s;" +
    "}" +
    "@keyframes float{" +
    "0%,100%{transform:translate(0,0) scale(1)}" +
    "33%{transform:translate(22px,-28px) scale(1.08)}" +
    "66%{transform:translate(-16px,14px) scale(.96)}" +
    "}" +
    ".grid{" +
    "position:absolute;" +
    "inset:0;" +
    "opacity:.07;" +
    "background-image:" +
    "linear-gradient(rgba(255,255,255,.5) 1px,transparent 1px)," +
    "linear-gradient(90deg,rgba(255,255,255,.5) 1px,transparent 1px);" +
    "background-size:48px 48px;" +
    "mask-image:radial-gradient(ellipse at center,black 20%,transparent 70%);" +
    "}" +
    ".card{" +
    "width:100%;" +
    "max-width:420px;" +
    "background:var(--surface);" +
    "border:1px solid var(--border);" +
    "border-radius:22px;" +
    "padding:40px 30px 30px;" +
    "text-align:center;" +
    "backdrop-filter:blur(20px);" +
    "-webkit-backdrop-filter:blur(20px);" +
    "box-shadow:0 28px 70px rgba(0,0,0,.5),inset 0 1px 0 rgba(255,255,255,.07);" +
    "animation:rise .7s ease-out both;" +
    "}" +
    "@keyframes rise{" +
    "from{opacity:0;transform:translateY(18px) scale(.98)}" +
    "to{opacity:1;transform:translateY(0) scale(1)}" +
    "}" +
    ".brand{" +
    "display:flex;" +
    "align-items:center;" +
    "justify-content:center;" +
    "gap:12px;" +
    "margin-bottom:22px;" +
    "font-family:Outfit,sans-serif;" +
    "font-weight:700;" +
    "font-size:1.25rem;" +
    "letter-spacing:-.02em;" +
    "}" +
    ".mark{" +
    "width:44px;" +
    "height:44px;" +
    "border-radius:13px;" +
    "background:linear-gradient(135deg,var(--accent),var(--accent2));" +
    "display:grid;" +
    "place-items:center;" +
    "color:#111;" +
    "font-size:1.15rem;" +
    "box-shadow:0 8px 28px rgba(232,168,56,.4);" +
    "animation:pulse 3.2s ease-in-out infinite;" +
    "}" +
    "@keyframes pulse{" +
    "0%,100%{box-shadow:0 8px 28px rgba(232,168,56,.35);transform:scale(1)}" +
    "50%{box-shadow:0 10px 36px rgba(232,168,56,.55);transform:scale(1.04)}" +
    "}" +
    "h1{" +
    "font-size:1.15rem;" +
    "font-weight:600;" +
    "line-height:1.4;" +
    "margin-bottom:10px;" +
    "word-break:break-word;" +
    "}" +
    ".meta{" +
    "color:var(--muted);" +
    "font-size:.9rem;" +
    "margin-bottom:22px;" +
    "}" +
    ".meta span{margin:0 5px}" +
    "a.btn{" +
    "display:block;" +
    "position:relative;" +
    "overflow:hidden;" +
    "text-decoration:none;" +
    "font-weight:700;" +
    "font-size:1rem;" +
    "padding:16px 18px;" +
    "border-radius:14px;" +
    "color:#111;" +
    "background:linear-gradient(135deg,var(--accent),var(--accent2));" +
    "box-shadow:0 12px 32px rgba(232,168,56,.32);" +
    "transition:transform .18s,filter .18s,box-shadow .18s;" +
    "}" +
    "a.btn::after{" +
    "content:'';" +
    "position:absolute;" +
    "top:0;left:-120%;" +
    "width:60%;height:100%;" +
    "background:linear-gradient(90deg,transparent,rgba(255,255,255,.35),transparent);" +
    "animation:shimmer 2.8s ease-in-out infinite;" +
    "}" +
    "@keyframes shimmer{" +
    "0%{left:-120%}" +
    "60%,100%{left:140%}" +
    "}" +
    "a.btn:hover{" +
    "filter:brightness(1.08);" +
    "transform:translateY(-2px);" +
    "box-shadow:0 16px 40px rgba(232,168,56,.42);" +
    "}" +
    ".hint{" +
    "margin-top:14px;" +
    "font-size:.8rem;" +
    "color:var(--muted);" +
    "}" +
    ".chips{" +
    "display:flex;" +
    "flex-wrap:wrap;" +
    "gap:8px;" +
    "justify-content:center;" +
    "margin-top:22px;" +
    "}" +
    ".chip{" +
    "font-size:.76rem;" +
    "color:var(--muted);" +
    "border:1px solid var(--border);" +
    "padding:6px 12px;" +
    "border-radius:999px;" +
    "text-decoration:none;" +
    "transition:color .15s,border-color .15s;" +
    "}" +
    ".chip:hover{" +
    "color:var(--accent);" +
    "border-color:rgba(232,168,56,.45);" +
    "}" +
    ".footer{" +
    "margin-top:26px;" +
    "font-size:.82rem;" +
    "color:#6b7385;" +
    "}" +
    ".footer a{" +
    "color:var(--accent);" +
    "text-decoration:none;" +
    "}" +
    ".code{" +
    "margin-top:14px;" +
    "font-size:.7rem;" +
    "color:#4e5566;" +
    "font-family:ui-monospace,monospace;" +
    "}" +
    "</style>" +
    "</head>" +
    "<body>" +
    '<div class="bg">' +
    '<div class="grid"></div>' +
    '<div class="orb a"></div>' +
    '<div class="orb b"></div>' +
    '<div class="orb c"></div>' +
    "</div>" +
    '<div class="card">' +
    '<div class="brand">' +
    '<div class="mark">▶</div>' +
    "<span>" +
    esc(brand) +
    "</span>" +
    "</div>" +
    "<h1>" +
    esc(title) +
    "</h1>" +
    '<p class="meta">' +
    metaFiles +
    metaSize +
    "</p>" +
    '<a class="btn" href="' +
    esc(deepLink) +
    '">Get Files on Telegram</a>' +
    hint +
    chipsBlock +
    '<div class="footer">Owner · <a href="https://t.me/' +
    esc(owner) +
    '" target="_blank" rel="noopener">@' +
    esc(owner) +
    "</a></div>" +
    '<div class="code">' +
    esc(code) +
    "</div>" +
    "</div>" +
    autoScript +
    "</body>" +
    "</html>"
  );
}

function errorHtml(brand, message, owner) {
  return (
    "<!DOCTYPE html>" +
    '<html lang="en">' +
    "<head>" +
    '<meta charset="UTF-8"/>' +
    '<meta name="viewport" content="width=device-width,initial-scale=1"/>' +
    "<title>" +
    esc(brand) +
    "</title>" +
    "<style>" +
    "body{" +
    "font-family:Inter,system-ui,sans-serif;" +
    "background:#07090f;" +
    "color:#f3f5f9;" +
    "min-height:100vh;" +
    "display:flex;" +
    "align-items:center;" +
    "justify-content:center;" +
    "margin:0;" +
    "}" +
    ".card{" +
    "background:rgba(20,24,36,.85);" +
    "border:1px solid rgba(255,255,255,.08);" +
    "border-radius:18px;" +
    "padding:32px;" +
    "max-width:400px;" +
    "width:90%;" +
    "text-align:center;" +
    "}" +
    "p{color:#9aa3b5;margin-top:12px}" +
    "a{color:#e8a838}" +
    "</style>" +
    "</head>" +
    "<body>" +
    '<div class="card">' +
    '<h1 style="font-size:1.1rem;margin:0">' +
    esc(message) +
    "</h1>" +
    "<p>Owner · <a href=\"https://t.me/" +
    esc(owner) +
    '">@' +
    esc(owner) +
    "</a></p>" +
    "</div>" +
    "</body>" +
    "</html>"
  );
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

    if (!path || path === "health") {
      return new Response("SKxLinks Permanent Link Worker OK", { status: 200 });
    }

    if (!/^[A-Za-z0-9_-]{4,64}$/.test(path)) {
      return new Response(errorHtml(brand, "Invalid link", owner), {
        status: 400,
        headers: { "content-type": "text/html; charset=utf-8" },
      });
    }

    const code = path;
    const deepLink = "https://t.me/" + botUser + "?start=" + code;

    let title = "Files · " + code;
    let filesCount = 0;
    let sizeLabel = "";
    let channels = [];

    if (apiBase) {
      try {
        const controller = new AbortController();
        const timer = setTimeout(function () {
          controller.abort();
        }, 6000);
        const resp = await fetch(
          apiBase + "/api/link/" + encodeURIComponent(code),
          { signal: controller.signal }
        );
        clearTimeout(timer);

        if (resp.ok) {
          const data = await resp.json();
          if (data && data.ok) {
            title = data.title || title;
            filesCount = data.files_count || 0;
            sizeLabel = humanSize(data.total_size);
            if (Array.isArray(data.channels)) {
              channels = data.channels;
            }
          } else if (data && data.error === "paused") {
            return new Response(
              errorHtml(brand, "This link is paused by the owner", owner),
              {
                status: 403,
                headers: { "content-type": "text/html; charset=utf-8" },
              }
            );
          } else if (data && data.error === "not_found") {
            return new Response(
              errorHtml(brand, "Link not found or expired", owner),
              {
                status: 404,
                headers: { "content-type": "text/html; charset=utf-8" },
              }
            );
          }
        }
      } catch (e) {
        // API fail → still show page with deep link
      }
    }

    const html = pageHtml({
      brand: brand,
      title: title,
      filesCount: filesCount,
      sizeLabel: sizeLabel,
      deepLink: deepLink,
      owner: owner,
      channels: channels,
      autoSec: autoSec,
      code: code,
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
