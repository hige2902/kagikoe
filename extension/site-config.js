// サイトごとの設定。ここだけを書き換えれば、別のサイトでも使える（manifest.json の対象のアドレスも、あわせて直す）。
"use strict";

const KAGIKOE_SITE = {
  // 各メッセージの枠と、種類（返答か、自分の発言か）を示す属性
  itemSelector: "[data-message-item]",
  roleAttr: "data-message-role",
  assistantValue: "assistant",
  idAttr: "data-message-id",
  // 返答の本文の場所（この中の文字だけを読む）
  bodySelector: "[data-hatch-assistant-message-body]",
  // 返答が流れて出ている最中の目印（補助。本筋は、文字が増えるのを観察すること）
  streamingSelector: '[data-hatch-markdown-streaming="true"]',
  streamingAttrs: ["data-hatch-markdown-streaming", "aria-busy"],
  debounceMs: 150, // 変化が続くあいだは待って、まとめて調べる
  settleMs: 2500, // 起動と、会話の切り替えのあと、この間に現れた返答は読まない
  deltaMode: true, // true: send reply growth as offset deltas (the receiver splits it)
  deltaHoldback: 64, // delta mode: the last N characters are held back (the page may still rewrite them)
  deltaIdleMs: 800, // delta mode: send the held tail when the text stops growing for this long
  onlyVisibleTab: true, // 見ているタブだけ読む
  debug: true, // 本文は出さず、文節の数と長さだけをコンソールに出す
};
