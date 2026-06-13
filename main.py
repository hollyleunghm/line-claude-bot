"""
最簡 LINE bot ── 用 Anthropic Claude 回覆訊息。

流程:
  LINE 用戶傳訊息 → LINE 平台 POST /callback → 本程式驗簽名 →
  叫 Claude (Anthropic SDK) → 用 reply token 回覆用戶。

需要的環境變數 (見 .env.example):
  LINE_CHANNEL_SECRET        ── LINE Messaging API channel 的 Channel secret
  LINE_CHANNEL_ACCESS_TOKEN  ── 同一 channel 的 long-lived access token
  ANTHROPIC_API_KEY          ── Anthropic API key
  CLAUDE_MODEL  (選填)        ── 預設 claude-opus-4-8
  SYSTEM_PROMPT (選填)        ── 覆寫預設 system prompt
"""

import os
import base64
import hmac
import hashlib
import asyncio
import logging

import httpx
import anthropic
from fastapi import FastAPI, Request, Response, BackgroundTasks

try:  # 本機開發時自動讀 .env; 雲端冇 .env 也唔會報錯
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("line-claude-bot")

# ── 設定 ────────────────────────────────────────────────────────────────
LINE_CHANNEL_SECRET = os.environ["LINE_CHANNEL_SECRET"]
LINE_CHANNEL_ACCESS_TOKEN = os.environ["LINE_CHANNEL_ACCESS_TOKEN"]
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-4-8")
SYSTEM_PROMPT = os.environ.get(
    "SYSTEM_PROMPT",
    "你是一個喺 LINE 上面同人傾偈的助手。回覆用用戶嘅語言（多數係繁體中文），"
    "語氣自然、精簡，適合手機閱讀。除非用戶要求，否則唔好長篇大論。",
)

LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"
LINE_MAX_CHARS = 5000  # LINE 單則文字訊息上限
MAX_HISTORY_TURNS = 12  # 每段對話保留最近 N 對 (user+assistant 為一對)

# 隱私 / 防濫用設定 ──────────────────────────────────────────────────────
# GROUP_ALLOWLIST: 逗號分隔的 groupId 白名單。設咗之後, 只有名單內的 group
# 先會用個 bot; 其他 group 加咗都會被無視 (防止有人偷加、用你 API 額度)。
# 第一次入 group 時, 個 groupId 會 print 喺 log, 抄返落 env 即可。
GROUP_ALLOWLIST = {
    g.strip() for g in os.environ.get("GROUP_ALLOWLIST", "").split(",") if g.strip()
}
# 喺 group 入面, 只有訊息「@提到個 bot」或含以下任何關鍵字先回 (慳錢 + 唔嘈)。
# 一對一私訊則永遠會回。
TRIGGER_WORDS = [
    w.strip().lower()
    for w in os.environ.get("TRIGGER_WORDS", "claude,claud,小助手").split(",")
    if w.strip()
]

client = anthropic.Anthropic()  # 由 ANTHROPIC_API_KEY 環境變數讀 key
app = FastAPI()

# 極簡對話記憶: { conversation_key: [ {role, content}, ... ] }
# conversation_key 喺 group 用 groupId (大家共享同一段對話), 私訊用 userId。
# 注意: 存喺記憶體, 程式重啟即清空。要持久化請改用 DB/Redis。
_history: dict[str, list[dict]] = {}


# ── 簽名驗證 ─────────────────────────────────────────────────────────────
def verify_signature(body: bytes, signature: str | None) -> bool:
    if not signature:
        return False
    mac = hmac.new(LINE_CHANNEL_SECRET.encode("utf-8"), body, hashlib.sha256)
    expected = base64.b64encode(mac.digest()).decode("utf-8")
    return hmac.compare_digest(expected, signature)


# ── 叫 Claude ────────────────────────────────────────────────────────────
def ask_claude(user_id: str, user_text: str) -> str:
    history = _history.setdefault(user_id, [])
    history.append({"role": "user", "content": user_text})

    try:
        resp = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=history,
        )
    except anthropic.APIStatusError as e:
        log.exception("Anthropic API error")
        history.pop()  # 失敗時唔好留低未回覆的 user turn
        return f"抱歉，AI 暫時出錯（{e.status_code}），請再試一次。"
    except Exception:
        log.exception("Unexpected error calling Claude")
        history.pop()
        return "抱歉，AI 暫時無法回應，請稍後再試。"

    reply = "".join(b.text for b in resp.content if b.type == "text").strip()
    history.append({"role": "assistant", "content": reply})

    # 修剪歷史, 防止無限增長
    if len(history) > MAX_HISTORY_TURNS * 2:
        del history[: len(history) - MAX_HISTORY_TURNS * 2]

    return reply or "（無回應）"


# ── 回覆 LINE ────────────────────────────────────────────────────────────
def split_text(text: str, limit: int = LINE_MAX_CHARS) -> list[str]:
    return [text[i : i + limit] for i in range(0, len(text), limit)] or [""]


async def reply_to_line(reply_token: str, text: str) -> None:
    # LINE 一個 reply 最多 5 則訊息
    messages = [{"type": "text", "text": chunk} for chunk in split_text(text)[:5]]
    headers = {
        "Authorization": f"Bearer {LINE_CHANNEL_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {"replyToken": reply_token, "messages": messages}
    async with httpx.AsyncClient(timeout=10) as http:
        r = await http.post(LINE_REPLY_URL, headers=headers, json=payload)
        if r.status_code != 200:
            log.error("LINE reply failed: %s %s", r.status_code, r.text)


def conversation_key(source: dict) -> str | None:
    """決定用邊個 id 做對話 / 記憶的 key。"""
    stype = source.get("type")
    if stype == "group":
        return source.get("groupId")
    if stype == "room":  # 多人聊天室 (非正式 group)
        return source.get("roomId")
    return source.get("userId")  # 一對一私訊


def should_reply_in_group(message: dict) -> bool:
    """group/room 入面: 被 @ 提到本 bot, 或訊息含關鍵字, 先回。"""
    mention = message.get("mention") or {}
    for m in mention.get("mentionees", []):
        if m.get("isSelf"):  # 個 bot 自己被 @
            return True
    text = (message.get("text") or "").lower()
    return any(w in text for w in TRIGGER_WORDS)


async def handle_event(event: dict) -> None:
    source = event.get("source", {})
    stype = source.get("type")
    is_group = stype in ("group", "room")
    reply_token = event.get("replyToken")

    # 被加入新 group 時打個招呼 (順便喺 log 印出 groupId 畀你抄落白名單)
    if event.get("type") == "join":
        log.info("Joined %s: %s", stype, conversation_key(source))
        if reply_token:
            await reply_to_line(
                reply_token,
                "大家好，我係 Claude 助手 👋 喺 group 入面 @我 或講「claude」我就會回覆。",
            )
        return

    if event.get("type") != "message":
        return

    # group 白名單: 設咗就只服務名單內的 group
    if is_group and GROUP_ALLOWLIST:
        key = conversation_key(source)
        if key not in GROUP_ALLOWLIST:
            log.info("Ignoring %s outside allowlist: %s", stype, key)
            return

    message = event.get("message", {})

    # group 入面冇 @ 又冇關鍵字 → 唔出聲 (慳錢、唔嘈、唔會偷睇全部對話送去 AI)
    if is_group and not should_reply_in_group(message):
        return

    if message.get("type") != "text":
        if reply_token:
            await reply_to_line(reply_token, "我而家只可以處理文字訊息 🙏")
        return

    key = conversation_key(source) or "anon"
    user_text = message.get("text", "")

    # Anthropic SDK 係同步的, 放去 thread 避免阻塞 event loop
    reply = await asyncio.to_thread(ask_claude, key, user_text)
    if reply_token:
        await reply_to_line(reply_token, reply)


# ── 路由 ────────────────────────────────────────────────────────────────
@app.get("/")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/callback")
async def callback(request: Request, background: BackgroundTasks) -> Response:
    body = await request.body()
    signature = request.headers.get("x-line-signature")
    if not verify_signature(body, signature):
        return Response(status_code=403, content="bad signature")

    import json

    data = json.loads(body or b"{}")
    for event in data.get("events", []):
        # 即時回 200 畀 LINE, 慢慢喺背景處理
        background.add_task(handle_event, event)

    return Response(status_code=200, content="OK")
