import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import content_moderation
import db
import guardrails
import llm_client
from topics import TOPICS, get_topic_list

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


class StartRequest(BaseModel):
    topic_id: str


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ModerateRequest(BaseModel):
    text: str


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
    )
    reply = guardrails.enforce_on_topic(reply, round1["key_points"], round1["ai_message"])

    finished = topic["total_rounds"] <= 1
    next_round = 1 if finished else 2
    history = [{"role": "assistant", "content": reply}]
    db.create_session(session_id, req.topic_id, next_round, history, finished)

    return {
        "session_id": session_id,
        "reply": reply,
        "round": 1,
        "total_rounds": topic["total_rounds"],
        "topic_name": topic["topic_name"],
        "finished": finished,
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

        reply = llm_client.generate_reply(
            topic_name=topic["topic_name"],
            current_round=current_round,
            total_rounds=topic["total_rounds"],
            key_points=round_info["key_points"],
            reference_script=round_info["ai_message"],
            chat_history=session["history"],
            user_message=user_message,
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

    return {
        "reply": reply,
        "round": current_round,
        "total_rounds": topic["total_rounds"],
        "topic_name": topic["topic_name"],
        "finished": finished,
    }


@app.post("/api/admin/moderate")
def moderate_content_endpoint(req: ModerateRequest):
    """
    内容安全审核接口：不是给最终用户（青少年）用的，是给开发/内容运营在
    把新素材写进 topics.py 之前先过一道审核用的。等价于 CLI 版的
    validate_topics.py，只是可以对着还没落库的一段文字直接测。
    """
    return content_moderation.moderate_text(req.text)
