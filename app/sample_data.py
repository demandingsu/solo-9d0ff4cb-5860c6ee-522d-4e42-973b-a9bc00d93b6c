"""样页数据：一页漫画，两位说话人，六个词组，四个气泡。"""

SAMPLE_PAGE = {"title": "样页：放学后的对话"}

SAMPLE_PHRASES = [
    {"seq": 1, "speaker": "春香", "text": "你今天怎么也走这边？"},
    {"seq": 2, "speaker": "夏树", "text": "绕路去书店看看新刊。"},
    {"seq": 3, "speaker": "春香", "text": "等等我，我也去！"},
    {"seq": 4, "speaker": "春香", "text": "我想买那本画集很久了。"},
    {"seq": 5, "speaker": "夏树", "text": "那快走，晚了会卖光。"},
    {"seq": 6, "speaker": "夏树", "text": "你带会员卡了吗？"},
]

SAMPLE_BUBBLES = [
    {"seq": 1, "speaker": "春香", "width": 6, "max_lines": 3},
    {"seq": 2, "speaker": "夏树", "width": 6, "max_lines": 3},
    {"seq": 3, "speaker": "春香", "width": 6, "max_lines": 4},
    {"seq": 4, "speaker": "夏树", "width": 6, "max_lines": 4},
]
