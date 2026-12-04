# 漫画气泡试排（Manga Bubble Typesetting）

漫画嵌字试排小工具：录入按阅读顺序排列的台词词组和气泡，自动把词组分配到
同说话人的气泡并按每行字数断行；嵌完可锁定，改气泡尺寸后自动重排，并让
「词组归属或断行发生变化」的气泡数量最少，把需要重贴的气泡标出来。排不下时
指出第一段放不下的词组，并保留原尺寸、排法和锁定。

## 功能对照

| 需求 | 实现 |
| --- | --- |
| Flask 单页 + SQLite | Flask 蓝图 + 原生 JS 单页；SQLite 存页面/词组/气泡/排法/锁定/日志/快照 |
| 录入词组与气泡，均标说话人 | 页面上两个表单；词组按录入顺序 `seq` 即阅读顺序 |
| 气泡填每行字数、行数上限 | `width`、`max_lines` 正整数校验 |
| 每气泡至少一组，词组各用一次、不拆开、不串说话人 | `app/layout.py` 的顺序 DP 强制约束；词组只在气泡内部折行，不会拆到别的气泡 |
| 嵌完可锁定 | 锁定写入 `bubbles.locked`，锁定事件入 `events` 表 |
| 改尺寸保住锁定气泡的词组与断行 | 锁定气泡不参与重排，仅更新尺寸，旧断行原样保留 |
| 变化气泡数最少并标出 | DP 以「变化气泡数」为代价求最优；变化气泡 `changed=1`，页面橙色高亮「需重贴」 |
| 排不下指出哪段放不下 | 返回 422 与诊断：说话人不匹配 / 折后超行数上限 / 容量耗尽，指出具体词组 |
| 排不下保留原尺寸、排法、锁定 | 重排在内存中完成，成功才开事务落库；失败不写任何数据（有测试覆盖） |
| Docker Compose 启动、打开即样页 | 见下；首次启动自动播种样页（6 词组、4 气泡） |

## 断行模型（重要约定）

- 每个词组在气泡内**另起一行**，按 `width`（每行字数）贪心折行，占
  `ceil(字数 / width)` 行；词组不会被拆到两个气泡。
- 一个气泡可放多个同说话人词组，气泡内总行数不得超过 `max_lines`。
- 长度按 Unicode 码点计，标点也算一个字。
- 「断行没变」的判定：旧的每一行在新宽度下都不超长、总行数不超新上限、
  且词组归属相同。满足就原样保留旧断行，否则重新贪心断行并标记该气泡。

## 快速开始（Docker Compose）

```bash
docker compose up --build
# 浏览器打开 http://localhost:8000
```

数据库保存在命名卷 `typeset-data`（容器内 `/app/data/typeset.db`），
`docker compose down` 不会丢数据；`down -v` 才会删除卷并在下次启动重新播种。

## 本地运行（无 Docker 时）

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python run.py            # http://127.0.0.1:8000
# 或用容器同款命令：
gunicorn --bind 0.0.0.0:8000 --workers 2 run:app
```

数据库路径由环境变量 `TYPESET_DB` 控制，默认 `./data/typeset.db`；
库为空时自动写入样页数据。

## 测试

```bash
python -m unittest discover -s tests -v
```

- `tests/test_layout.py`：折行、可行性、最小变化 DP、排不下诊断（13 个）
- `tests/test_api.py`：Flask API 全流程——试排、锁定冻结、改尺寸成功/失败、
  失败回滚、删除守卫、说话人不匹配（7 个）

## HTTP API 摘要

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/state` | 整页状态（词组、气泡、按行排法、日志、快照） |
| POST | `/api/phrases` | `{speaker, text}` 新增词组（追加到阅读顺序末尾） |
| DELETE | `/api/phrases/<id>` | 删除未入排法的词组 |
| POST | `/api/bubbles` | `{speaker, width, max_lines}` 新增气泡 |
| DELETE | `/api/bubbles/<id>` | 删除未锁定气泡 |
| POST | `/api/layout/auto` | 整体试排（锁定气泡冻结） |
| POST | `/api/layout/reset` | 清空排法并解锁 |
| POST | `/api/bubbles/<id>/resize` | `{width, max_lines}` 改尺寸并重排 |
| POST | `/api/bubbles/<id>/lock` · `/unlock` | 锁定 / 解锁 |

排不下时 resize/auto 返回 HTTP 422：

```json
{
  "ok": false,
  "error": "排不下，已保留原尺寸、排法和锁定",
  "kept": true,
  "diagnosis": {
    "reason": "该词组 8 字，按最宽的气泡（每行 2 字）也要折 4 行，超过……行数上限 2",
    "phrase": {"seq": 3, "speaker": "春香", "text": "等等我，我也去！"}
  }
}
```

## 目录结构

```
app/
  __init__.py      应用工厂，初始化 DB
  layout.py        纯算法：分组可行性、断行、最小变化 DP、诊断
  db.py            SQLite 持久层与事务
  routes.py        页面与 JSON API
  sample_data.py   样页种子数据
  templates/ static/  单页前端（无外部 CDN 依赖）
tests/             unittest 测试
Dockerfile  docker-compose.yml  requirements.txt  run.py
```
