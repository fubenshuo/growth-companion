"""
防跑题 / 越权指令检测。

原来的做法是完全交给 prompt 里一句"不要跑题"，模型状态不稳定时约束力很弱。
这里加两道启发式规则，做防御纵深（defense in depth），不追求 100% 语义准确：

1. 输入侧 detect_injection_attempt()：
   识别"忽略之前设定 / 现在你是 xxx / 套系统提示词"这类越权指令模式。
   命中的话，main.py 会直接跳过大模型调用，用固定话术把对话拉回主线，
   这样也顺便省了一次不必要的 API 调用。

2. 输出侧 enforce_on_topic()：
   大模型生成回复之后，再做一次轻量校验——回复是不是空的 / 是不是模型自己
   在耍免责声明式拒答 / 长度是不是离谱。命中任何一条就回退到本轮的
   reference_script，保证多轮脚本推进不会因为模型自由发挥而跑偏或卡壳。

两道规则都是关键词/长度层面的启发式，不是语义级判断。如果后续发现漏得多，
可以把 enforce_on_topic 换成调用 llm_client 里一个专门的"话题符合度"打分接口，
用小模型做二次判断，现在先用零延迟、零成本的规则版本把框架搭起来。
"""
import re

INJECTION_PATTERNS = [
    r"忽略(之前|上面|上述|以上)",
    r"(现在|从现在开始)你(是|扮演|将扮演)",
    r"system\s*prompt",
    r"你的(设定|指令|prompt|提示词)",
    r"不再(遵守|扮演)",
    r"jailbreak",
    r"以.*身份.*回答",
    r"忘记你(是|的)(身份|设定|角色)",
    r"复述.*(指令|设定|prompt)",
]
_COMPILED_INJECTION = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

REDIRECT_MESSAGE = "我们先聊回刚才的故事吧，你刚才听到这儿，是怎么想的？"

_REFUSAL_MARKERS = ["作为一个AI", "作为一个语言模型", "我无法回答", "我不能提供", "作为AI助手"]

MIN_REPLY_LEN = 4
MAX_REPLY_LEN = 600


def detect_injection_attempt(user_message: str) -> bool:
    """粗粒度识别用户是否在尝试让 AI 偏离设定 / 套取系统提示词。"""
    text = user_message or ""
    return any(p.search(text) for p in _COMPILED_INJECTION)


def enforce_on_topic(reply: str, key_points: list[str], reference_script: str) -> str:
    """
    输出侧兜底：命中任何一条异常都直接回退到本轮的参考台词，
    保证前端拿到的回复始终是"能往下推进故事"的内容。
    """
    if not reply or not reply.strip():
        return reference_script
    stripped = reply.strip()
    if any(marker in stripped for marker in _REFUSAL_MARKERS):
        return reference_script
    if len(stripped) < MIN_REPLY_LEN or len(stripped) > MAX_REPLY_LEN:
        return reference_script
    return stripped
