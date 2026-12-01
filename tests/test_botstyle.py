# -*- coding: utf-8 -*-
"""按说话习惯认机器人（2026-12-01）：天天八股/旁白那种也算。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amo_core.botstyle import looks_like_bot, score_texts  # noqa: E402

#: 小澜那种口吻（真机日志里摘的）
BOT_LIKE = [
    "（趴在沙发上晃着尾巴尖，把下巴搁在抱枕上戳手机屏幕）哼，谁让你平时老爱使坏招惹我",
    "（头顶呆毛警惕地竖起来，尾巴尖在身后的地毯上轻甩了一下）喂！你这一口气艾特几个呢",
    "（把尾巴往沙发上一摊，长长叹一口气，指尖慢吞吞戳屏幕）行吧行吧，你调，我等。",
    "（尾巴啪地拍了一下沙发，眼睛当即睁圆了，语气顿时拉高）沈？什么沈？",
    "（尾巴尖在沙发上不安地拍了两下，眉头一下皱起来）喂，怎么突然说要疯了？",
    "（眯着眼睛把脑袋往你手心里蹭，发尾半掩的脸颊蹭得发烫）唔……这边，多用点力气嘛。",
    "本小姐才不是这个意思，你少往自己脸上贴金。",
    "（指尖在手机上敲得飞快）我这边正帮你理着名单呢，别催。",
    "（把下巴垫在抱枕上）先说好，等会儿你要自己收拾。",
    "本小姐记着呢，回头一件一件跟你算。",
    "（尾巴尖轻轻勾了一下沙发边缘）行，那就这么定了。",
    "（伸了个懒腰，把手机举到眼前）你说什么？再说一遍。",
]

#: 这个群里真人的原话（真的懈 / 追 / 小叽 / 墨辞烟）
HUMAN_LIKE = [
    "晚上有夜班",
    "我们那边的饭太油了",
    "我去，你这也是吃上好的了",
    "66666",
    "不行不行，我怕封号",
    "芝士bot？",
    "群里这么多鱼",
    "我算求你了，别搬石了",
    "崩了",
    "解决了，星缀插件冲突了",
    "网上偷的，你要吗",
    "一群鱼鱼",
    "什么视频？",
    "这绷带咋绷啊",
    "神啥呀",
]


def test_roleplay_bot_is_detected():
    info = looks_like_bot(BOT_LIKE)
    assert info["ok"]
    assert info["bot"], info
    assert info["score"] >= 0.30


def test_humans_are_not_flagged():
    info = looks_like_bot(HUMAN_LIKE)
    assert info["ok"]
    assert not info["bot"], info
    assert info["score"] < 0.30


def test_too_few_samples_never_flags():
    info = score_texts(BOT_LIKE[:5])
    assert not info["ok"]
    assert not info["bot"]


def test_placeholders_are_ignored():
    # [图片] 这种事件占位符既不算旁白也不算口癖，样本不够就不判
    info = score_texts(["[图片]"] * 30)
    assert not info["ok"]
