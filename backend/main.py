import json as _json
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import content_moderation
import db
import guardrails
import llm_client
import topic_generator
from topics import TOPICS, get_topic_list

# ── 动态生成的话题临时存储（内存，重启清空）──
_CUSTOM_TOPICS: dict[str, dict] = {}

app = FastAPI(title="AI成长陪伴 - MVP")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 本地开发用，上线前记得收紧
    allow_methods=["*"],
    allow_headers=["*"],
)

db.init_db()

# 轮次停留追踪：当用户在某轮敞开心扉时，允许停一轮不推进。
# key: session_id, value: 已经停留过的轮次编号（每个 session 每轮最多停一次）
_STAY_TRACKER: dict[str, int] = {}

# ── 话题推荐链：聊完一个话题后，推荐相关的下一个话题 ──
TOPIC_SUGGESTIONS: dict[str, list[str]] = {
    "jian_chi_re_ai":          ["zi_wo_ren_tong", "ni_ning_li_tai_tou"],
    "lie_feng_zhong_de_guang": ["you_yi_po_lie", "zi_wo_ren_tong"],
    "ni_ning_li_tai_tou":      ["jian_chi_re_ai", "xue_ya_jiao_lv"],
    "hua_kai_you_shi":         ["zi_wo_ren_tong", "jian_chi_re_ai"],
    "xue_ya_jiao_lv":          ["ni_ning_li_tai_tou", "zi_wo_ren_tong"],
    "qin_zi_wu_jie":           ["zi_wo_ren_tong", "you_yi_po_lie"],
    "zi_wo_ren_tong":          ["jian_chi_re_ai", "hua_kai_you_shi"],
    "you_yi_po_lie":           ["zi_wo_ren_tong", "lie_feng_zhong_de_guang"],
}


def _suggestion_list(topic_ids: list[str]) -> list[dict]:
    """把话题 ID 列表转成前端可用的精简信息。"""
    result = []
    for tid in topic_ids:
        t = TOPICS.get(tid)
        if t:
            result.append({"id": tid, "name": t["topic_name"], "tags": t["tags"][:2]})
    return result


class StartRequest(BaseModel):
    topic_id: str
    user_id: str = ""


class ChatRequest(BaseModel):
    session_id: str
    message: str
    user_id: str = ""


class ModerateRequest(BaseModel):
    text: str


def _build_user_context(profile: dict) -> str:
    """根据用户画像构建注入 prompt 的记忆上下文。"""
    if not profile:
        return ""
    facts = profile.get("key_facts", [])
    hint = profile.get("emotional_hint", "")
    topics = profile.get("topics_discussed", [])
    if not facts and not hint:
        return ""

    parts = ["【关于这个孩子，你之前了解到的】"]
    if facts:
        parts.append("ta提到过：" + "；".join(facts[:5]))
    if hint:
        parts.append(f"ta的情绪特点：{hint}")
    if topics:
        parts.append(f"ta之前聊过的话题类型：{'、'.join(topics[-3:])}")
    parts.append("在对话中，如果话题自然关联到了以上信息，可以像老朋友一样自然提及。\n")
    return "\n".join(parts)


def _update_user_profile(user_id: str, topic_id: str, history: list[dict]) -> None:
    """话题结束后：提取用户信息，更新画像。"""
    if not user_id:
        return
    extracted = llm_client.extract_user_facts(history)
    profile = db.get_profile(user_id)

    # 合并新旧信息
    old_facts = profile.get("key_facts", [])
    new_facts = [f for f in extracted.get("facts", []) if f not in old_facts]
    profile["key_facts"] = (old_facts + new_facts)[-10:]  # 最多保留10条
    profile["emotional_hint"] = extracted.get("emotional_hint", profile.get("emotional_hint", ""))

    old_topics = profile.get("topics_discussed", [])
    if topic_id not in old_topics:
        old_topics.append(topic_id)
    profile["topics_discussed"] = old_topics[-10:]

    profile["last_topic"] = topic_id
    profile["total_sessions"] = profile.get("total_sessions", 0) + 1

    db.upsert_profile(user_id, profile)


def _round_data(topic: dict, round_num: int) -> dict:
    return topic["rounds"][round_num - 1]


@app.get("/api/topics")
def list_topics():
    return {"topics": get_topic_list(), "mock_mode": llm_client.is_mock_mode()}


@app.post("/api/start")
def start_session(req: StartRequest):
    topic = TOPICS.get(req.topic_id)
    if not topic:
        raise HTTPException(404, "话题不存在")

    # 加载用户画像，构建记忆上下文
    profile = db.get_profile(req.user_id) if req.user_id else {}
    user_context = _build_user_context(profile)

    session_id = str(uuid.uuid4())
    round1 = _round_data(topic, 1)
    reply = llm_client.generate_reply(
        topic_name=topic["topic_name"],
        current_round=1,
        total_rounds=topic["total_rounds"],
        key_points=round1["key_points"],
        reference_script=round1["ai_message"],
        chat_history=[],
        user_message="（对话开始）",
        user_context=user_context,
    )
    reply = guardrails.enforce_on_topic(reply, round1["key_points"], round1["ai_message"])

    finished = topic["total_rounds"] <= 1
    next_round = 1 if finished else 2
    history = [{"role": "assistant", "content": reply}]
    db.create_session(session_id, req.topic_id, next_round, history, finished)

    suggestions = TOPIC_SUGGESTIONS.get(req.topic_id, [])
    return {
        "session_id": session_id,
        "reply": reply,
        "round": 1,
        "total_rounds": topic["total_rounds"],
        "topic_name": topic["topic_name"],
        "finished": finished,
        "suggestions": _suggestion_list(suggestions),
        "returning_user": bool(profile.get("key_facts")),
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    session = db.get_session(req.session_id)
    if not session:
        raise HTTPException(404, "会话不存在，请先调用 /api/start")

    topic = TOPICS[session["topic_id"]]
    current_round = session["round"]
    round_info = _round_data(topic, current_round)

    # ── 第一道闸门：危机信号检测 ──
    # 优先级最高，命中后直接返回安全话术 + 求助热线，不推进话题
    if guardrails.detect_crisis(req.message):
        history = session["history"] + [
            {"role": "user", "content": req.message},
            {"role": "assistant", "content": guardrails.CRISIS_RESPONSE},
        ]
        # 危机干预时不推进轮次，留在当前轮等用户
        db.update_session(req.session_id, current_round, history, False)
        return {
            "reply": guardrails.CRISIS_RESPONSE,
            "round": current_round,
            "total_rounds": topic["total_rounds"],
            "topic_name": topic["topic_name"],
            "finished": False,
            "crisis": True,
        }

    # ── 第二道闸门：越权指令检测 ──
    if guardrails.detect_injection_attempt(req.message):
        reply = guardrails.REDIRECT_MESSAGE
    else:
        user_message = req.message
        if guardrails.detect_disengagement(user_message):
            user_message = guardrails.wrap_disengaged_message(user_message)

        # 加载用户画像，构建记忆上下文
        profile = db.get_profile(req.user_id) if req.user_id else {}
        user_context = _build_user_context(profile)

        # 情绪感知：检测用户情绪，调整 AI 回复风格
        emotion = guardrails.detect_emotion(req.message)

        reply = llm_client.generate_reply(
            topic_name=topic["topic_name"],
            current_round=current_round,
            total_rounds=topic["total_rounds"],
            key_points=round_info["key_points"],
            reference_script=round_info["ai_message"],
            chat_history=session["history"],
            user_message=user_message,
            user_context=user_context,
            emotion=emotion,
        )
        reply = guardrails.enforce_on_topic(reply, round_info["key_points"], round_info["ai_message"])

    # ── 深度参与检测：用户敞开心扉时多停一轮 ──
    # 每轮最多额外停一轮，不会无限循环
    stayed = _STAY_TRACKER.get(req.session_id)
    deep = guardrails.detect_deep_engagement(req.message)
    should_stay = (
        deep
        and current_round < topic["total_rounds"]
        and stayed != current_round
    )

    if should_stay:
        _STAY_TRACKER[req.session_id] = current_round
        reply += "\n\n（你能再多说一点吗？我真的很想听听你的想法。）"

    history = session["history"] + [
        {"role": "user", "content": req.message},
        {"role": "assistant", "content": reply},
    ]

    if should_stay:
        # 多停一轮，不推进
        next_round = current_round
        finished = False
    else:
        finished = current_round >= topic["total_rounds"]
        next_round = current_round if finished else current_round + 1

    db.update_session(req.session_id, next_round, history, finished)

    # ── 话题结束：生成总结 + 推荐下一个话题 + 提取用户记忆 ──
    summary = None
    suggestions = []
    if finished:
        summary = llm_client.generate_summary(
            topic_name=topic["topic_name"],
            total_rounds=topic["total_rounds"],
            core_message=topic.get("core_message", ""),
            chat_history=history,
        )
        suggestions = _suggestion_list(TOPIC_SUGGESTIONS.get(session["topic_id"], []))
        # 从对话中提取用户信息，用于下次对话时提供个性化体验
        _update_user_profile(req.user_id, session["topic_id"], history)

    return {
        "reply": reply,
        "round": current_round,
        "total_rounds": topic["total_rounds"],
        "topic_name": topic["topic_name"],
        "finished": finished,
        "summary": summary,
        "suggestions": suggestions,
    }


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest):
    """
    流式对话端点——AI 回复逐字输出，前端实现打字机效果。
    与 /api/chat 逻辑完全一致，只是返回方式不同。
    SSE 格式：data: {"token":"..."}  ... data: {"meta":{...}}  data: [DONE]
    """
    session = db.get_session(req.session_id)
    if not session:
        raise HTTPException(404, "会话不存在")

    topic = TOPICS[session["topic_id"]]
    current_round = session["round"]
    round_info = _round_data(topic, current_round)

    # ── 第一道闸门 ──
    if guardrails.detect_crisis(req.message):
        history = session["history"] + [
            {"role": "user", "content": req.message},
            {"role": "assistant", "content": guardrails.CRISIS_RESPONSE},
        ]
        db.update_session(req.session_id, current_round, history, False)

        async def crisis_stream():
            yield f"data: {_json.dumps({'token': guardrails.CRISIS_RESPONSE})}\n\n"
            yield f"data: {_json.dumps({'meta': {'round': current_round, 'total_rounds': topic['total_rounds'], 'topic_name': topic['topic_name'], 'finished': False, 'crisis': True, 'summary': None, 'suggestions': []}})}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(crisis_stream(), media_type="text/event-stream")

    # ── 第二道闸门 ──
    if guardrails.detect_injection_attempt(req.message):
        reply = guardrails.REDIRECT_MESSAGE
        history = session["history"] + [
            {"role": "user", "content": req.message},
            {"role": "assistant", "content": reply},
        ]
        finished = current_round >= topic["total_rounds"]
        next_round = current_round if finished else current_round + 1
        db.update_session(req.session_id, next_round, history, finished)

        async def injection_stream():
            for i in range(0, len(reply), 3):
                yield f"data: {_json.dumps({'token': reply[i:i+3]})}\n\n"
            yield f"data: {_json.dumps({'meta': {'round': current_round, 'total_rounds': topic['total_rounds'], 'topic_name': topic['topic_name'], 'finished': finished, 'summary': None, 'suggestions': []}})}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(injection_stream(), media_type="text/event-stream")

    # ── 正常流程 ──
    user_message = req.message
    if guardrails.detect_disengagement(user_message):
        user_message = guardrails.wrap_disengaged_message(user_message)

    profile = db.get_profile(req.user_id) if req.user_id else {}
    user_context = _build_user_context(profile)
    emotion = guardrails.detect_emotion(req.message)

    async def generate():
        full_reply = ""
        try:
            for chunk in llm_client.generate_reply_stream(
                topic_name=topic["topic_name"],
                current_round=current_round,
                total_rounds=topic["total_rounds"],
                key_points=round_info["key_points"],
                reference_script=round_info["ai_message"],
                chat_history=session["history"],
                user_message=user_message,
                user_context=user_context,
                emotion=emotion,
            ):
                full_reply += chunk
                yield f"data: {_json.dumps({'token': chunk})}\n\n"
        except Exception:
            full_reply = guardrails.enforce_on_topic(full_reply, round_info["key_points"], round_info["ai_message"])
            if full_reply != round_info["ai_message"]:
                yield f"data: {_json.dumps({'token': full_reply})}\n\n"

        # 输出侧校验
        reply = guardrails.enforce_on_topic(full_reply, round_info["key_points"], round_info["ai_message"])

        # 深度参与检测
        stayed = _STAY_TRACKER.get(req.session_id)
        deep = guardrails.detect_deep_engagement(req.message)
        should_stay = deep and current_round < topic["total_rounds"] and stayed != current_round
        if should_stay:
            _STAY_TRACKER[req.session_id] = current_round
            stay_msg = "\n\n（你能再多说一点吗？我真的很想听听你的想法。）"
            reply += stay_msg
            yield f"data: {_json.dumps({'token': stay_msg})}\n\n"

        history = session["history"] + [
            {"role": "user", "content": req.message},
            {"role": "assistant", "content": reply},
        ]
        if should_stay:
            next_round = current_round
            finished = False
        else:
            finished = current_round >= topic["total_rounds"]
            next_round = current_round if finished else current_round + 1

        db.update_session(req.session_id, next_round, history, finished)

        summary = None
        suggestions = []
        if finished:
            summary = llm_client.generate_summary(
                topic_name=topic["topic_name"],
                total_rounds=topic["total_rounds"],
                core_message=topic.get("core_message", ""),
                chat_history=history,
            )
            suggestions = _suggestion_list(TOPIC_SUGGESTIONS.get(session["topic_id"], []))
            _update_user_profile(req.user_id, session["topic_id"], history)

        yield f"data: {_json.dumps({'meta': {'round': current_round, 'total_rounds': topic['total_rounds'], 'topic_name': topic['topic_name'], 'finished': finished, 'summary': summary, 'suggestions': suggestions}})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/api/user/profile")
def get_user_profile(user_id: str = ""):
    """获取用户画像（用于前端展示"欢迎回来"等个性化信息）。"""
    if not user_id:
        return {"profile": {}, "is_new": True}
    profile = db.get_profile(user_id)
    return {
        "profile": profile,
        "is_new": not profile,
        "returning": bool(profile.get("key_facts")),
        "total_sessions": profile.get("total_sessions", 0),
    }


class GenerateTopicRequest(BaseModel):
    situation: str
    user_id: str = ""


@app.post("/api/generate-topic")
def generate_custom_topic(req: GenerateTopicRequest):
    """
    动态话题生成：用户描述困扰 → LLM 实时生成 5 轮深度话题 → 直接开启会话。
    这是比豆包更深度的核心护城河——豆包做不到结构化脚本引导。
    """
    if not req.situation or len(req.situation.strip()) < 5:
        raise HTTPException(400, "请多描述一点你现在的困扰，至少5个字以上")

    # 加载用户画像
    profile = db.get_profile(req.user_id) if req.user_id else {}
    user_context = _build_user_context(profile)
    facts_str = "；".join(profile.get("key_facts", [])[:5]) if profile.get("key_facts") else ""

    topic = topic_generator.get_or_generate(req.situation, facts_str)
    if not topic:
        raise HTTPException(500, "话题生成失败，请稍后重试")

    # 存入临时话题库
    tid = f"custom_{abs(hash(req.situation.strip())) % 100000:05d}"
    _CUSTOM_TOPICS[tid] = topic

    # 直接开启会话
    session_id = str(uuid.uuid4())
    round1 = topic["rounds"][0]
    reply = llm_client.generate_reply(
        topic_name=topic["topic_name"],
        current_round=1,
        total_rounds=topic["total_rounds"],
        key_points=round1.get("key_points", []),
        reference_script=round1.get("ai_message", ""),
        chat_history=[],
        user_message="（对话开始）",
        user_context=user_context,
    )
    reply = guardrails.enforce_on_topic(reply, round1.get("key_points", []), round1.get("ai_message", ""))

    finished = topic["total_rounds"] <= 1
    next_round = 1 if finished else 2
    history = [{"role": "assistant", "content": reply}]
    db.create_session(session_id, tid, next_round, history, finished)

    # 把临时话题注入 TOPICS 供后续 chat 使用
    TOPICS[tid] = topic

    return {
        "session_id": session_id,
        "reply": reply,
        "round": 1,
        "total_rounds": topic["total_rounds"],
        "topic_name": topic["topic_name"],
        "finished": finished,
        "suggestions": [],
        "returning_user": bool(profile.get("key_facts")),
        "generated": True,
        "topic_id": tid,
    }


# ── 家长端看板 ──
@app.get("/api/parent/dashboard")
def parent_dashboard(user_id: str = ""):
    """
    家长看板：不暴露对话内容（隐私优先），只展示统计信息。
    """
    if not user_id:
        return {"error": "请提供 user_id"}

    profile = db.get_profile(user_id)
    topics = profile.get("topics_discussed", [])
    # 统计各话题名称
    topic_names = []
    for tid in topics:
        t = TOPICS.get(tid) or _CUSTOM_TOPICS.get(tid)
        topic_names.append(t["topic_name"] if t else tid)

    return {
        "total_sessions": profile.get("total_sessions", 0),
        "topics_explored": len(topics),
        "recent_topics": topic_names[-5:],
        "emotional_hint": profile.get("emotional_hint", ""),
        "last_active": profile.get("last_topic", ""),
    }


@app.post("/api/admin/moderate")
def moderate_content_endpoint(req: ModerateRequest):
    """
    内容安全审核接口：不是给最终用户（青少年）用的，是给开发/内容运营在
    把新素材写进 topics.py 之前先过一道审核用的。等价于 CLI 版的
    validate_topics.py，只是可以对着还没落库的一段文字直接测。
    """
    return content_moderation.moderate_text(req.text)
