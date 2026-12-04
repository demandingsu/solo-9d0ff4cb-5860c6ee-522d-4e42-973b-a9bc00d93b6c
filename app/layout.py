"""试排核心引擎：分组、断行、最小变动重排、排不下诊断。

业务规则（对应需求）：
1. 词组按阅读顺序 seq 排列，每个词组整体使用一次，不能拆开分给两个气泡
   （在气泡内部允许按每行字数自动断行）；
2. 词组只能进入同说话人的气泡，不能串到别人的气泡；
3. 每个气泡至少放一组台词；
4. 断行规则：每个词组另起一行，按气泡每行字数 width 贪心断行，
   一个词组占 ceil(len(text)/width) 行，气泡内总行数不得超过 max_lines；
5. 锁定气泡的词组归属与断行在重排时完全冻结，由服务层保证不参与重排；
6. 改尺寸重排时，让「词组归属或断行发生变化」的未锁定气泡数量最少，
   并由调用方把变化的气泡标出来（changed=True）。

长度按 Unicode 码点计算，标点也算一个字。
"""
from __future__ import annotations

INF = 10**9


def text_len(text: str) -> int:
    return len(text)


def wrap_one(text: str, width: int) -> list[str]:
    """单个词组按 width 贪心断行；前提是 len(text) <= width 或允许折行。"""
    return [text[i:i + width] for i in range(0, len(text), width)]


def phrase_line_count(text: str, width: int) -> int:
    """一个词组在指定每行字数下占的行数。"""
    return (len(text) + width - 1) // width


def group_fits(bubble: dict, phrases: list[dict]) -> bool:
    """判断一组词组能否放进某个气泡（说话人、每行字数、行数上限、非空）。"""
    if not phrases:
        return False
    total_lines = 0
    for p in phrases:
        if p["speaker"] != bubble["speaker"]:
            return False
        if not p["text"]:
            return False
        # 词组可在气泡内折行（不拆到别的气泡），只看折完后的总行数
        total_lines += phrase_line_count(p["text"], bubble["width"])
        if total_lines > bubble["max_lines"]:
            return False
    return True


def build_lines(group: list[dict], width: int) -> list[dict]:
    """生成可视化行：[{phrase_id, text}]，每个词组另起一行。"""
    lines = []
    for p in group:
        for piece in wrap_one(p["text"], width):
            lines.append({"phrase_id": p["id"], "text": piece})
    return lines


def old_lines_still_valid(group: list[dict], old_lines: list[dict],
                          width: int, max_lines: int) -> bool:
    """判断旧断行在新尺寸下是否仍然成立（成立则断行视为没变）。"""
    by_phrase: dict[int, list[str]] = {}
    order = []
    for entry in old_lines:
        pid = entry["phrase_id"]
        if pid not in by_phrase:
            by_phrase[pid] = []
            order.append(pid)
        by_phrase[pid].append(entry["text"])
    if order != [p["id"] for p in group]:
        return False
    for p in group:
        pieces = by_phrase.get(p["id"], [])
        if "".join(pieces) != p["text"]:
            return False
        if any(len(piece) > width for piece in pieces):
            return False
    if len(old_lines) > max_lines:
        return False
    return True


def _is_changed(bubble: dict, group: list[dict], new_lines: list[dict],
                old: dict | None) -> bool:
    """与旧排法比较：归属或断行有变才算变。没有旧排法的气泡算变。"""
    if not old or bubble["id"] not in old:
        return True
    old_entry = old[bubble["id"]]
    if old_entry.get("phrase_ids") != [p["id"] for p in group]:
        return True
    return not old_lines_still_valid(
        group, old_entry.get("lines", []),
        bubble["width"], bubble["max_lines"],
    )


def plan(phrases: list[dict], bubbles: list[dict],
         old: dict | None = None) -> dict | None:
    """在 phrases（已按阅读顺序）与 bubbles（已按气泡顺序）之间求最优排法。

    动态规划：dp[k] 记录用前 k 个气泡覆盖前 i 个词组时的最小「变化气泡数」。
    每个气泡必须拿到至少一个词组，词组保持原序、不拆分、说话人必须一致。

    成功返回：
      {
        "assignments": {bubble_id: [phrase_id, ...]},
        "lines":       {bubble_id: [{phrase_id, text}, ...]},
        "changed":     {bubble_id: bool},
        "cost":        变化气泡总数,
      }
    排不下返回 None，诊断信息交给 diagnose()。
    """
    n, m = len(phrases), len(bubbles)
    if m == 0 or n < m:
        return None

    # dp[k]: {前缀词组数 i: (最小cost, 切点列表)}
    dp: list[dict[int, tuple[int, list]]] = [None] * (m + 1)
    dp[0] = {0: (0, [])}

    for k in range(1, m + 1):
        bubble = bubbles[k - 1]
        layer: dict[int, tuple[int, list]] = {}
        remaining_bubbles = m - k  # 后面至少要给每个气泡留一个词组
        for i, (cost, cuts) in dp[k - 1].items():
            upper = n - remaining_bubbles  # 当前气泡最晚覆盖到第 upper 个词组
            for j in range(i + 1, upper + 1):
                group = phrases[i:j]
                if not group_fits(bubble, group):
                    continue
                new_lines = build_lines(group, bubble["width"])
                added = 1 if _is_changed(bubble, group, new_lines, old) else 0
                new_cost = cost + added
                if j not in layer or new_cost < layer[j][0]:
                    layer[j] = (new_cost, cuts + [j])
        dp[k] = layer

    if n not in dp[m]:
        return None

    cost, cuts = dp[m][n]
    starts = [0] + cuts[:-1]
    assignments, lines, changed = {}, {}, {}
    for k, bubble in enumerate(bubbles):
        group = phrases[starts[k]:cuts[k]]
        assignments[bubble["id"]] = [p["id"] for p in group]
        new_lines = build_lines(group, bubble["width"])
        lines[bubble["id"]] = new_lines
        changed[bubble["id"]] = _is_changed(bubble, group, new_lines, old)
    return {"assignments": assignments, "lines": lines,
            "changed": changed, "cost": cost}


def diagnose(phrases: list[dict], bubbles: list[dict]) -> dict:
    """排不下时给出原因和第一段放不下的词组。"""
    if not bubbles:
        return {"reason": "没有可用于排版的气泡（未录入气泡，或气泡全部锁定）",
                "phrase": None}
    if len(phrases) < len(bubbles):
        return {"reason": f"可排词组只有 {len(phrases)} 组，但未锁定气泡有 "
                          f"{len(bubbles)} 个；每个气泡至少要放一组台词",
                "phrase": None}

    speaker_max_lines: dict[str, int] = {}
    for b in bubbles:
        speaker_max_lines[b["speaker"]] = max(
            speaker_max_lines.get(b["speaker"], 0), b["max_lines"])

    # 逐组检查：连「单独放进任何一个同说话人气泡」都做不到的词组，
    # 就是第一段放不下的台词。
    for p in phrases:
        if p["speaker"] not in speaker_max_lines:
            return {"reason": f"说话人「{p['speaker']}」没有对应气泡，"
                              f"词组无法放入任何气泡", "phrase": p}
        widest = max(b["width"] for b in bubbles
                     if b["speaker"] == p["speaker"])
        need_lines = phrase_line_count(p["text"], widest)
        if need_lines > speaker_max_lines[p["speaker"]]:
            return {"reason": f"该词组 {len(p['text'])} 字，按最宽的气泡"
                              f"（每行 {widest} 字）也要折 {need_lines} 行，"
                              f"超过说话人「{p['speaker']}」气泡的行数上限 "
                              f"{speaker_max_lines[p['speaker']]}",
                    "phrase": p}

    # 没有单个放不下的词组，则是组合/容量问题：逐层可行性 DP 找卡住位置
    reachable = {0}
    for b in bubbles:
        nxt = set()
        for i in reachable:
            for j in range(i + 1, len(phrases) + 1):
                if group_fits(b, phrases[i:j]):
                    nxt.add(j)
        if not nxt:
            idx = min(reachable)
            return {"reason": "排到该词组后，剩余气泡的说话人或行数上限 "
                              "已无法容纳后续台词",
                    "phrase": phrases[idx]}
        reachable = nxt

    if len(phrases) not in reachable:
        idx = max(reachable)
        return {"reason": "气泡容量不足，后面的台词无处可放（行数上限不够）",
                "phrase": phrases[idx]}
    return {"reason": "未知原因", "phrase": None}
