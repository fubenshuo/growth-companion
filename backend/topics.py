TOPICS = {
    "zhang_xue_ji_che": {
        "topic_name": "张雪机车——低谷中逆袭",
        "total_rounds": 5,
        "core_message": "无论多难，只要热爱就别放弃",
        "tags": ["励志", "成长", "低谷"],
        "rounds": [
            {
                "round": 1,
                "trigger": "开场引入",
                "ai_message": "你听说过张雪的故事吗？他从一个普通工人，到做出中国自己的机车，中间经历了太多……",
                "expected_user_response": "引导用户表达初印象",
                "key_points": ["出身平凡", "热爱机车"],
            },
            {
                "round": 2,
                "trigger": "低谷期",
                "ai_message": "最难的时候，他差点放弃。但他爸说了一句话：'你也没有退路了。'这句话改变了他……",
                "expected_user_response": "引导用户谈自己的低谷经历",
                "key_points": ["没有退路", "坚持"],
            },
            {
                "round": 3,
                "trigger": "[TODO：转折点]",
                "ai_message": "[TODO：请替换为已核实的真实素材——建议围绕'转折点/关键决定'展开]",
                "expected_user_response": "[TODO：本轮想引导用户表达什么]",
                "key_points": ["[TODO]"],
            },
            {
                "round": 4,
                "trigger": "[TODO：突破/结果]",
                "ai_message": "[TODO：请替换为已核实的真实素材——建议围绕'做出成果后的变化'展开]",
                "expected_user_response": "[TODO]",
                "key_points": ["[TODO]"],
            },
            {
                "round": 5,
                "trigger": "[TODO：升华/收尾]",
                "ai_message": "[TODO：请替换为已核实的真实素材——收束到 core_message，并给用户留一个开放式提问]",
                "expected_user_response": "[TODO]",
                "key_points": ["[TODO]"],
            },
        ],
    },
    "jian_chi_re_ai": {
        "topic_name": "示例话题：一个小面包师的坚持",
        "total_rounds": 5,
        "core_message": "热爱这件事本身，比别人怎么看更重要",
        "tags": ["示例", "热爱", "坚持"],
        "rounds": [
            {
                "round": 1,
                "trigger": "开场引入",
                "ai_message": "跟你说个我一直很喜欢的小故事——有个叫阿远的面包师，一开始做的面包没人买，但他坚持了三年。你猜后来怎么了？",
                "expected_user_response": "引导用户猜测/表达兴趣",
                "key_points": ["起步很难", "没人看好"],
            },
            {
                "round": 2,
                "trigger": "低谷/质疑",
                "ai_message": "三年里他被说过'不务正业'，家里人也劝他换个工作。他自己心里也慌过，但每天早上五点还是照样起来揉面。",
                "expected_user_response": "引导用户谈自己被质疑/坚持的经历",
                "key_points": ["被质疑", "自我怀疑但没停"],
            },
            {
                "round": 3,
                "trigger": "转折点",
                "ai_message": "转折是一个很小的瞬间——一个常客说，'你家面包是我这一天里最踏实的部分。'他说那一刻突然觉得，做这件事本身就值了。",
                "expected_user_response": "引导用户思考'什么时候觉得值了'",
                "key_points": ["小瞬间带来的意义感", "外部认可不是唯一目的"],
            },
            {
                "round": 4,
                "trigger": "结果/变化",
                "ai_message": "现在他的面包店成了社区里大家都认识的地方，但他说最开心的不是生意好，是他还是喜欢每天五点闻到面包出炉的味道。",
                "expected_user_response": "引导用户表达对'长期坚持一件小事'的看法",
                "key_points": ["结果是水到渠成", "初心没变"],
            },
            {
                "round": 5,
                "trigger": "升华/收尾",
                "ai_message": "所以你看，坚持有时候不是为了证明给谁看，是因为这件事本身就值得。你有没有什么事，是别人不看好但你还挺想坚持的？",
                "expected_user_response": "开放式提问，引导用户主动分享",
                "key_points": ["回到 core_message", "开放式提问收尾"],
            },
        ],
    },
}


def get_topic_list():
    return [
        {"id": tid, "name": t["topic_name"], "total_rounds": t["total_rounds"], "tags": t["tags"]}
        for tid, t in TOPICS.items()
    ]
