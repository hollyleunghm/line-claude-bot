// LINE x Claude bot ── Val Town 單檔版 (最簡, 免 GitHub / 免 server)
//
// 用法: 將呢個檔案成份貼入 Val Town 一個「HTTP val」, 設好下面 3 個 secret,
//       再把個 val 嘅網址填入 LINE webhook 即可。詳細步驟見 README 的「最簡路線」。
//
// 需要嘅環境變數 (Val Town → Settings → Environment Variables):
//   LINE_CHANNEL_SECRET        LINE channel 的 Channel secret
//   LINE_CHANNEL_ACCESS_TOKEN  LINE channel 的 long-lived access token
//   ANTHROPIC_API_KEY          Anthropic API key
//   CLAUDE_MODEL   (選填)       預設 claude-haiku-4-5 (最平最快); 想最叻改 claude-opus-4-8
//   GROUP_ALLOWLIST(選填)       逗號分隔的 groupId 白名單; 留空 = 任何 group 都用
//   TRIGGER_WORDS  (選填)       group 入面含呢啲關鍵字先回, 預設 "claude,小助手"

const LINE_SECRET = Deno.env.get("LINE_CHANNEL_SECRET")!;
const LINE_TOKEN = Deno.env.get("LINE_CHANNEL_ACCESS_TOKEN")!;
const ANTHROPIC_KEY = Deno.env.get("ANTHROPIC_API_KEY")!;
const MODEL = Deno.env.get("CLAUDE_MODEL") || "claude-haiku-4-5";
const SYSTEM_PROMPT =
  "你是一個喺 LINE 上面同人傾偈的助手。回覆用用戶嘅語言(多數係繁體中文)," +
  "語氣自然、精簡，適合手機閱讀。除非用戶要求，否則唔好長篇大論。";

const ALLOWLIST = new Set(
  (Deno.env.get("GROUP_ALLOWLIST") || "")
    .split(",").map((s) => s.trim()).filter(Boolean),
);
const TRIGGERS = (Deno.env.get("TRIGGER_WORDS") || "claude,小助手")
  .split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);

// 極簡記憶: 每段對話 (group 用 groupId, 私訊用 userId) 保留最近幾輪。
// 注意: 存喺記憶體, val 重新部署或閒置太耐會清空。要永久請改用 Val Town 的 blob/sqlite。
const memory = new Map<string, { role: string; content: string }[]>();
const MAX_TURNS = 12;

async function verifySignature(body: string, signature: string | null): Promise<boolean> {
  if (!signature) return false;
  const key = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(LINE_SECRET),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"],
  );
  const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(body));
  const expected = btoa(String.fromCharCode(...new Uint8Array(mac)));
  return expected === signature;
}

function convKey(source: any): string {
  if (source?.type === "group") return source.groupId;
  if (source?.type === "room") return source.roomId;
  return source?.userId || "anon";
}

function shouldReplyInGroup(message: any): boolean {
  for (const m of message?.mention?.mentionees || []) {
    if (m.isSelf) return true; // 個 bot 被 @
  }
  const text = (message?.text || "").toLowerCase();
  return TRIGGERS.some((w) => text.includes(w));
}

async function askClaude(key: string, userText: string): Promise<string> {
  const history = memory.get(key) || [];
  history.push({ role: "user", content: userText });

  const r = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: {
      "x-api-key": ANTHROPIC_KEY,
      "anthropic-version": "2023-06-01",
      "content-type": "application/json",
    },
    body: JSON.stringify({
      model: MODEL,
      max_tokens: 1200,
      system: SYSTEM_PROMPT,
      messages: history,
    }),
  });

  if (!r.ok) {
    history.pop();
    console.error("Anthropic error", r.status, await r.text());
    return `抱歉，AI 暫時出錯 (${r.status})，請再試一次。`;
  }

  const data = await r.json();
  const reply = (data.content || [])
    .filter((b: any) => b.type === "text").map((b: any) => b.text).join("").trim();

  history.push({ role: "assistant", content: reply });
  if (history.length > MAX_TURNS * 2) history.splice(0, history.length - MAX_TURNS * 2);
  memory.set(key, history);
  return reply || "(無回應)";
}

async function replyToLine(replyToken: string, text: string): Promise<void> {
  // LINE 單則上限 5000 字; 切割成最多 5 則
  const chunks: string[] = [];
  for (let i = 0; i < text.length; i += 5000) chunks.push(text.slice(i, i + 5000));
  const messages = (chunks.length ? chunks : [""]).slice(0, 5)
    .map((t) => ({ type: "text", text: t }));
  const r = await fetch("https://api.line.me/v2/bot/message/reply", {
    method: "POST",
    headers: { "Authorization": `Bearer ${LINE_TOKEN}`, "content-type": "application/json" },
    body: JSON.stringify({ replyToken, messages }),
  });
  if (!r.ok) console.error("LINE reply failed", r.status, await r.text());
}

async function handleEvent(event: any): Promise<void> {
  const source = event.source || {};
  const isGroup = source.type === "group" || source.type === "room";
  const replyToken = event.replyToken;

  if (event.type === "join") {
    console.log("Joined", source.type, convKey(source)); // 抄低呢個 id 落 GROUP_ALLOWLIST
    if (replyToken) {
      await replyToLine(replyToken, "大家好，我係 Claude 助手 👋 喺 group 入面 @我 或講「claude」我就會回覆。");
    }
    return;
  }
  if (event.type !== "message") return;

  if (isGroup && ALLOWLIST.size > 0 && !ALLOWLIST.has(convKey(source))) return;

  const message = event.message || {};
  if (isGroup && !shouldReplyInGroup(message)) return;

  if (message.type !== "text") {
    if (replyToken) await replyToLine(replyToken, "我而家只可以處理文字訊息 🙏");
    return;
  }

  const reply = await askClaude(convKey(source), message.text || "");
  if (replyToken) await replyToLine(replyToken, reply);
}

// Val Town HTTP val 入口
export default async function (req: Request): Promise<Response> {
  if (req.method === "GET") return new Response("ok"); // 健康檢查
  const body = await req.text();
  const signature = req.headers.get("x-line-signature");
  if (!(await verifySignature(body, signature))) {
    return new Response("bad signature", { status: 403 });
  }
  const data = JSON.parse(body || "{}");
  for (const event of data.events || []) {
    await handleEvent(event); // 逐個處理 (低流量足夠)
  }
  return new Response("OK");
}
