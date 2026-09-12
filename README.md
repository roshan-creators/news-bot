# Telegram Auto News Bot

A simple starter bot that:
- Reads news from RSS feeds
- Removes duplicates
- Uses OpenAI to create a concise Telegram post (optional)
- Publishes automatically to a Telegram channel
- Provides a small web dashboard for status/configuration

## 1. Install

```bash
pip install -r requirements.txt
```

## 2. Configure

Copy `.env.example` to `.env` and add:

- `TELEGRAM_BOT_TOKEN` — token from @BotFather
- `TELEGRAM_CHANNEL_ID` — your channel username such as `@mychannel`, or numeric chat ID
- `OPENAI_API_KEY` — optional; without it the bot posts the RSS title/description
- `OPENAI_MODEL` — defaults to `gpt-5.6-mini`
- `RSS_FEEDS` — comma-separated RSS feed URLs
- `POST_INTERVAL_MINUTES` — default 30

Add the bot as an administrator of the Telegram channel with permission to post messages.

## 3. Run

```bash
python app.py
```

Open the dashboard at `http://localhost:8000`.

The scheduler starts automatically. Use the dashboard to start/stop the worker and test a post.

## Important

Respect each publisher's RSS/API terms and copyright rules. The bot is designed to summarize and link to the original article rather than republish the full article.
