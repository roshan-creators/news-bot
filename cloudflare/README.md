# Serverless Telegram News Publisher (Cloudflare Workers)

This adds an **hourly serverless publisher** alongside the existing FastAPI dashboard in the repository root. It does not replace or modify `app.py`, `requirements.txt`, or the current dashboard.

## How it works

1. Cloudflare Cron Triggers run the Worker at minute 0 of every hour (UTC).
2. The Worker fetches each URL in `RSS_FEEDS`.
3. It parses RSS 2.0 and Atom feeds and considers up to 10 recent entries per feed.
4. It skips article URLs already recorded in Cloudflare KV.
5. It sends up to `MAX_ARTICLES_PER_RUN` posts per run to Telegram.
6. It records an article in KV only after Telegram confirms successful delivery.

The message format follows the current repository implementation: headline, optional feed description, and original article link. The current `app.py` function named `ai_post()` does not call an AI service; it currently formats a headline and link only. This Worker intentionally preserves that behavior rather than claiming to generate AI summaries.

## Requirements

- A Cloudflare account with Workers and KV enabled.
- Node.js and npm on your computer.
- A Telegram bot created with [@BotFather](https://t.me/BotFather).
- The bot added as an administrator of your Telegram channel with permission to post.

## 1. Create a KV namespace

From the repository's `cloudflare/` directory:

```bash
npx wrangler login
npx wrangler kv namespace create NEWS_KV
```

Copy the namespace ID returned by Wrangler into `wrangler.toml`, replacing:

```toml
id = "REPLACE_WITH_YOUR_KV_NAMESPACE_ID"
```

Do not commit bot tokens or other secrets to Git.

## 2. Configure secrets

Run these commands from `cloudflare/`:

```bash
npx wrangler secret put TELEGRAM_BOT_TOKEN
npx wrangler secret put TELEGRAM_CHANNEL_ID
```

Paste each value when prompted. The channel ID can be a public channel username such as `@yourchannel`, provided the bot is an administrator there.

## 3. Configure RSS feeds

Edit the `RSS_FEEDS` value in `wrangler.toml`. Use comma-separated feed URLs, for example:

```toml
[vars]
RSS_FEEDS = "https://example.com/feed.xml,https://another.example/rss"
MAX_ARTICLES_PER_RUN = "3"
```

Replace the example URLs with feeds you are permitted to access and republish summaries/links from. Keep the number of feeds reasonable because Worker execution has platform limits.

## 4. Install and deploy

```bash
cd cloudflare
npm install
npx wrangler deploy
```

Wrangler will deploy the Worker and register the hourly Cron Trigger from `wrangler.toml`.

## 5. Verify

Open the Worker URL followed by `/health`. It should return JSON indicating the service is running and configured for an hourly schedule.

In the Cloudflare dashboard, open **Workers & Pages → telegram-news-publisher → Logs** to inspect scheduled runs and errors. You can also run a test deployment with:

```bash
npx wrangler dev --test-scheduled
```

Use the local Wrangler testing flow to invoke the scheduled handler; ensure local KV and secret bindings are configured for the test environment.

## Schedule and limits

- Cron: `0 * * * *` (once per hour, at minute 0 UTC).
- Maximum posts per run: 3 by default; configurable up to 20.
- Duplicate history: Cloudflare KV keys are retained for 365 days.
- KV is eventually consistent. This is suitable for ordinary scheduled publishing, but it is not a transactional, exactly-once queue. Avoid running multiple independent publishers against the same channel and KV namespace.
- Telegram send failures are logged and the article is not marked as posted, so a later run can retry it.
- A network interruption after Telegram accepts a message but before KV records it can cause a duplicate on a later run.

## Existing dashboard

Continue running the existing Python dashboard as before:

```bash
pip install -r requirements.txt
python app.py
```

The original APScheduler publisher remains part of the existing app. **Do not run both the original scheduler and this Cloudflare publisher against the same channel unless you intentionally want two publishing processes.** To use Cloudflare for scheduled publishing, leave the existing dashboard available but do not start its background worker.

## Notes

- This Worker currently sends RSS title, description, and source URL; it does not invoke OpenAI.
- It does not copy full articles or download article images.
- Feed publishers' terms and copyright rules still apply.
- Cron scheduling uses UTC. The hourly schedule is independent of India Standard Time because it runs at the start of every UTC hour.
