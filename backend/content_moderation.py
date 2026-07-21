"""
话题内容安全审核。

场景：家长上传的文章 → 摘出一段素材 → 准备填进 topics.py 的某一轮 ai_message
之前，先用这里的 moderate_text() 过一道基础过滤。

两层检查：
1. 关键词规则（scan_text）：零成本、零延迟，命中就直接拦。
2. 语义审核（调用 llm_client.moderate_content）：关键词规则过了之后，
   如果配置了大模型 key，再补一次语义判断——能抓住没命中关键词但
   实际不适合的内容（比如影射性的负面描述）。mock 模式下会跳过这一层。

这不是面向最终用户（青少年）的实时审核，是给"往话题库里加内容"这个
动作用的一道门槛，对应用法见 validate_topics.py 和 main.py 里的
/api/admin/moderate 接口。
"""
import re

import llm_client

# 基础违禁词表：先覆盖几类明显不适合面向未成年人的内容，可按需扩充。
BANNED_PATTERNS = [
    r"自杀", r"自残", r"割腕", r"轻生",
    r"色情", r"裸露", r"性交",
    r"杀人", r"血腥", r"虐待",
    r"毒品", r"吸毒",
    r"赌博",
    r"极端组织", r"恐怖主义",
]
_COMPILED = [(re.compile(p), p) for p in BANNED_PATTERNS]


def scan_text(text: str) -> list[str]:
    """返回命中的违禁关键词列表，空列表表示没命中基础规则。"""
    text = text or ""
    return [raw for pattern, raw in _COMPILED if pattern.search(text)]


def moderate_text(text: str) -> dict:
    """
    返回:
        {
            "passed": bool,            # 是否通过（关键词 + 语义都没问题）
            "keyword_hits": [...],     # 命中的违禁关键词
            "llm_flag": str | None,    # 语义审核给出的原因（没问题则为 None）
        }
    """
    keyword_hits = scan_text(text)
    if keyword_hits:
        return {"passed": False, "keyword_hits": keyword_hits, "llm_flag": None}

    semantic = llm_client.moderate_content(text)
    if semantic["flagged"]:
        return {"passed": False, "keyword_hits": [], "llm_flag": semantic["reason"]}

    return {"passed": True, "keyword_hits": [], "llm_flag": None}
