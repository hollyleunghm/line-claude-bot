# LINE × Claude bot

喺 LINE 同 Claude 傾偈嘅最簡 bot。FastAPI webhook + 官方 Anthropic SDK，自己驗 LINE 簽名，少依賴。

## 架構

```
LINE 用戶 → LINE 平台 → POST /callback (你部 server) → 驗簽名 → Claude API → reply
```

- `main.py` ── 全部邏輯（webhook、簽名驗證、叫 Claude、回覆）
- 逐用戶對話記憶存喺記憶體（`_history`），**程式重啟即清空**。要持久化改用 Redis/DB。

## 一、開 LINE Messaging API channel

1. 去 <https://developers.line.biz/console/>，用 LINE 帳號登入。
2. 建立一個 **Provider** → 建立一個 **Messaging API channel**。
3. 喺 channel 設定攞兩個值：
   - **Channel secret**（Basic settings 頁）→ `LINE_CHANNEL_SECRET`
   - **Channel access token (long-lived)**（Messaging API 頁，按 Issue）→ `LINE_CHANNEL_ACCESS_TOKEN`
4. Messaging API 頁面：
   - 關閉 **Auto-reply messages / Greeting messages**（唔關會同 bot 撞）。
   - **Webhook** 開啟（Use webhook = ON），Webhook URL 之後填（見第三步）。

## 二、本機測試

```bash
cd line-claude-bot
python -m venv .venv
# Windows PowerShell:  .venv\Scripts\Activate.ps1
# macOS/Linux:         source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # 填入三個 key
uvicorn main:app --reload --port 8000
```

要畀 LINE 打到你部本機，用 ngrok 開隧道：

```bash
ngrok http 8000
```

把 ngrok 畀你嘅 `https://xxxx.ngrok.app/callback` 填入 LINE 的 Webhook URL，撳 **Verify**。

## 三、部署（推薦 Render 免費層，長期免費掛住）

> 你部 Surface 唔適合長開做 server，部署落雲較穩。

1. 將呢個資料夾 push 上 GitHub（**唔好 commit `.env`**，已被 `.gitignore` 擋）。
2. Render → New → **Web Service** → 連你個 repo。
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`（或留空用 `Procfile`）
3. Environment 面板加三個變數：`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`、`ANTHROPIC_API_KEY`。
4. 部署完攞到 `https://你的服務.onrender.com`，把 `https://你的服務.onrender.com/callback` 填返 LINE Webhook URL，Verify。
5. 用手機 LINE 加你個 bot（QR code 喺 Messaging API 頁），傳訊息測試。

## 收費提醒

- Anthropic API **按用量收費**，同 claude.ai 訂閱分開計。預設 model `claude-opus-4-8`（最聰明但較貴）。
- 想慳錢可改環境變數 `CLAUDE_MODEL=claude-haiku-4-5`（最平最快）或 `claude-sonnet-4-6`（中間）。
- LINE Messaging API 有免費訊息額度，個人自用一般夠。

## 已知限制 / 下一步

- 對話記憶喺記憶體，重啟清空 → 要持久化用 Redis。
- 只處理文字訊息（圖片/貼圖會禮貌回一句）。
- 冇速率限制 / 用戶白名單 → 公開個 bot 前最好加。
