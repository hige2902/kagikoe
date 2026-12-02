"use strict";
const $ = (id) => document.getElementById(id);
const LQ = String.fromCharCode(0x300c); // 開きかぎ括弧（ソースに直接書かない）
const RQ = String.fromCharCode(0x300d); // 閉じかぎ括弧

function show(text) {
  $("msg").textContent = text;
}

async function init() {
  const s = await chrome.storage.local.get({ port: 8765, token: "" });
  $("port").value = s.port;
  $("token").value = s.token;
}

$("save").addEventListener("click", async () => {
  const port = Number($("port").value);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    show("ポートの値が正しくありません");
    return;
  }
  await chrome.storage.local.set({ port, token: $("token").value.trim() });
  show("保存しました");
});

$("test").addEventListener("click", async () => {
  const text = LQ + "拡張から送った、テストの文です。" + RQ;
  const r = await chrome.runtime.sendMessage({ type: "speak", text, newReply: true });
  if (r && r.ok) show("送信しました（読み上げが始まるはずです）");
  else if (r && r.reason === "no-token") show("合言葉が未設定です（保存してから、試してください）");
  else if (r && r.reason === "network") show("受け口に届きませんでした（kagikoe の自動読み上げがオンか、ポートを確認）");
  else if (r && r.status) show("受け口に断られました（状態 " + r.status + "）");
  else show("応答がありませんでした");
});

init();
