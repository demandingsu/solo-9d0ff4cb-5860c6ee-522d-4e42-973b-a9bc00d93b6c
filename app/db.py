"""SQLite 持久层：页面、词组、气泡、当前排法、锁定与操作日志。"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from . import layout
from .sample_data import SAMPLE_PAGE, SAMPLE_PHRASES, SAMPLE_BUBBLES

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS phrases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id),
    seq INTEGER NOT NULL,
    speaker TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bubbles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id),
    seq INTEGER NOT NULL,
    speaker TEXT NOT NULL,
    width INTEGER NOT NULL CHECK (width > 0),
    max_lines INTEGER NOT NULL CHECK (max_lines > 0),
    locked INTEGER NOT NULL DEFAULT 0,
    changed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bubble_id INTEGER NOT NULL REFERENCES bubbles(id),
    phrase_id INTEGER NOT NULL REFERENCES phrases(id),
    ord INTEGER NOT NULL,
    line_no INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS layout_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id),
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id),
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_conn(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str) -> None:
    conn = get_conn(db_path)
    try:
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 0:
            _seed(conn)
        conn.commit()
    finally:
        conn.close()


def _seed(conn: sqlite3.Connection) -> None:
    cur = conn.execute(
        "INSERT INTO pages(title, created_at) VALUES (?, ?)",
        (SAMPLE_PAGE["title"], now_iso()))
    page_id = cur.lastrowid
    for p in SAMPLE_PHRASES:
        conn.execute(
            "INSERT INTO phrases(page_id, seq, speaker, text) VALUES (?,?,?,?)",
            (page_id, p["seq"], p["speaker"], p["text"]))
    for b in SAMPLE_BUBBLES:
        conn.execute(
            "INSERT INTO bubbles(page_id, seq, speaker, width, max_lines, "
            "locked, changed) VALUES (?,?,?,?,?,0,0)",
            (page_id, b["seq"], b["speaker"], b["width"], b["max_lines"]))
    conn.execute(
        "INSERT INTO events(page_id, kind, detail, created_at) "
        "VALUES (?,?,?,?)",
        (page_id, "seed", "载入样页数据", now_iso()))


# ---------- 读取 ----------

def _fetch_page_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM pages ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise LookupError("页面不存在")
    return row[0]


def fetch_state(conn: sqlite3.Connection) -> dict:
    page_id = _fetch_page_id(conn)
    page = conn.execute("SELECT * FROM pages WHERE id=?", (page_id,)).fetchone()
    phrases = [dict(r) for r in conn.execute(
        "SELECT * FROM phrases WHERE page_id=? ORDER BY seq, id",
        (page_id,))]
    bubbles = [dict(r) for r in conn.execute(
        "SELECT * FROM bubbles WHERE page_id=? ORDER BY seq, id",
        (page_id,))]
    assignments = {}
    for b in bubbles:
        rows = conn.execute(
            "SELECT phrase_id, line_no, text FROM assignments "
            "WHERE bubble_id=? ORDER BY ord, id", (b["id"],)).fetchall()
        assignments[b["id"]] = [dict(r) for r in rows]
    events = [dict(r) for r in conn.execute(
        "SELECT * FROM events WHERE page_id=? ORDER BY id DESC LIMIT 30",
        (page_id,))]
    snapshots = [dict(r) for r in conn.execute(
        "SELECT id, kind, note, created_at FROM layout_snapshots "
        "WHERE page_id=? ORDER BY id DESC LIMIT 10", (page_id,))]
    return {"page": dict(page), "phrases": phrases, "bubbles": bubbles,
            "assignments": assignments, "events": events,
            "snapshots": snapshots}


def _old_layout(conn: sqlite3.Connection, bubble_ids: list[int]) -> dict:
    """整理引擎需要的旧排法视图（仅给定气泡）。"""
    old: dict[int, dict] = {}
    for bid in bubble_ids:
        rows = conn.execute(
            "SELECT phrase_id, line_no, text FROM assignments "
            "WHERE bubble_id=? ORDER BY ord, id", (bid,)).fetchall()
        if not rows:
            continue
        phrase_ids, ordered = [], []
        seen = set()
        lines = []
        for r in rows:
            if r["phrase_id"] not in seen:
                seen.add(r["phrase_id"])
                phrase_ids.append(r["phrase_id"])
                ordered.append(r["phrase_id"])
            lines.append({"phrase_id": r["phrase_id"], "text": r["text"]})
        old[bid] = {"phrase_ids": phrase_ids, "lines": lines}
    return old


# ---------- 写操作 ----------

def add_phrase(conn: sqlite3.Connection, speaker: str, text: str) -> None:
    page_id = _fetch_page_id(conn)
    max_seq = conn.execute(
        "SELECT COALESCE(MAX(seq),0) FROM phrases WHERE page_id=?",
        (page_id,)).fetchone()[0]
    conn.execute(
        "INSERT INTO phrases(page_id, seq, speaker, text) VALUES (?,?,?,?)",
        (page_id, max_seq + 1, speaker, text))
    conn.execute(
        "INSERT INTO events(page_id, kind, detail, created_at) "
        "VALUES (?,?,?,?)",
        (page_id, "add_phrase",
         f"新增词组「{text}」（说话人 {speaker}）", now_iso()))
    conn.commit()


def add_bubble(conn: sqlite3.Connection, speaker: str, width: int,
               max_lines: int) -> None:
    page_id = _fetch_page_id(conn)
    max_seq = conn.execute(
        "SELECT COALESCE(MAX(seq),0) FROM bubbles WHERE page_id=?",
        (page_id,)).fetchone()[0]
    conn.execute(
        "INSERT INTO bubbles(page_id, seq, speaker, width, max_lines) "
        "VALUES (?,?,?,?,?)",
        (page_id, max_seq + 1, speaker, width, max_lines))
    conn.execute(
        "INSERT INTO events(page_id, kind, detail, created_at) "
        "VALUES (?,?,?,?)",
        (page_id, "add_bubble",
         f"新增气泡（说话人 {speaker}，每行 {width} 字，上限 {max_lines} 行）",
         now_iso()))
    conn.commit()


def delete_phrase(conn: sqlite3.Connection, phrase_id: int) -> str | None:
    row = conn.execute("SELECT * FROM phrases WHERE id=?",
                       (phrase_id,)).fetchone()
    if row is None:
        return "词组不存在"
    used = conn.execute(
        "SELECT 1 FROM assignments WHERE phrase_id=? LIMIT 1",
        (phrase_id,)).fetchone()
    if used:
        return "该词组已在当前排法中，请先重置排法再删除"
    conn.execute("DELETE FROM phrases WHERE id=?", (phrase_id,))
    page_id = row["page_id"]
    conn.execute(
        "INSERT INTO events(page_id, kind, detail, created_at) "
        "VALUES (?,?,?,?)",
        (page_id, "delete_phrase",
         f"删除词组「{row['text']}」", now_iso()))
    conn.commit()
    return None


def delete_bubble(conn: sqlite3.Connection, bubble_id: int) -> str | None:
    row = conn.execute("SELECT * FROM bubbles WHERE id=?",
                       (bubble_id,)).fetchone()
    if row is None:
        return "气泡不存在"
    if row["locked"]:
        return "气泡已锁定，请先解锁再删除"
    conn.execute("DELETE FROM assignments WHERE bubble_id=?", (bubble_id,))
    conn.execute("DELETE FROM bubbles WHERE id=?", (bubble_id,))
    conn.execute(
        "INSERT INTO events(page_id, kind, detail, created_at) "
        "VALUES (?,?,?,?)",
        (row["page_id"], "delete_bubble",
         f"删除气泡 #{bubble_id}（说话人 {row['speaker']}）", now_iso()))
    conn.commit()
    return None


def set_lock(conn: sqlite3.Connection, bubble_id: int,
             locked: bool) -> str | None:
    row = conn.execute("SELECT * FROM bubbles WHERE id=?",
                       (bubble_id,)).fetchone()
    if row is None:
        return "气泡不存在"
    if locked:
        used = conn.execute(
            "SELECT 1 FROM assignments WHERE bubble_id=? LIMIT 1",
            (bubble_id,)).fetchone()
        if not used:
            return "空气泡无法锁定，请先试排"
        if row["locked"]:
            return None
        conn.execute("UPDATE bubbles SET locked=1, changed=0 WHERE id=?",
                     (bubble_id,))
        conn.execute(
            "INSERT INTO events(page_id, kind, detail, created_at) "
            "VALUES (?,?,?,?)",
            (row["page_id"], "lock",
             f"锁定气泡 #{bubble_id}（说话人 {row['speaker']}），"
             f"词组与断行已冻结", now_iso()))
    else:
        if not row["locked"]:
            return None
        conn.execute("UPDATE bubbles SET locked=0, changed=0 WHERE id=?",
                     (bubble_id,))
        conn.execute(
            "INSERT INTO events(page_id, kind, detail, created_at) "
            "VALUES (?,?,?,?)",
            (row["page_id"], "unlock", f"解锁气泡 #{bubble_id}", now_iso()))
    conn.commit()
    return None


def _persist_plan(conn: sqlite3.Connection, page_id: int,
                  bubbles: list[dict], result: dict,
                  first_layout: bool) -> None:
    """把引擎结果写回 assignments 与 changed 标记。

    锁定气泡不参与重排：保留原断行、changed 清零；未锁定气泡按 result 覆盖。
    """
    locked_ids = {b["id"] for b in bubbles if b["locked"]}
    # 先缓存锁定气泡的旧行，随后清空表再原样写回
    locked_rows: dict[int, list[sqlite3.Row]] = {}
    for bid in locked_ids:
        locked_rows[bid] = conn.execute(
            "SELECT phrase_id, line_no, text FROM assignments "
            "WHERE bubble_id=? ORDER BY ord, id", (bid,)).fetchall()

    conn.execute("DELETE FROM assignments")
    for b in bubbles:
        bid = b["id"]
        if bid in locked_ids:
            conn.execute("UPDATE bubbles SET changed=0 WHERE id=?", (bid,))
            for ord_idx, row in enumerate(locked_rows[bid], start=1):
                conn.execute(
                    "INSERT INTO assignments(bubble_id, phrase_id, ord, "
                    "line_no, text) VALUES (?,?,?,?,?)",
                    (bid, row["phrase_id"], ord_idx,
                     row["line_no"], row["text"]))
            continue
        changed = False if first_layout else result["changed"].get(bid, True)
        conn.execute("UPDATE bubbles SET changed=? WHERE id=?",
                     (1 if changed else 0, bid))
        for line_no, entry in enumerate(result["lines"][bid], start=1):
            conn.execute(
                "INSERT INTO assignments(bubble_id, phrase_id, ord, "
                "line_no, text) VALUES (?,?,?,?,?)",
                (bid, entry["phrase_id"], line_no, line_no,
                 entry["text"]))


def auto_layout(conn: sqlite3.Connection) -> dict:
    """整体试排：锁定气泡保持冻结，其余气泡重新分配剩余词组。"""
    state = fetch_state(conn)
    page_id = state["page"]["id"]
    bubbles = state["bubbles"]
    phrases = state["phrases"]

    locked = [b for b in bubbles if b["locked"]]
    free = [b for b in bubbles if not b["locked"]]

    locked_ids = {b["id"] for b in locked}
    locked_phrase_ids: set[int] = set()
    for b in locked:
        for a in state["assignments"][b["id"]]:
            locked_phrase_ids.add(a["phrase_id"])

    free_phrases = [p for p in phrases if p["id"] not in locked_phrase_ids]
    old = _old_layout(conn, [b["id"] for b in free])
    # 只有「任何气泡都还没有排法」时才算首次排版；
    # 锁定气泡已占住部分词组的场景属于重排，未锁定气泡要照常比较变化。
    first_layout = not conn.execute(
        "SELECT 1 FROM assignments LIMIT 1").fetchone()

    result = layout.plan(free_phrases, free, old)
    if result is None:
        diag = layout.diagnose(free_phrases, free)
        return {"ok": False, "error": "排不下", "diagnosis": diag,
                "kept": True}

    with conn:  # 事务：失败则整体回滚，原尺寸、排法、锁定都保留
        _persist_plan(conn, page_id, bubbles, result, first_layout)
        conn.execute(
            "INSERT INTO layout_snapshots(page_id, kind, payload, note, "
            "created_at) VALUES (?,?,?,?,?)",
            (page_id, "auto", json.dumps(_snapshot_payload(conn),
                                         ensure_ascii=False),
             f"整体试排，变化气泡 {result['cost']} 个", now_iso()))
        conn.execute(
            "INSERT INTO events(page_id, kind, detail, created_at) "
            "VALUES (?,?,?,?)",
            (page_id, "auto_layout",
             f"试排完成：{result['cost']} 个未锁定气泡的归属或断行发生变化",
             now_iso()))
    return {"ok": True, "changed_count": result["cost"]}


def _snapshot_payload(conn: sqlite3.Connection) -> dict:
    state = fetch_state(conn)
    return {
        "bubbles": [
            {"id": b["id"], "speaker": b["speaker"], "width": b["width"],
             "max_lines": b["max_lines"], "locked": bool(b["locked"]),
             "lines": state["assignments"][b["id"]]}
            for b in state["bubbles"]],
    }


def resize_bubble(conn: sqlite3.Connection, bubble_id: int,
                  width: int, max_lines: int) -> dict:
    """改单个气泡尺寸并重排：锁定气泡冻结，最小化变化气泡数。

    排不下时不提交任何改动（尺寸、排法、锁定全部保留）。
    """
    row = conn.execute("SELECT * FROM bubbles WHERE id=?",
                       (bubble_id,)).fetchone()
    if row is None:
        return {"ok": False, "error": "气泡不存在", "kept": False}
    if width <= 0 or max_lines <= 0:
        return {"ok": False, "error": "每行字数和行数上限必须是正整数",
                "kept": True}

    state = fetch_state(conn)
    page_id = state["page"]["id"]
    bubbles = state["bubbles"]
    phrases = state["phrases"]

    locked = [b for b in bubbles if b["locked"]]
    free = [b for b in bubbles if not b["locked"]]
    if row["locked"]:
        # 锁定气泡改尺寸：排法与断行冻结，仅更新尺寸字段
        with conn:
            conn.execute(
                "UPDATE bubbles SET width=?, max_lines=? WHERE id=?",
                (width, max_lines, bubble_id))
            conn.execute(
                "INSERT INTO events(page_id, kind, detail, created_at) "
                "VALUES (?,?,?,?)",
                (page_id, "resize_locked",
                 f"锁定气泡 #{bubble_id} 改尺寸为每行 {width} 字、"
                 f"上限 {max_lines} 行；词组与断行保持冻结", now_iso()))
        return {"ok": True, "changed_count": 0, "locked_kept": True}

    # 未锁定：先在内存里改尺寸再重排，成功才落库
    for b in free:
        if b["id"] == bubble_id:
            b["width"], b["max_lines"] = width, max_lines

    locked_phrase_ids: set[int] = set()
    for b in locked:
        for a in state["assignments"][b["id"]]:
            locked_phrase_ids.add(a["phrase_id"])
    free_phrases = [p for p in phrases if p["id"] not in locked_phrase_ids]
    old = _old_layout(conn, [b["id"] for b in free])

    result = layout.plan(free_phrases, free, old)
    if result is None:
        diag = layout.diagnose(free_phrases, free)
        return {"ok": False, "error": "排不下，已保留原尺寸、排法和锁定",
                "diagnosis": diag, "kept": True}

    with conn:
        conn.execute(
            "UPDATE bubbles SET width=?, max_lines=? WHERE id=?",
            (width, max_lines, bubble_id))
        _persist_plan(conn, page_id, bubbles, result, first_layout=False)
        changed_ids = [bid for bid, ch in result["changed"].items() if ch]
        conn.execute(
            "INSERT INTO layout_snapshots(page_id, kind, payload, note, "
            "created_at) VALUES (?,?,?,?,?)",
            (page_id, "resize", json.dumps(_snapshot_payload(conn),
                                           ensure_ascii=False),
             f"气泡 #{bubble_id} 改尺寸，变化气泡 {result['cost']} 个",
             now_iso()))
        conn.execute(
            "INSERT INTO events(page_id, kind, detail, created_at) "
            "VALUES (?,?,?,?)",
            (page_id, "resize",
             f"气泡 #{bubble_id} 改为每行 {width} 字、上限 {max_lines} 行；"
             f"重排后 {result['cost']} 个气泡有变化："
             f"#{', #'.join(map(str, changed_ids)) if changed_ids else '无'}",
             now_iso()))
    return {"ok": True, "changed_count": result["cost"],
            "changed_ids": [bid for bid, ch in result["changed"].items()
                            if ch]}


def reset_layout(conn: sqlite3.Connection) -> dict:
    """清空排法（锁定记录也一并解除，便于重新录入后重排）。"""
    state = fetch_state(conn)
    page_id = state["page"]["id"]
    with conn:
        conn.execute("DELETE FROM assignments")
        conn.execute("UPDATE bubbles SET locked=0, changed=0")
        conn.execute(
            "INSERT INTO events(page_id, kind, detail, created_at) "
            "VALUES (?,?,?,?)",
            (page_id, "reset", "重置排法并解除全部锁定", now_iso()))
    return {"ok": True}
