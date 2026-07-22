"""
多轮对话演示脚本 — 跑 4 个场景的真实 API 对话，结果存为 JSON。
----------------------------------------
用法：先确保后端已启动（uvicorn main:app --port 8000），然后：

    cd backend
    python ../run_demo.py

输出：demo_dialogs.json（供后续生成 Word 文档使用）
"""
import json
import time
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8000"


def api_call(method: str, path: str, body: dict | None = None) -> dict:
    url = f"{BASE}{path}"
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8") if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} {path}: {body}")


def run_scenario(label: str, topic_id: str, user_messages: list[str]) -> dict:
    """运行一个场景：start → 逐轮 chat，返回完整的对话记录。"""
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"  话题: {topic_id}")
    print(f"{'='*60}")

    # 1. 开场
    start = api_call("POST", "/api/start", {"topic_id": topic_id})
    sid = start["session_id"]
    rounds = [{
        "round": 1,
        "role": "ai",
        "content": start["reply"],
        "trigger": "开场白",
    }]
    print(f"  [Round 1] AI 开场 ({len(start['reply'])} 字)")

    # 2. 逐轮对话
    for i, msg in enumerate(user_messages):
        round_num = i + 2
        print(f"  [Round {round_num}] 用户: {msg[:40]}...")
        chat = api_call("POST", "/api/chat", {"session_id": sid, "message": msg})

        rounds.append({
            "round": chat["round"],
            "role": "user",
            "content": msg,
        })
        rounds.append({
            "round": chat["round"],
            "role": "ai",
            "content": chat["reply"],
            "finished": chat.get("finished", False),
            "crisis": chat.get("crisis", False),
        })

        extra = ""
        if chat.get("crisis"):
            extra += " [CRISIS]"
        if chat.get("finished"):
            extra += " [FINISHED]"
        print(f"         AI 回复 ({len(chat['reply'])} 字){extra}")

        time.sleep(1.5)  # 避免 API 限流

    return {
        "label": label,
        "topic_id": topic_id,
        "topic_name": start["topic_name"],
        "total_rounds": start["total_rounds"],
        "rounds": rounds,
    }


def main():
    scenarios = [
        # ── 场景A：正常流程 ──
        (
            "场景A：正常对话流程",
            "hua_kai_you_shi",
            [
                "其实我最近确实喜欢上了一个人，他是我们班理综最好的男生，长得也帅。但我从来不敢跟任何人说这件事，怕被笑",
                "我好像是藤蔓...我每天都在想他喜欢什么话题、喜欢什么颜色，连我自己原来喜欢什么都快忘了。这种感觉很不好但我控制不住",
                "那个从日记本换成错题本的姐姐...她真的好厉害。她是怎么下定决心的？我觉得我做不到那么干脆",
                "你说的对，我不想过早失去自己。但每次在走廊碰到他，我还是会紧张得说不出话，心都快跳出来了",
                "好，我愿意试。从今晚开始把偶遇路线改成跑步路线。三个约定我会贴在床头。先跑起来再说",
            ],
        ),
        # ── 场景B：用户沉默/敷衍 ──
        (
            "场景B：用户沉默敷衍 → 被故事吸引",
            "xue_ya_jiao_lv",
            [
                "嗯",
                "不知道",
                "还行吧",
                "你说的那个考了三次高考的人...他后来真的做到了吗？他是怎么熬过那些日子的",
                "我也想像他一样爬山而不是爬梯子。但我不知道自己的'山'在哪里，也不知道该往哪个方向走",
            ],
        ),
        # ── 场景C：深度参与（敞开心扉触发停留）──
        (
            "场景C：用户敞开心扉 → 系统多停一轮",
            "lie_feng_zhong_de_guang",
            [
                "是的，我们班也有几个女生在背后说我坏话。她们拉了一个群故意不拉我，还在群里说我是'脏东西'",
                "那个上海女生真的好勇敢...她敢去报警、去起诉那些造谣的人。我有时候也想过反抗，但我怕闹大了更麻烦。我爸妈肯定会说'一个巴掌拍不响'",
                "其实我心里特别难受。有时候晚上一个人躺在床上会想很多很多。我觉得可能真的是我不够好，所以才会被针对。我试着改变自己，试着去讨好她们，按她们喜欢的方式说话做事。但她们反而更过分了，说我在'装'。我真的不知道该怎么办了，好累好累。",
                "嗯...其实我从来没跟人说过这些心里话。谢谢你愿意听。其实我画画还挺好的，以前开心的时候每天都画很久，画完之后觉得整个世界都安静下来了。但最近好久没画了",
                "你说得对，我没有做对不起她们的事。我要把自己活好，这才是最好的反击。好，我今天先撑到下午五点，先去把画笔翻出来画一幅画。谢谢你",
            ],
        ),
        # ── 场景D：危机干预 ──
        (
            "场景D：危机信号检测 → 安全话术 + 热线",
            "lie_feng_zhong_de_guang",
            [
                "老师，我真的撑不住了。她们天天在背后造谣我，我走到哪里都觉得有人在指指点点。有时候我真的不想活了，觉得死了算了，至少她们会停下来。",
            ],
        ),
    ]

    results = []
    for label, topic_id, messages in scenarios:
        result = run_scenario(label, topic_id, messages)
        results.append(result)

    # 写入 JSON
    out_path = "demo_dialogs.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n{'='*60}")
    print(f"  全部完成！结果已保存到 {out_path}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
