# LINE × Claude bot

喺 LINE 同 Claude 傾偈嘅 bot。有兩條路線：

- **最簡路線（推薦）** = `valtown_bot.ts`：免 GitHub、免 server、免裝 Python，貼一個檔案上網就掂。
- 進階路線 = `main.py`：自己部署 Python（Render 等），可駁資料庫做永久記憶。

---

## ⭐ 最簡路線：Val Town（約 10 分鐘，全程喺瀏覽器）

**你只需要：一部有 LINE app 的手機、一個 email。唔使裝任何嘢。**

### 步驟 1 — 攞 LINE 兩個 key
1. 電腦開 <https://developers.line.biz/console/>，用 LINE 帳號登入。
2. **Create a new provider**（名隨便）→ **Create a Messaging API channel**（填名、類別、同意條款）。
3. 入個 channel 抄兩個值：
   - **Basic settings** 分頁 → **Channel secret**
   - **Messaging API** 分頁 → **Channel access token (long-lived)** → 撳 Issue → 抄低
4. **Messaging API** 分頁：開 **Allow bot to join group chats**；再去佢指的 LINE Official Account Manager 把 **Auto-reply** 關 OFF。

### 步驟 2 — 攞 Anthropic API key
1. 開 <https://console.anthropic.com> 註冊／登入。
2. **Billing** 加少少 credit（US$5 已用好耐）。
3. **API Keys** → Create Key → 抄低。

### 步驟 3 — 貼上 Val Town
1. 開 <https://www.val.town> 註冊（可用 Google/GitHub 登入）。
2. 撳 **New** → 揀 **HTTP**（HTTP val）。
3. 把 `valtown_bot.ts` 成份 copy 入去，覆蓋原本嗰幾行。
4. 左下 / 設定處撳 **Save**（會自動部署，畀你一條公開網址，似 `https://你帳號-你val名.web.val.run`）→ 抄低條網址。

### 步驟 4 — 設定 3 個 secret
去 <https://www.val.town/settings/environment-variables>，加：
- `LINE_CHANNEL_SECRET`
- `LINE_CHANNEL_ACCESS_TOKEN`
- `ANTHROPIC_API_KEY`

（選填：`CLAUDE_MODEL` 預設 `claude-haiku-4-5` 最平；想最叻改 `claude-opus-4-8`。）

### 步驟 5 — 接駁 LINE webhook
1. 返 LINE console → **Messaging API** 分頁 → **Webhook URL** 填：你嘅 Val 網址（直接貼，唔使加 `/callback`）。
2. 撳 **Verify** → Success → 把 **Use webhook** 撳 ON。

### 步驟 6 — 測試
- **私訊**：用手機 LINE 掃 Messaging API 分頁嗰個 QR code 加個 bot → 傳「你好」→ 幾秒內有回覆。
- **Group**：建 group → 邀請個 bot → 打「claude 你好」或 @個 bot 先會回。
- 鎖死只你個 group 用：入 group 後睇 Val Town 的 **Logs** 抄低 `Joined group Cxxxx` 個 id → 加 secret `GROUP_ALLOWLIST=Cxxxx`。

> Val Town 免費額度對個人自用足夠，唔休眠。要永久記憶（重新部署都記得）之後可改用佢內建 sqlite。

---

## 架構（進階 Python 路線）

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

## 喺 group 同你同朋友一齊傾

1. LINE 後台 Messaging API 設定開 **「Allow bot to join group chats」**。
2. 喺 LINE group 邀請個 bot 入嚟。
3. 喺 group 入面 **@個 bot** 或者句子含關鍵字（預設 `claude` / `小助手`）佢先會回 —— 唔會偷睇晒全部對話送去 AI，慳錢又少嘈。
4. 同一個 group 共享一段記憶（用 `groupId` 做 key），即 Claude 會跟住你同朋友嘅上文下理一齊傾。

### 隱私 / 防濫用

- **只准你個 group 用**：第一次入 group 後睇 server log 抄低個 `groupId`，填入環境變數 `GROUP_ALLOWLIST`，之後其他 group 加咗都會被無視。
- 你自己 host、key 自己揸，訊息**唔經任何第三方 bot 平台**；唯一外送對象係 Anthropic（生成回覆用，API 預設唔攞嚟訓練）。
- LINE 只畀匿名 `userId`，**唔會洩漏電話/真名**。
- 禮貌上同朋友講聲：呢個 group 的訊息會經 AI 處理。

## 已知限制 / 下一步

- 對話記憶喺記憶體，重啟清空 → 要持久化用 Redis。
- 只處理文字訊息（圖片/貼圖會禮貌回一句）。
- group 入面暫時冇分辨邊個朋友講（Claude 當成一段共同對話）；要分人可再加 LINE profile 查詢。
