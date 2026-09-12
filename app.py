import os, sqlite3, threading, time
from datetime import datetime, timezone
from html import unescape
import feedparser, requests
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from apscheduler.schedulers.background import BackgroundScheduler

try:
    from openai import OpenAI
except Exception:
    OpenAI = None

load_dotenv()

DB = "news.db"
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHANNEL = os.getenv("TELEGRAM_CHANNEL_ID", "")
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
MODEL = os.getenv("OPENAI_MODEL", "gpt-5.6-mini")
FEEDS = [x.strip() for x in os.getenv("RSS_FEEDS", "").split(",") if x.strip()]
INTERVAL = int(os.getenv("POST_INTERVAL_MINUTES", "30"))
MAX_ARTICLES = int(os.getenv("MAX_ARTICLES_PER_RUN", "3"))
PORT = int(os.getenv("PORT", "8000"))

app = FastAPI(title="Telegram Auto News Bot")
scheduler = BackgroundScheduler()
state = {"running": False, "last_run": None, "last_error": None, "posted": 0}
lock = threading.Lock()

def db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS articles(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url TEXT UNIQUE,
        title TEXT,
        source TEXT,
        posted_at TEXT
    )""")
    return con

def clean(text):
    text = unescape(text or "")
    return " ".join(text.replace("<p>", " ").replace("</p>", " ").split())

def get_articles():
    articles=[]
    for feed_url in FEEDS:
        try:
            feed=feedparser.parse(feed_url)
            source=feed.feed.get("title", feed_url)
            for e in feed.entries[:10]:
                url=e.get("link","").strip()
                title=clean(e.get("title",""))
                desc=clean(e.get("summary", e.get("description","")))
                if url and title:
                    articles.append({"url":url,"title":title,"description":desc,"source":source})
        except Exception as exc:
            state["last_error"]=f"Feed error: {exc}"
    return articles

def already_posted(url):
    con=db()
    row=con.execute("SELECT 1 FROM articles WHERE url=?", (url,)).fetchone()
    con.close()
    return row is not None

def save_article(a):
    con=db()
    con.execute("INSERT OR IGNORE INTO articles(url,title,source,posted_at) VALUES(?,?,?,?)",
                (a["url"],a["title"],a["source"],datetime.now(timezone.utc).isoformat()))
    con.commit(); con.close()

def ai_post(a):
    return f"📰 {a['title']}\n\n🔗 {a['url']}"

def telegram_send(text):
    if not TOKEN or not CHANNEL:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID in .env")
    url=f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    r=requests.post(url, json={
        "chat_id": CHANNEL,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": False
    }, timeout=20)
    r.raise_for_status()
    data=r.json()
    if not data.get("ok"):
        raise RuntimeError(data)
    return data

def run_once():
    with lock:
        state["last_run"]=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        state["last_error"]=None
    posted=0
    for a in get_articles():
        if posted >= MAX_ARTICLES: break
        if already_posted(a["url"]): continue
        try:
            telegram_send(ai_post(a))
            save_article(a)
            posted += 1
        except Exception as exc:
            state["last_error"]=str(exc)
            break
    state["posted"] += posted
    return posted

def start_worker():
    if not scheduler.running:
        scheduler.start()
    if not scheduler.get_job("news"):
        scheduler.add_job(run_once, "interval", minutes=INTERVAL, id="news", replace_existing=True)
    state["running"]=True

def stop_worker():
    if scheduler.running and scheduler.get_job("news"):
        scheduler.remove_job("news")
    state["running"]=False

@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse(DASHBOARD)

@app.get("/api/status")
def status():
    return JSONResponse({**state, "feeds":FEEDS, "interval":INTERVAL, "channel":CHANNEL or "(not configured)"})

@app.post("/api/start")
def start():
    start_worker()
    return {"ok":True}

@app.post("/api/stop")
def stop():
    stop_worker()
    return {"ok":True}

@app.post("/api/test")
def test():
    try:
        n=run_once()
        return {"ok":True,"posted":n}
    except Exception as exc:
        return JSONResponse({"ok":False,"error":str(exc)}, status_code=500)

DASHBOARD = r"""<!doctype html>
<html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Telegram News Bot</title>
<style>
body{font-family:Arial,sans-serif;background:#f5f7fb;margin:0;color:#182230}
.wrap{max-width:900px;margin:35px auto;padding:20px}
.card{background:white;border-radius:18px;padding:22px;margin:14px 0;box-shadow:0 5px 22px #0000000d}
h1{margin-bottom:5px}.muted{color:#667085}
button{border:0;border-radius:10px;padding:12px 18px;margin:5px;cursor:pointer;font-weight:600}
.start{background:#16a34a;color:white}.stop{background:#dc2626;color:white}.test{background:#2563eb;color:white}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.stat{background:#f1f5f9;border-radius:12px;padding:15px}.value{font-size:24px;font-weight:700;margin-top:6px}
code{background:#eef2ff;padding:3px 6px;border-radius:6px}
</style></head>
<body><div class="wrap">
<h1>📰 Telegram Auto News Bot</h1><p class="muted">Automatic RSS → AI summary → Telegram channel publisher</p>
<div class="card">
<button class="start" onclick="post('/api/start')">▶ Start</button>
<button class="stop" onclick="post('/api/stop')">■ Stop</button>
<button class="test" onclick="post('/api/test')">⚡ Run Now</button>
</div>
<div class="card"><div class="grid">
<div class="stat">Status<div class="value" id="running">—</div></div>
<div class="stat">Total posted<div class="value" id="posted">—</div></div>
<div class="stat">Last run<div class="value" id="last">—</div></div>
<div class="stat">Interval<div class="value" id="interval">—</div></div>
</div></div>
<div class="card"><h3>Configuration</h3><p>Channel: <code id="channel">—</code></p><p>Feeds:</p><ul id="feeds"></ul><p id="error" style="color:#dc2626"></p></div>
<div class="card"><h3>Setup</h3><ol>
<li>Create a bot with Telegram's <b>@BotFather</b>.</li>
<li>Add the bot as an administrator of your channel with permission to post.</li>
<li>Put the bot token and channel ID in <code>.env</code>.</li>
<li>Restart the app, then click <b>Start</b>.</li>
</ol></div>
</div>
<script>
async function load(){let r=await fetch('/api/status');let s=await r.json();
document.getElementById('running').textContent=s.running?'RUNNING':'STOPPED';
document.getElementById('posted').textContent=s.posted;
document.getElementById('last').textContent=s.last_run||'—';
document.getElementById('interval').textContent=s.interval+' min';
document.getElementById('channel').textContent=s.channel;
document.getElementById('error').textContent=s.last_error?'Error: '+s.last_error:'';
document.getElementById('feeds').innerHTML=s.feeds.map(x=>'<li>'+x+'</li>').join('');
}
async function post(u){let r=await fetch(u,{method:'POST'});let d=await r.json(); if(d.error) alert(d.error); load();}
load();setInterval(load,3000);
</script></body></html>"""

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT)
