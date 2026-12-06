import { XMLParser } from "fast-xml-parser";

const parser = new XMLParser({
  ignoreAttributes: false,
  attributeNamePrefix: "@_",
  textNodeName: "#text",
  parseTagValue: false,
  trimValues: true,
});

function asArray(value) {
  if (value == null) return [];
  return Array.isArray(value) ? value : [value];
}

function plainText(value) {
  if (value == null) return "";
  const raw = typeof value === "object" ? (value["#text"] ?? "") : value;
  return String(raw)
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1")
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, " ")
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/\s+/g, " ")
    .trim();
}

function readLink(entry) {
  const link = entry?.link;
  if (typeof link === "string") return link.trim();
  for (const candidate of asArray(link)) {
    if (candidate?.["@_rel"] === "alternate" || !candidate?.["@_rel"]) {
      const href = candidate?.["@_href"];
      if (href) return String(href).trim();
    }
  }
  return "";
}

function parseFeed(xml, fallbackSource) {
  const parsed = parser.parse(xml);
  const root = parsed?.rss ?? parsed?.RDF ?? parsed?.["rdf:RDF"] ?? parsed?.feed ?? parsed;
  const channel = root?.channel ?? root;
  const source = plainText(channel?.title) || fallbackSource;
  const entries = asArray(channel?.item ?? root?.entry);

  return entries.slice(0, 10).map((entry) => {
    const url = readLink(entry);
    const title = plainText(entry?.title);
    const description = plainText(
      entry?.description ??
      entry?.summary ??
      entry?.["content:encoded"] ??
      entry?.content
    );
    return { url, title, description, source };
  }).filter((article) => article.url && article.title);
}

async function sha256Hex(value) {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

async function wasPosted(kv, url) {
  return (await kv.get(`posted:${await sha256Hex(url)}`)) !== null;
}

async function markPosted(kv, url) {
  await kv.put(`posted:${await sha256Hex(url)}`, new Date().toISOString(), {
    expirationTtl: 60 * 60 * 24 * 365,
  });
}

function formatPost(article) {
  const description = article.description
    ? `\n\n${article.description.slice(0, 2800)}`
    : "";
  return `📰 ${article.title}${description}\n\n🔗 ${article.url}`;
}

async function sendTelegram(env, text) {
  const response = await fetch(
    `https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: env.TELEGRAM_CHANNEL_ID,
        text,
        disable_web_page_preview: false,
      }),
    }
  );

  const result = await response.json().catch(() => ({}));
  if (!response.ok || !result.ok) {
    throw new Error(`Telegram API error (${response.status}): ${result.description || "Unknown error"}`);
  }
  return result;
}

async function publishNews(env) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHANNEL_ID) {
    throw new Error("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHANNEL_ID secret.");
  }
  if (!env.NEWS_KV) {
    throw new Error("Missing NEWS_KV binding. Configure the Cloudflare KV namespace first.");
  }

  const feedUrls = String(env.RSS_FEEDS || "")
    .split(",")
    .map((url) => url.trim())
    .filter(Boolean);

  if (feedUrls.length === 0) throw new Error("RSS_FEEDS is empty.");

  const maxArticles = Math.max(1, Math.min(20, Number(env.MAX_ARTICLES_PER_RUN || 3)));
  let posted = 0;
  const errors = [];

  for (const feedUrl of feedUrls) {
    if (posted >= maxArticles) break;

    try {
      const response = await fetch(feedUrl, {
        headers: { "User-Agent": "NewsBot/1.0 (+RSS reader)" },
        signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw new Error(`Feed returned HTTP ${response.status}`);

      const xml = await response.text();
      const articles = parseFeed(xml, new URL(feedUrl).hostname);

      for (const article of articles) {
        if (posted >= maxArticles) break;
        if (await wasPosted(env.NEWS_KV, article.url)) continue;

        // Mark only after Telegram confirms successful delivery.
        await sendTelegram(env, formatPost(article));
        await markPosted(env.NEWS_KV, article.url);
        posted += 1;
      }
    } catch (error) {
      errors.push(`${feedUrl}: ${error.message}`);
    }
  }

  return { posted, errors };
}

export default {
  async scheduled(_controller, env, ctx) {
    ctx.waitUntil(
      publishNews(env).then((result) => {
        console.log("News run completed:", JSON.stringify(result));
      }).catch((error) => {
        console.error("News run failed:", error.message);
        throw error;
      })
    );
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return Response.json({
        ok: true,
        service: "telegram-news-publisher",
        schedule: "hourly",
      });
    }
    return new Response("Telegram News Publisher. Check /health.", {
      status: 200,
    });
  },
};
