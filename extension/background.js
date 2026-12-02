// kagikoe 自動読み上げ：裏側（service worker）。受け口（127.0.0.1）への送信は、ここだけで行う。
// 本文と合言葉は、ログにも保存にも残さない。
"use strict";

const DEFAULTS = { port: 8765, token: "" };

async function loadSettings() {
  const s = await chrome.storage.local.get(DEFAULTS);
  return { port: Number(s.port) || DEFAULTS.port, token: String(s.token || "") };
}

// 受け口へ送る。戻り値は、状態の番号か、届かなかった理由の種類だけ（本文は返さない）
async function send(path, body) {
  const { port, token } = await loadSettings();
  if (!token) return { ok: false, reason: "no-token" };
  try {
    const res = await fetch(`http://127.0.0.1:${port}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Kagikoe-Token": token },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { ok: res.status === 204, status: res.status };
  } catch (e) {
    return { ok: false, reason: "network" };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  // 自分の拡張の中からの頼みだけを受ける
  if (sender.id !== chrome.runtime.id) return false;
  if (msg && msg.type === "speak" && typeof msg.text === "string") {
    if (typeof msg.offset === "number" && typeof msg.replyId === "string") {
      send("/speak", {
        text: msg.text,
        reply_id: msg.replyId,
        offset: msg.offset,
        new_reply: msg.newReply === true,
        reset: msg.reset === true,
      }).then(sendResponse);
    } else {
      send("/speak", { text: msg.text, new_reply: msg.newReply === true }).then(sendResponse);
    }
    return true; // 非同期で応答する
  }
  if (msg && msg.type === "stop") {
    send("/stop").then(sendResponse);
    return true;
  }
  return false;
});
