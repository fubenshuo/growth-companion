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

    # 防跑题第一步（输入侧）：命中越权指令模式就不调用大模型，直接用固定话术带回主线
    if guardrails.detect_injection_attempt(req.message):
        reply = guardrails.REDIRECT_MESSAGE
    else:
        reply = llm_client.generate_reply(
            topic_name=topic["topic_name"],
            current_round=current_round,
            total_rounds=topic["total_rounds"],
            key_points=round_info["key_points"],
            reference_script=round_info["ai_message"],
            chat_history=session["history"],
            user_message=req.message,
        )
        # 防跑题第二步（输出侧）：回复异常就回退到本轮参考台词
        reply = guardrails.enforce_on_topic(reply, round_info["key_points"], round_info["ai_message"])

    history = session["history"] + [
        {"role": "user", "content": req.message},
        {"role": "assistant", "content": reply},
    ]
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
