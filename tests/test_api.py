"""Flask API 集成测试：临时 SQLite 库，覆盖试排、锁定、改尺寸、排不下。"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmp.name, "test.db")
        app = create_app(db_path)
        app.testing = True
        self.client = app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def get(self, path):
        return self.client.get(path)

    def post(self, path, payload=None):
        return self.client.post(path, data=json.dumps(payload or {}),
                                content_type="application/json")

    def delete(self, path):
        return self.client.delete(path)

    def test_seed_and_auto_layout(self):
        state = self.get("/api/state").get_json()
        self.assertEqual(len(state["phrases"]), 6)
        self.assertEqual(len(state["bubbles"]), 4)
        self.assertFalse(any(state["assignments"].values()))

        r = self.post("/api/layout/auto").get_json()
        self.assertTrue(r["ok"])
        state = r["state"]
        # 每个气泡至少一组，六个词组各用一次（assignments 按行存，词组需去重）
        used = []
        for bid, rows in state["assignments"].items():
            self.assertTrue(rows)
            used += sorted({row["phrase_id"] for row in rows})
        self.assertEqual(sorted(used), sorted(p["id"] for p in state["phrases"]))
        # 首次排版不标 changed
        self.assertFalse(any(b["changed"] for b in state["bubbles"]))
        # 气泡 #3 承载两个词组（8 字 + 11 字），共 2+2=4 行
        bubble3 = next(b for b in state["bubbles"] if b["seq"] == 3)
        lines = state["assignments"][str(bubble3["id"])]
        self.assertEqual(len(lines), 4)

    def _auto(self):
        return self.post("/api/layout/auto").get_json()["state"]

    def test_lock_freezes_assignment(self):
        state = self._auto()
        target = state["bubbles"][0]
        r = self.post(f"/api/bubbles/{target['id']}/lock").get_json()
        self.assertTrue(r["ok"])
        locked_lines = [dict(x) for x in r["state"]["assignments"][str(target["id"])]]

        # 锁定气泡改尺寸：排法与断行冻结
        r = self.post(f"/api/bubbles/{target['id']}/resize",
                      {"width": 3, "max_lines": 3}).get_json()
        self.assertTrue(r["ok"], r)
        self.assertTrue(r.get("locked_kept"))
        st = r["state"]
        b = next(x for x in st["bubbles"] if x["id"] == target["id"])
        self.assertEqual(b["width"], 3)
        self.assertTrue(b["locked"])
        self.assertEqual(
            [(x["phrase_id"], x["text"]) for x in
             st["assignments"][str(target["id"])]],
            [(x["phrase_id"], x["text"]) for x in locked_lines])
        self.assertFalse(b["changed"])

    def test_resize_success_marks_changed_minimally(self):
        state = self._auto()
        # 未锁定的夏树气泡 #2 加宽到 7：旧断行仍成立，应 0 变化
        b2 = next(b for b in state["bubbles"] if b["seq"] == 2)
        r = self.post(f"/api/bubbles/{b2['id']}/resize",
                      {"width": 7, "max_lines": 3}).get_json()
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["changed_count"], 0)
        self.assertEqual(r["changed_ids"], [])

        # 春香气泡 #1 缩到 width=3：10 字词组需 4 行，把上限放到 4，
        # 排得下但断行必变，且只标这一个气泡
        b1 = next(b for b in r["state"]["bubbles"] if b["seq"] == 1)
        r = self.post(f"/api/bubbles/{b1['id']}/resize",
                      {"width": 3, "max_lines": 4}).get_json()
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["changed_count"], 1)
        self.assertEqual(r["changed_ids"], [b1["id"]])
        st = r["state"]
        changed_bubble = next(b for b in st["bubbles"] if b["id"] == b1["id"])
        self.assertTrue(changed_bubble["changed"])
        # 其他气泡不标 changed
        self.assertFalse(any(b["changed"] for b in st["bubbles"]
                             if b["id"] != b1["id"]))

    def test_resize_impossible_keeps_everything(self):
        state = self._auto()
        before = {b["id"]: (b["width"], b["max_lines"], b["locked"])
                  for b in state["bubbles"]}
        # 把春香气泡 #3（承载 7 字词组）改成每行 2 字、上限 2 行：
        # 该词组需要 4 行，任何春香气泡都放不下
        b3 = next(b for b in state["bubbles"] if b["seq"] == 3)
        resp = self.post(f"/api/bubbles/{b3['id']}/resize",
                         {"width": 2, "max_lines": 2})
        self.assertEqual(resp.status_code, 422)
        body = resp.get_json()
        self.assertFalse(body["ok"])
        self.assertTrue(body["kept"])
        self.assertIn("diagnosis", body)
        self.assertEqual(body["diagnosis"]["phrase"]["seq"], 3)

        # 数据库里原尺寸、排法、锁定全部保留
        st = self.get("/api/state").get_json()
        for b in st["bubbles"]:
            self.assertEqual((b["width"], b["max_lines"], b["locked"]),
                             before[b["id"]])
        used = sorted({pid for rows in st["assignments"].values()
                       for pid in (r["phrase_id"] for r in rows)})
        self.assertEqual(used, sorted(p["id"] for p in st["phrases"]))

    def test_lock_with_locked_bubble_reflow(self):
        state = self._auto()
        # 锁定春香 #1；把未锁定的春香 #3 缩窄，#3 断行变化、#1 冻结不变
        b1 = next(b for b in state["bubbles"] if b["seq"] == 1)
        self.post(f"/api/bubbles/{b1['id']}/lock")
        b3 = next(b for b in state["bubbles"] if b["seq"] == 3)
        # width 4：p3 折 2 行、p4(11 字) 折 3 行，共 5 行
        r = self.post(f"/api/bubbles/{b3['id']}/resize",
                      {"width": 4, "max_lines": 5}).get_json()
        self.assertTrue(r["ok"], r)
        st = r["state"]
        locked = next(b for b in st["bubbles"] if b["id"] == b1["id"])
        self.assertTrue(locked["locked"])
        self.assertFalse(locked["changed"])
        changed = next(b for b in st["bubbles"] if b["id"] == b3["id"])
        self.assertTrue(changed["changed"])
        # 锁定气泡的词组没有被挪走
        locked_pids = {row["phrase_id"]
                       for row in st["assignments"][str(b1["id"])]}
        self.assertEqual(locked_pids, {state["phrases"][0]["id"]})

    def test_validation_and_delete_guards(self):
        r = self.post("/api/phrases", {"speaker": "", "text": "x"})
        self.assertEqual(r.status_code, 400)
        r = self.post("/api/bubbles", {"speaker": "甲", "width": 0,
                                       "max_lines": 3})
        self.assertEqual(r.status_code, 400)

        self._auto()
        st = self.get("/api/state").get_json()
        pid = st["phrases"][0]["id"]
        r = self.delete(f"/api/phrases/{pid}")
        self.assertEqual(r.status_code, 409)  # 已在排法中，禁止删除
        bid = st["bubbles"][0]["id"]
        self.post(f"/api/bubbles/{bid}/lock")
        r = self.delete(f"/api/bubbles/{bid}")
        self.assertEqual(r.status_code, 409)  # 锁定气泡禁止删除

        r = self.post("/api/layout/reset").get_json()
        self.assertTrue(r["ok"])
        st = r["state"]
        self.assertFalse(any(st["assignments"].values()))
        self.assertFalse(any(b["locked"] for b in st["bubbles"]))
        # 重置后可以删除
        r = self.delete(f"/api/phrases/{pid}")
        self.assertEqual(r.status_code, 200)

    def test_unlock_then_relayout_marks_changes(self):
        state = self._auto()
        b1 = next(b for b in state["bubbles"] if b["seq"] == 1)
        # 锁定 -> 改尺寸（冻结）-> 解锁 -> 重新试排，解锁后 changed 必须清零，
        # 重新试排时与旧断行比较，而不是当成首次排版
        self.post(f"/api/bubbles/{b1['id']}/lock")
        self.post(f"/api/bubbles/{b1['id']}/resize",
                  {"width": 3, "max_lines": 4})
        st = self.post(f"/api/bubbles/{b1['id']}/unlock").get_json()["state"]
        unlocked = next(b for b in st["bubbles"] if b["id"] == b1["id"])
        self.assertFalse(unlocked["locked"])
        self.assertFalse(unlocked["changed"])
        r = self.post("/api/layout/auto").get_json()
        self.assertTrue(r["ok"])
        st = r["state"]
        target = next(b for b in st["bubbles"] if b["id"] == b1["id"])
        # width=3 下 10 字词组断行与原 width=6 不同，应被标出
        self.assertTrue(target["changed"])

    def test_speaker_mismatch_is_rejected(self):
        # 加一个没有对应气泡的说话人词组，试排应 422 并指明词组
        r = self.post("/api/phrases",
                      {"speaker": "路人", "text": "请问有人吗"}).get_json()
        self.assertTrue(r["ok"])
        resp = self.post("/api/layout/auto")
        self.assertEqual(resp.status_code, 422)
        body = resp.get_json()
        self.assertEqual(body["diagnosis"]["phrase"]["speaker"], "路人")
        # 失败后仍无排法
        st = self.get("/api/state").get_json()
        self.assertFalse(any(st["assignments"].values()))


if __name__ == "__main__":
    unittest.main()
