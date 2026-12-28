/**
 * SK Cinema - Independent External Offline Monitor (Cloudflare Worker + Cron Trigger)
 *
 * Detects forced terminations (SIGKILL, OOM crashes, Render free-tier suspension)
 * that an in-process SIGTERM handler cannot catch.
 *
 * Setup (Cloudflare Free Tier):
 * 1. Create a new Worker (Start with Hello World!) -> paste this code -> Deploy.
 * 2. Settings -> Triggers -> Cron Triggers -> Add:  */5 * * * *  (checks every 5 minutes)
 * 3. Settings -> Bindings -> Add KV Namespace bound as:  MONITOR_KV
 * 4. Settings -> Variables and Secrets -> Add:
 *      HEALTH_URL  = https://your-active-render-app.onrender.com/health
 *      BOT_TOKEN   = your Telegram bot token
 *      ALERT_CHATS = comma-separated chat IDs (e.g. 123456789,-1001234567890)
 */

async function sendTelegramAlert(botToken, chatIds, text) {
  const url = `https://api.telegram.org/bot${botToken}/sendMessage`;
  for (const chatId of chatIds) {
    try {
      await fetch(url, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ chat_id: chatId, text }),
      });
    } catch (_) {
      // Never throw on alert failure
    }
  }
}

export default {
  async scheduled(event, env, ctx) {
    const healthUrl = (env.HEALTH_URL || "").trim();
    const botToken = (env.BOT_TOKEN || "").trim();
    const chatIds = (env.ALERT_CHATS || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    if (!healthUrl || !botToken || chatIds.length === 0) {
      return;
    }

    let isHealthy = false;
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 8000);
      const resp = await fetch(healthUrl, { signal: controller.signal });
      clearTimeout(timer);
      isHealthy = resp.ok;
    } catch (_) {
      isHealthy = false;
    }

    const prevStatus = env.MONITOR_KV
      ? (await env.MONITOR_KV.get("bot_status")) || "online"
      : "online";

    if (!isHealthy && prevStatus !== "offline") {
      if (env.MONITOR_KV) {
        await env.MONITOR_KV.put("bot_status", "offline");
      }
      await sendTelegramAlert(botToken, chatIds, "❌ Bot is going Offline");
    } else if (isHealthy && prevStatus === "offline") {
      if (env.MONITOR_KV) {
        await env.MONITOR_KV.put("bot_status", "online");
      }
    }
  },
};
