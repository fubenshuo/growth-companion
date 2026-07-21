"""
话题内容安全审核脚本。

在把新的话题/轮次内容正式写进 topics.py 之前，先跑一遍这个脚本做基础过滤：

    python validate_topics.py

会扫描 TOPICS 里所有 ai_message 字段，自动跳过还没填的 [TODO] 占位内容，
输出每一轮命中的关键词规则、以及（配置了 API key 的情况下）语义审核结果。
"""
from content_moderation import moderate_text
from topics import TOPICS


def main() -> None:
    problems = 0
    checked = 0
    for topic_id, topic in TOPICS.items():
        for round_info in topic["rounds"]:
            text = round_info["ai_message"]
            if text.strip().startswith("[TODO"):
                continue  # 占位内容不审核，等填了真实素材再跑
            checked += 1
            label = f"{topic_id} 第{round_info['round']}轮"
            result = moderate_text(text)
            if not result["passed"] and result["keyword_hits"]:
                problems += 1
                print(f"❌ {label}：命中违禁关键词 {result['keyword_hits']}")
            elif not result["passed"] and result["llm_flag"]:
                problems += 1
                print(f"⚠️  {label}：语义审核提示——{result['llm_flag']}")
            else:
                print(f"✅ {label}：通过")

    print()
    if checked == 0:
        print("没有可审核的内容（都还是 [TODO] 占位）")
    elif problems:
        print(f"共审核 {checked} 轮，发现 {problems} 处需要处理")
    else:
        print(f"共审核 {checked} 轮，全部通过基础审核")


if __name__ == "__main__":
    main()
