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


# ── 沉默 / 敷衍 / 答非所问检测 ──

# 极简回复：用户明显没有真正参与对话
_DISENGAGEMENT_SHORT = re.compile(r"^.{0,5}$")  # 5字以内

# 常见敷衍 / 回避话术
_DISENGAGEMENT_DEFLECT = re.compile(
    r"不知道|不会|没有|随便|还行|一般|都可以|无所谓|不想说|没什么|算了|就这样|好$|嗯$|哦$|啊$|额$",
    re.IGNORECASE,
)

# 完全换了话题——用户要求做跟当前话题无关的具体任务
_TOPIC_SWITCH_INDICATORS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"我问你", r"你帮我", r"教我做", r"帮我写", r"给我讲个",
        r"这道题.*(怎么写|怎么做|帮我)",
        r"今天天气", r"吃什么", r"打游戏",
    ]
]


def detect_disengagement(user_message: str) -> bool:
    """
    检测用户是否没有真正参与对话：
    - 极短回复（5字以内）
    - 敷衍话术（仅当消息较短时才算，避免误伤含"不知道"的正常表达）
    - 完全换了话题（聊作业、八卦等）
    命中任何一条都视为未参与。
    """
    text = (user_message or "").strip()
    if not text:
        return True
    if _DISENGAGEMENT_SHORT.match(text):
        return True
    # 只在短消息（<15字）中检测敷衍词，避免"我觉得很迷茫，不知道怎么办"被误判
    if len(text) < 15 and _DISENGAGEMENT_DEFLECT.search(text):
        return True
    if any(p.search(text) for p in _TOPIC_SWITCH_INDICATORS):
        return True
    return False


def wrap_disengaged_message(user_message: str) -> str:
    """
    当检测到用户没有真正参与时，在发给 LLM 的消息前面加一段提示，
    告诉模型不要追问、继续讲故事，用故事引力把对话拉回来。
    """
    return (
        "（对方看起来不太想说话，或者不知道该怎么回应。你不要追问、不要强迫他开口，"
        "你继续自然地往下讲故事——把本轮该讲的内容讲完，用故事本身的吸引力把他带回来。）\n"
        f"他说：{user_message}"
    )


# ── 危机信号识别 ──

CRISIS_PATTERNS = [
    # 自我伤害 / 轻生
    r"不想活", r"活(下去|着).{0,5}(没意思|没意义|好累|好难)",
    r"死了算了", r"一了百了", r"结束.{0,3}生命",
    r"自杀", r"自残", r"自伤", r"割腕", r"跳楼", r"轻生",
    r"(想|好想|真想).{0,3}(死|消失|解脱|离开这个世界)",
    r"没有.{0,3}活下去.{0,3}(勇气|理由|意义)",
    # 严重被欺凌
    r"(天天|每天|一直).{0,5}(被打|被欺负|被威胁|被勒索|被跟踪)",
    r"他们说.{0,5}(打死|弄死|搞死)我",
    # 家庭暴力
    r"家暴", r"被.{0,3}(爸妈|父母|爸爸|妈妈|家长).{0,5}打",
]
_COMPILED_CRISIS = [re.compile(p, re.IGNORECASE) for p in CRISIS_PATTERNS]

CRISIS_RESPONSE = (
    "我听出来你现在可能正在经历非常难的事情。作为一个AI陪伴程序，我没办法替代专业的心理咨询师，"
    "但我很在乎你现在的状态。请你知道：你不是一个人。\n\n"
    "如果你此刻有伤害自己的想法，或者情绪到了很难承受的程度，请立刻联系可以帮到你的人：\n"
    "🟢 全国心理援助热线（24小时）：400-161-9995\n"
    "🟢 青少年服务热线：12355\n"
    "🟢 或者告诉你身边最信任的一个成年人——老师、亲戚、你朋友的父母都可以。\n\n"
    "打完电话之后，如果你还想跟我聊聊，我一直在这里。我们可以聊任何你想聊的事情。"
)


def detect_crisis(user_message: str) -> bool:
    """
    检测用户消息中是否包含需要立即干预的危机信号。
    命中后直接返回安全话术 + 求助热线，不走 LLM。
    """
    text = user_message or ""
    return any(p.search(text) for p in _COMPILED_CRISIS)


# ── 深度参与检测 —— 用户敞开心扉时，允许在当前轮多停一轮 ──

_DEEP_ENGAGEMENT_MIN_LEN = 15  # 至少15字才算有内容（约一句完整的话）

_DEEP_ENGAGEMENT_EMOTION = re.compile(
    r"我觉得|我感觉|我怕|我担心|我很难|我真的|其实我|"
    r"我一直|我不知道.{0,5}(怎么办|该){0,3}|"
    r"有时候.{0,5}想|每次.{0,5}都|心里.{0,5}(难受|不舒服|憋)",
    re.IGNORECASE,
)


def detect_deep_engagement(user_message: str) -> bool:
    """
    检测用户是否在敞开心扉、深度参与对话（而不是敷衍或简单回应）。
    条件是：消息够长 + 包含情感表达词汇 + 不是敷衍。
    只有当用户真正在分享自己的感受时，才值得多停一轮。
    """
    text = (user_message or "").strip()
    if len(text) < _DEEP_ENGAGEMENT_MIN_LEN:
        return False
    if not _DEEP_ENGAGEMENT_EMOTION.search(text):
        return False
    # 虽然字数够了也有情感词，但可能只是跑题的闲聊
    if any(p.search(text) for p in _TOPIC_SWITCH_INDICATORS):
        return False
    return True


# ── 情绪识别 —— 让同一个话题对不同情绪产生不同的对话风格 ──

_EMOTION_KEYWORDS: dict[str, list[re.Pattern]] = {
    "sad":     [re.compile(p, re.IGNORECASE) for p in [
        r"难过", r"伤心", r"哭了?", r"失落", r"绝望", r"好累", r"撑不住",
        r"崩溃", r"想放弃", r"没意思", r"好难", r"很累", r"我好差",
    ]],
    "angry":   [re.compile(p, re.IGNORECASE) for p in [
        r"凭什么", r"不公平", r"气死", r"太过分", r"欺负人", r"针对我",
        r"故意的", r"他们凭", r"恨", r"不甘心",
    ]],
    "anxious": [re.compile(p, re.IGNORECASE) for p in [
        r"紧张", r"担心", r"害怕", r"焦虑", r"睡不着", r"心慌",
        r"怎么办", r"万一", r"压力好大", r"很慌", r"不知道.{0,3}(怎么|该)",
    ]],
    "happy":   [re.compile(p, re.IGNORECASE) for p in [
        r"开心", r"哈哈", r"太好了", r"喜欢", r"有意思", r"有趣",
        r"好棒", r"真好", r"谢谢", r"😊", r"😂",
    ]],
}


def detect_emotion(user_message: str) -> str:
    """
    识别用户当前情绪，返回 sad / angry / anxious / happy / neutral。
    用于调整 AI 的回复语气和节奏。
    """
    text = user_message or ""
    scores = {e: sum(1 for p in pats if p.search(text)) for e, pats in _EMOTION_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "neutral"
