"""
动态话题生成器。
用户描述自己的困扰 → LLM 实时生成一个 5 轮结构化深度话题，
格式与 topics.py 中手写的话题完全一致。
"""
import json
import re
import llm_client

GENERATE_TOPIC_PROMPT = """你是一位资深的青少年成长陪伴内容策划师。用户描述了自己目前遇到的困扰，请你根据这个困扰，生成一个5轮的结构化深度话题。

话题的要求：
1. 每一轮都是故事驱动的——讲案例、用比喻、做思想实验，不要说教
2. 5轮之间有递进关系：引入共情→展示案例→认知重构→行动指南→收尾升华
3. 引用至少一个真实/合理的案例来增加共鸣
4. 每轮的 ai_message 要在 150-350 字之间，口语化、温暖
5. 核心信息要正面、积极，符合青少年成长陪伴的定位
6. 话题名称要有画面感，像一本书的章节标题

用户的困扰：{situation}
{context_hint}

请只输出 JSON（不要用 markdown 代码块包裹），格式如下：
{{
  "topic_id": "custom_xxx（英文下划线命名）",
  "topic_name": "话题名称（有画面感，15字以内）",
  "core_message": "核心信息（一句话）",
  "tags": ["标签1", "标签2", "标签3"],
  "rounds": [
    {{
      "round": 1,
      "trigger": "第1轮触发场景",
      "ai_message": "150-350字的第1轮故事/案例/引导",
      "expected_user_response": "期望用户产生的反应",
      "key_points": ["要点1", "要点2", "要点3"]
    }},
    ...共5轮
  ]
}}"""


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:]
    return stripped.strip()


def generate_topic(situation: str, user_context: str = "") -> dict | None:
    """
    根据用户描述的困扰，动态生成一个 5 轮结构化话题。
    返回与 topics.py 中 TOPICS 条目相同格式的 dict，失败返回 None。
    """
    if not situation or not situation.strip():
        return None

    context_hint = ""
    if user_context:
        context_hint = f"\n（补充信息：关于这个孩子，你之前了解到的——{user_context}。请在话题中自然地关联ta的经历。）"

    prompt = GENERATE_TOPIC_PROMPT.format(situation=situation.strip(), context_hint=context_hint)

    if llm_client.is_mock_mode():
        # Mock 模式：返回一个简单的通用话题
        return {
            "topic_name": f"关于「{situation[:15]}」的对话",
            "total_rounds": 3,
            "core_message": "每一种困扰都是成长的邀请函",
            "tags": ["成长", "陪伴"],
            "rounds": [
                {
                    "round": 1, "trigger": "共情",
                    "ai_message": f"我听到了你说的——「{situation[:30]}」。谢谢你愿意把这件事告诉我。我们先不急着找答案，先聊聊这件事让你最难受的是什么。",
                    "expected_user_response": "引导用户描述感受",
                    "key_points": ["共情", "允许情绪存在"],
                },
                {
                    "round": 2, "trigger": "案例",
                    "ai_message": "你让我想起一个人。他遇到过跟你类似的情况，当时他也觉得走不出来了。但后来发生了一件小事，让他看到了不一样的东西……",
                    "expected_user_response": "引导用户产生共鸣",
                    "key_points": ["案例引入", "不孤独"],
                },
                {
                    "round": 3, "trigger": "收尾",
                    "ai_message": f"今天聊了很多，我想说的是——{situation[:20]}这件事，不是你一个人的战斗。很多人走过跟你一样的路，他们都走出来了。下次你想继续聊的时候，我一直在。",
                    "expected_user_response": "给用户希望和方向",
                    "key_points": ["希望", "陪伴"],
                },
            ],
        }

    try:
        resp = llm_client._client.chat.completions.create(
            model=llm_client.LLM_MODEL,
            messages=[
                {"role": "system", "content": "你是一个专业的内容策划师。只输出 JSON，不要输出任何多余文字。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=2000,
            temperature=0.8,
        )
        raw = resp.choices[0].message.content.strip()
        raw = _strip_fence(raw)
        data = json.loads(raw)

        # 校验必要字段
        required = ["topic_name", "rounds"]
        for key in required:
            if key not in data:
                raise ValueError(f"Missing key: {key}")

        # 确保每轮有 ai_message
        for i, r in enumerate(data.get("rounds", [])):
            r["round"] = i + 1
            if "ai_message" not in r:
                r["ai_message"] = ""
            if "key_points" not in r:
                r["key_points"] = []

        data["total_rounds"] = len(data["rounds"])
        data["tags"] = data.get("tags", ["成长"])
        data["core_message"] = data.get("core_message", "每一种困扰都是成长的邀请函")

        return data
    except Exception:
        return None


# 临时话题缓存：避免同一段对话中重复生成
_cache: dict[str, dict] = {}


def get_or_generate(situation: str, user_context: str = "") -> dict | None:
    """带缓存的生成：相同 situation 不重复调用 LLM。"""
    key = situation.strip()[:50]
    if key in _cache:
        return _cache[key]
    topic = generate_topic(situation, user_context)
    if topic:
        _cache[key] = topic
    return topic
