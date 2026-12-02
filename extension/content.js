// kagikoe 自動読み上げ：観察役（ページの中で動く）。
// 返答の文字が増えるのを見張り、かぎ括弧が閉じた文節を、裏側（background.js）へ渡す。
// 本文は、保存も、ログ出力もしない（確認用の表示は、文節の数と長さだけ）。
"use strict";

(() => {
  const SITE = KAGIKOE_SITE;
  const LQ = String.fromCharCode(0x300c); // 開きかぎ括弧（ソースに直接書かない）
  const RQ = String.fromCharCode(0x300d); // 閉じかぎ括弧
  const ASSISTANT_ITEM = SITE.itemSelector + "[" + SITE.roleAttr + '="' + SITE.assistantValue + '"]';

  // 返答の目印 -> { read: 読んだ位置, firstLen: 最初に見たときの長さ, live: 流れて出ているのを観察した, dead: 読まない, started: 最初の文節を送った }
  const state = new Map();
  const dirty = new Set(); // 変化のあった、メッセージの枠
  let timer = null;
  let settleUntil = Date.now() + SITE.settleMs;
  let lastHref = location.href;
  let queue = Promise.resolve(); // 送る順序を守る

  function log(...args) {
    if (SITE.debug) console.log("[kagikoe]", ...args);
  }

  function bodyText(item) {
    const body = item.querySelector(SITE.bodySelector);
    return body ? (SITE.deltaMode ? blockText(body) : body.textContent || "") : null;
  }

  function lastAssistantItem() {
    const all = document.querySelectorAll(ASSISTANT_ITEM);
    return all.length ? all[all.length - 1] : null;
  }

  // 読んだ位置から先で、かぎ括弧が閉じた文節を、閉じた順にすべて取り出す（閉じていないものは、待つ）
  function takeClosed(text, st) {
    const out = [];
    if (text.length < st.read) st.read = text.length; // 本文が短くなった（描画のやり直し）。巻き戻して、読み直さない
    for (;;) {
      const a = text.indexOf(LQ, st.read);
      if (a < 0) break;
      const b = text.indexOf(RQ, a + 1);
      if (b < 0) break;
      out.push(text.slice(a, b + 1));
      st.read = b + 1;
    }
    return out;
  }

  const MAX_BATCH = 3500; // receiver text limit is 4000 chars
  const RETRY_MAX = 5;
  const RETRY_WAIT_MS = 500;

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // one POST per batch; on 429 wait and retry inside the queue chain (order is kept)
  async function sendWithRetry(text, newReply, count, extra) {
    const len = text.length;
    for (let attempt = 0; attempt <= RETRY_MAX; attempt++) {
      let r;
      try {
        r = await chrome.runtime.sendMessage(Object.assign({ type: "speak", text, newReply }, extra));
      } catch (e) {
        log("send failed (reload the extension and this page)");
        return;
      }
      if (r && r.status === 429 && attempt < RETRY_MAX) {
        log("429 retry " + (attempt + 1) + "/" + RETRY_MAX + " segs=" + count + " len=" + len);
        await sleep(RETRY_WAIT_MS);
        continue;
      }
      const result = r && r.ok ? "ok" : r ? r.status || r.reason : "no-response";
      log("sent segs=" + count + " len=" + len + " new=" + newReply + " result=" + result + (attempt ? " retries=" + attempt : ""));
      return;
    }
  }

  // segs are all from ONE reply: join them into one POST (split only if too long)
  function enqueueSegs(segs, newReply) {
    const chunks = [];
    let cur = [];
    let curLen = 0;
    for (const s of segs) {
      if (cur.length && curLen + s.length > MAX_BATCH) {
        chunks.push(cur);
        cur = [];
        curLen = 0;
      }
      cur.push(s);
      curLen += s.length;
    }
    if (cur.length) chunks.push(cur);
    chunks.forEach((c, i) => {
      const text = c.join("\n");
      const nr = newReply && i === 0;
      queue = queue.then(() => sendWithRetry(text, nr, c.length));
    });
  }

  const BLOCK_TAGS = new Set(["P", "LI", "UL", "OL", "H1", "H2", "H3", "H4", "H5", "H6", "PRE", "BLOCKQUOTE", "TABLE", "TR", "DIV", "HR"]);
  const SKIP_TAGS = new Set(["SCRIPT", "STYLE"]);

  // reply text with a newline BEFORE each block element (never after it, so a
  // growing reply keeps its earlier text as a prefix)
  function blockText(root) {
    let out = "";
    const walk = (node) => {
      for (let c = node.firstChild; c; c = c.nextSibling) {
        if (c.nodeType === 3) {
          out += c.nodeValue;
        } else if (c.nodeType === 1) {
          const tag = c.tagName;
          if (SKIP_TAGS.has(tag)) continue;
          if (tag === "BR") {
            out += "\n";
            continue;
          }
          if (BLOCK_TAGS.has(tag) && out.length && !out.endsWith("\n")) out += "\n";
          walk(c);
        }
      }
    };
    walk(root);
    return out;
  }

  // length in code points (the receiver counts code points, JS counts UTF-16 units)
  function cpLen(str) {
    let n = 0;
    for (const ch of str) n++;
    return n;
  }

  // BEGIN_RESUME
  const ALNUM = /[\p{L}\p{N}]/u;

  // number of letters and digits in str (spaces, newlines and marks may move
  // when the page re-renders markdown, letters and digits do not)
  function alnumCount(str) {
    let n = 0;
    for (const ch of str) if (ALNUM.test(ch)) n++;
    return n;
  }

  // index in text just after its n-th letter or digit (text.length if fewer)
  function resumeIndex(text, n) {
    if (n <= 0) return 0;
    let seen = 0;
    let i = 0;
    for (const ch of text) {
      i += ch.length;
      if (ALNUM.test(ch)) {
        seen++;
        if (seen === n) return i;
      }
    }
    return text.length;
  }
  // END_RESUME

  // delta mode: one POST per growth; the receiver decides what is a sentence
  function enqueueDelta(id, offset, add, st, reset) {
    const newReply = !st.started;
    st.started = true;
    let pos = offset;
    let rest = add;
    let first = true;
    do {
      let end = Math.min(MAX_BATCH, rest.length);
      if (end < rest.length) {
        const cc = rest.charCodeAt(end - 1);
        if (cc >= 0xd800 && cc <= 0xdbff) end -= 1; // never cut a surrogate pair
      }
      const piece = rest.slice(0, end);
      rest = rest.slice(end);
      const nr = newReply && first;
      const rs = reset && first;
      const at = pos;
      log("delta off=" + at + " len=" + piece.length + " reset=" + rs + " t=" + Math.round(performance.now()));
      queue = queue.then(() => sendWithRetry(piece, nr, 0, { replyId: id, offset: at, reset: rs }));
      pos += cpLen(piece);
      first = false;
    } while (rest.length);
  }

  // delta mode: the page's markdown renderer may still rewrite the last few
  // characters (block boundaries move), so only the text before the last
  // deltaHoldback characters is sent. The held tail is sent when the text
  // stops growing for deltaIdleMs.
  function stableEnd(text, final) {
    if (final) return text.length;
    let cut = Math.max(0, text.length - SITE.deltaHoldback);
    if (cut > 0) {
      const cc = text.charCodeAt(cut);
      if (cc >= 0xdc00 && cc <= 0xdfff) cut -= 1; // never split a surrogate pair
    }
    return cut;
  }

  function idleFlush(id, st) {
    st.idleTimer = null;
    const item = st.item;
    if (!item || !item.isConnected) return;
    const text = bodyText(item);
    if (text !== null) handleDelta(id, text, st, true);
  }

  function handleDelta(id, text, st, final) {
    if (st.idleTimer) {
      if (!final && text.length === st.armedLen) return; // no growth since the timer was armed: keep waiting
      clearTimeout(st.idleTimer);
      st.idleTimer = null;
    }
    if (!st.logged) {
      st.logged = true;
      log("delta mode: id length " + id.length);
    }
    if (st.dbgLen !== text.length) {
      st.dbgLen = text.length;
      log("grow t=" + Math.round(performance.now()) + " len=" + text.length + " sent=" + (st.prev ? st.prev.length : 0));
    }
    const prev = st.prev || "";
    const visible = !SITE.onlyVisibleTab || document.visibilityState === "visible";
    const end = stableEnd(text, final);
    let base = prev;
    if (!text.startsWith(prev)) {
      // rewritten inside the part already sent: do not re-read it; resume after
      // the same number of letters and digits (the idle flush may have sent past the stable end)
      const n = alnumCount(prev);
      const idx = resumeIndex(text, n); // may be past the stable end: the idle flush already sent the tail
      if (SITE.debug) {
        let c = 0;
        const lim = Math.min(prev.length, text.length);
        while (c < lim && prev.charCodeAt(c) === text.charCodeAt(c)) c++;
        const cls = (t, i) => (i >= t.length ? "end" : t[i] === "\n" ? "nl" : /\s/.test(t[i]) ? "ws" : "other");
        log("rewrite prev=" + prev.length + " now=" + text.length + " common=" + c + " old=" + cls(prev, c) + " new=" + cls(text, c) + " resume=" + idx + " short=" + (alnumCount(text) < n));
      }
      base = text.slice(0, idx);
      st.prev = base;
      if (visible) enqueueDelta(id, cpLen(base), "", st, true);
      else log("tab not visible: skipped a rewrite");
    }
    if (end > base.length) {
      const add = text.slice(base.length, end);
      const off = cpLen(base);
      st.prev = text.slice(0, end);
      if (visible) enqueueDelta(id, off, add, st, false);
      else log("tab not visible: skipped " + add.length + " chars");
    }
    if (!final && text.length > (st.prev || "").length) {
      st.armedLen = text.length;
      st.idleTimer = setTimeout(() => idleFlush(id, st), SITE.deltaIdleMs);
    }
  }

  function handleItem(item, forceDead) {
    if (item.getAttribute(SITE.roleAttr) !== SITE.assistantValue) return;
    const id = item.getAttribute(SITE.idAttr);
    const text = bodyText(item);
    if (!id || text === null) return;
    let st = state.get(id);
    if (!st) {
      st = { read: forceDead ? text.length : 0, firstLen: text.length, live: false, dead: forceDead, started: false };
      state.set(id, st);
    }
    if (st.dead) return;
    if (!st.live) {
      // 一番新しい返答が、流れて出ているのを観察したときだけ、読む（スクロールで後から描画された古い返答は読まない）
      const streaming = !!item.querySelector(SITE.streamingSelector);
      const isLast = item === lastAssistantItem();
      const grew = text.length > st.firstLen;
      if (isLast && (streaming || grew)) {
        st.live = true;
        const all = document.querySelectorAll(ASSISTANT_ITEM);
        log("live streaming=" + streaming + " grew=" + grew + " first=" + st.firstLen + " now=" + text.length + " idx=" + Array.prototype.indexOf.call(all, item) + " of=" + all.length + " t=" + Math.round(performance.now()));
      } else return;
    }
    if (SITE.deltaMode) {
      st.item = item;
      handleDelta(id, text, st, false);
      return;
    }
    const segs = takeClosed(text, st);
    if (!segs.length) return;
    if (SITE.onlyVisibleTab && document.visibilityState !== "visible") {
      log("見ていないタブなので、送りません（文節 " + segs.length + " 件）");
      return;
    }
    enqueueSegs(segs, !st.started);
    st.started = true;
  }

  function flush() {
    timer = null;
    try {
      const now = Date.now();
      if (location.href !== lastHref) {
        lastHref = location.href;
        settleUntil = now + SITE.settleMs; // 会話の切り替え
      }
      const items = Array.from(dirty);
      dirty.clear();
      const unseen = items.filter((it) => {
        const id = it.getAttribute(SITE.idAttr);
        return id && !state.has(id) && it.getAttribute(SITE.roleAttr) === SITE.assistantValue && bodyText(it) !== null;
      });
      const forceDead = now < settleUntil || unseen.length >= 3; // 切り替え直後、または、一度にまとめて現れた
      for (const item of items) handleItem(item, forceDead);
    } catch (e) {
      log("想定外のエラー（" + (e && e.name) + "）");
    }
  }

  function mark(node) {
    const el = node && node.nodeType === 1 ? node : node && node.parentElement;
    const item = el && el.closest ? el.closest(SITE.itemSelector) : null;
    if (item) dirty.add(item);
  }

  const observer = new MutationObserver((records) => {
    for (const r of records) {
      mark(r.target);
      r.addedNodes.forEach((n) => {
        if (n.nodeType !== 1) return;
        if (n.matches(SITE.itemSelector)) dirty.add(n);
        n.querySelectorAll(SITE.itemSelector).forEach((x) => dirty.add(x));
      });
    }
    if (dirty.size && !timer) timer = setTimeout(flush, SITE.debounceMs);
  });

  // 起動時にすでにある返答は、読まない
  document.querySelectorAll(ASSISTANT_ITEM).forEach((it) => handleItem(it, true));
  observer.observe(document.body, {
    childList: true,
    subtree: true,
    characterData: true,
    attributes: true,
    attributeFilter: SITE.streamingAttrs,
  });
  log("観察を始めました（すでにある返答 " + state.size + " 件は、読みません）");
})();
