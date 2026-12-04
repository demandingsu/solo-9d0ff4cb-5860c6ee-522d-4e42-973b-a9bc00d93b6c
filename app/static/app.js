// 单页试排前端：无外部依赖，所有状态从 /api/state 拉取后整体重渲染。
const $ = (sel) => document.querySelector(sel);
let state = null;

function showBanner(kind, message) {
  const el = $("#banner");
  el.className = `banner ${kind}`;
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(showBanner._t);
  showBanner._t = setTimeout(() => el.classList.add("hidden"), 8000);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json();
  if (!body.ok) {
    let msg = body.error || "请求失败";
    if (body.diagnosis) {
      const d = body.diagnosis;
      msg += `\n原因：${d.reason}`;
      if (d.phrase) {
        msg += `\n放不下的词组：第 ${d.phrase.seq} 组「${d.phrase.text}」`
             + `（说话人 ${d.phrase.speaker}，${[...d.phrase.text].length} 字）`;
      }
      msg += "\n原尺寸、排法和锁定均已保留。";
    }
    showBanner("error", msg);
    return null;
  }
  if (body.error === undefined && body.changed_count !== undefined
      && body.changed_ids) {
    const ids = body.changed_ids.length
      ? body.changed_ids.map((i) => `#${i}`).join("、") : "无";
    showBanner("ok", `重排完成，需重贴的气泡：${ids}（共 ${body.changed_count} 个）`
      + (body.locked_kept ? "\n该气泡已锁定，仅改尺寸，词组与断行保持冻结。" : ""));
  }
  if (body.state) state = body.state;
  return body;
}

function renderPhrases() {
  const tbody = $("#phrase-table tbody");
  tbody.innerHTML = "";
  for (const p of state.phrases) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${p.seq}</td><td>${escapeHtml(p.speaker)}</td>`
      + `<td>${escapeHtml(p.text)}（${[...p.text].length} 字）</td><td></td>`;
    const btn = document.createElement("button");
    btn.textContent = "删除";
    btn.onclick = async () => {
      const r = await api(`/api/phrases/${p.id}`, { method: "DELETE" });
      if (r) render();
    };
    tr.lastElementChild.appendChild(btn);
    tbody.appendChild(tr);
  }
}

function renderBubbles() {
  const board = $("#bubble-board");
  board.innerHTML = "";
  for (const b of state.bubbles) {
    const card = document.createElement("div");
    card.className = "bubble" + (b.changed ? " changed" : "")
      + (b.locked ? " locked" : "");
    const tags = [];
    if (b.locked) tags.push('<span class="tag lock-tag">已锁定</span>');
    if (b.changed) tags.push('<span class="tag change-tag">需重贴</span>');

    const lines = state.assignments[b.id] || [];
    const linesHtml = lines.length
      ? lines.map((l) => `<span class="line">${escapeHtml(l.text)}</span>`).join("")
      : '<span class="empty">（尚未排入台词）</span>';

    card.innerHTML = `
      <div class="bubble-head">
        <span class="speaker">气泡 #${b.id} · ${escapeHtml(b.speaker)}</span>
        <span>${tags.join(" ")}</span>
      </div>
      <div class="bubble-lines">${linesHtml}</div>
      <div class="bubble-meta">每行 ${b.width} 字 · 行数上限 ${b.max_lines}
        · 现排 ${lines.length} 行</div>
      <div class="bubble-actions">
        <input type="number" min="1" value="${b.width}" class="in-width" title="每行字数">
        <input type="number" min="1" value="${b.max_lines}" class="in-lines" title="行数上限">
        <button class="btn-resize">改尺寸并重排</button>
        ${b.locked
          ? '<button class="btn-unlock">解锁</button>'
          : '<button class="btn-lock">锁定</button>'}
      </div>`;

    card.querySelector(".btn-resize").onclick = async () => {
      const width = parseInt(card.querySelector(".in-width").value, 10);
      const maxLines = parseInt(card.querySelector(".in-lines").value, 10);
      if (!width || !maxLines || width <= 0 || maxLines <= 0) {
        showBanner("error", "每行字数和行数上限必须是正整数");
        return;
      }
      const r = await api(`/api/bubbles/${b.id}/resize`, {
        method: "POST",
        body: JSON.stringify({ width, max_lines: maxLines }),
      });
      if (r) render();
    };
    const lockBtn = card.querySelector(".btn-lock, .btn-unlock");
    if (lockBtn) {
      lockBtn.onclick = async () => {
        const action = b.locked ? "unlock" : "lock";
        const r = await api(`/api/bubbles/${b.id}/${action}`,
                            { method: "POST" });
        if (r) render();
      };
    }
    board.appendChild(card);
  }
}

function renderEvents() {
  const ul = $("#event-log");
  ul.innerHTML = "";
  for (const e of state.events) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="time">${e.created_at.replace("T", " ")
      .replace("+00:00", " UTC")}</span>${escapeHtml(e.detail)}`;
    ul.appendChild(li);
  }
}

function renderSummary() {
  const bubbles = state.bubbles;
  const assigned = bubbles.filter((b) =>
    (state.assignments[b.id] || []).length > 0).length;
  const locked = bubbles.filter((b) => b.locked).length;
  const changed = bubbles.filter((b) => b.changed).length;
  $("#layout-summary").textContent =
    `气泡 ${bubbles.length} 个，已嵌 ${assigned} 个，锁定 ${locked} 个，`
    + `需重贴 ${changed} 个`;
}

function render() {
  renderPhrases();
  renderBubbles();
  renderEvents();
  renderSummary();
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

async function init() {
  const res = await fetch("/api/state");
  state = await res.json();
  render();

  $("#btn-add-phrase").onclick = async () => {
    const speaker = $("#phrase-speaker").value.trim();
    const text = $("#phrase-text").value.trim();
    if (!speaker || !text) return showBanner("error", "说话人和台词不能为空");
    const r = await api("/api/phrases", {
      method: "POST",
      body: JSON.stringify({ speaker, text }),
    });
    if (r) {
      $("#phrase-text").value = "";
      render();
    }
  };
  $("#btn-add-bubble").onclick = async () => {
    const speaker = $("#bubble-speaker").value.trim();
    const width = parseInt($("#bubble-width").value, 10);
    const maxLines = parseInt($("#bubble-lines").value, 10);
    if (!speaker) return showBanner("error", "说话人不能为空");
    if (!width || !maxLines || width <= 0 || maxLines <= 0) {
      return showBanner("error", "每行字数和行数上限必须是正整数");
    }
    const r = await api("/api/bubbles", {
      method: "POST",
      body: JSON.stringify({ speaker, width, max_lines: maxLines }),
    });
    if (r) {
      $("#bubble-width").value = "";
      $("#bubble-lines").value = "";
      render();
    }
  };
  $("#btn-auto").onclick = async () => {
    const r = await api("/api/layout/auto", { method: "POST" });
    if (r) {
      showBanner("ok", `试排完成，共 ${r.changed_count} 个气泡有变化。`);
      render();
    }
  };
  $("#btn-reset").onclick = async () => {
    const r = await api("/api/layout/reset", { method: "POST" });
    if (r) {
      showBanner("ok", "已重置排法并解除全部锁定。");
      render();
    }
  };
}

init();
