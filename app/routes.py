"""HTTP 路由：一页试排界面与 JSON API。"""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request

from . import db

bp = Blueprint("main", __name__)


def conn():
    return db.get_conn(current_app.config["DB_PATH"])


def bad(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/api/state")
def get_state():
    c = conn()
    try:
        return jsonify(db.fetch_state(c))
    finally:
        c.close()


def _require_fields(payload: dict, fields: list[str]):
    for f in fields:
        if f not in payload or payload[f] in (None, ""):
            return f"缺少字段：{f}"
    return None


@bp.post("/api/phrases")
def add_phrase():
    payload = request.get_json(silent=True) or {}
    err = _require_fields(payload, ["speaker", "text"])
    if err:
        return bad(err)
    speaker, text = str(payload["speaker"]).strip(), str(payload["text"]).strip()
    if not speaker or not text:
        return bad("说话人和台词不能为空")
    c = conn()
    try:
        db.add_phrase(c, speaker, text)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()


@bp.delete("/api/phrases/<int:phrase_id>")
def delete_phrase(phrase_id: int):
    c = conn()
    try:
        err = db.delete_phrase(c, phrase_id)
        if err:
            return bad(err, 409)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()


@bp.post("/api/bubbles")
def add_bubble():
    payload = request.get_json(silent=True) or {}
    err = _require_fields(payload, ["speaker", "width", "max_lines"])
    if err:
        return bad(err)
    try:
        width, max_lines = int(payload["width"]), int(payload["max_lines"])
    except (TypeError, ValueError):
        return bad("每行字数和行数上限必须是正整数")
    if width <= 0 or max_lines <= 0:
        return bad("每行字数和行数上限必须是正整数")
    c = conn()
    try:
        db.add_bubble(c, str(payload["speaker"]).strip(), width, max_lines)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()


@bp.delete("/api/bubbles/<int:bubble_id>")
def delete_bubble(bubble_id: int):
    c = conn()
    try:
        err = db.delete_bubble(c, bubble_id)
        if err:
            return bad(err, 409)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()


@bp.post("/api/layout/auto")
def auto_layout():
    c = conn()
    try:
        result = db.auto_layout(c)
        if not result["ok"]:
            return jsonify(result), 422
        result["state"] = db.fetch_state(c)
        return jsonify(result)
    finally:
        c.close()


@bp.post("/api/bubbles/<int:bubble_id>/resize")
def resize_bubble(bubble_id: int):
    payload = request.get_json(silent=True) or {}
    err = _require_fields(payload, ["width", "max_lines"])
    if err:
        return bad(err)
    try:
        width, max_lines = int(payload["width"]), int(payload["max_lines"])
    except (TypeError, ValueError):
        return bad("每行字数和行数上限必须是正整数")
    c = conn()
    try:
        result = db.resize_bubble(c, bubble_id, width, max_lines)
        if not result["ok"]:
            code = 404 if result.get("error") == "气泡不存在" else 422
            return jsonify(result), code
        result["state"] = db.fetch_state(c)
        return jsonify(result)
    finally:
        c.close()


@bp.post("/api/bubbles/<int:bubble_id>/lock")
def lock_bubble(bubble_id: int):
    c = conn()
    try:
        err = db.set_lock(c, bubble_id, True)
        if err:
            return bad(err, 409)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()


@bp.post("/api/bubbles/<int:bubble_id>/unlock")
def unlock_bubble(bubble_id: int):
    c = conn()
    try:
        err = db.set_lock(c, bubble_id, False)
        if err:
            return bad(err, 409)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()


@bp.post("/api/layout/reset")
def reset_layout():
    c = conn()
    try:
        db.reset_layout(c)
        return jsonify({"ok": True, "state": db.fetch_state(c)})
    finally:
        c.close()
