#!/usr/bin/env python3
"""
audit_ln.py - Zero-dependency Light Novel Anti-AI & Pacing Auditor

CLI contract:
    python3 scripts/audit_ln.py <file_path> [--json] [--strict]

Exit codes:
    0 - Audit succeeded (and passed strict gate when --strict is enabled)
    1 - Failed --strict gate (score < 80, any Tier-1 redline hit, or empty text)
    2 - CLI / file I/O error
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Issue:
    priority: str       # P0, P1, P2, P3
    severity: str       # critical, high, medium, low
    dimension: str      # tier1_cliches, tier2_crutch_actions, ai_structures, summary_endings, pacing_and_layout, input
    rule_id: str
    line: int           # 1-based line number in original file (0 = document-level)
    match: str
    message: str
    suggestion: str
    snippet: str = ""


@dataclass
class Paragraph:
    line: int           # 1-based start line in original file
    text: str
    is_before_break: bool = False


# ---------------------------------------------------------------------------
# Rule definitions
# ---------------------------------------------------------------------------

# Tier-1: Zero-tolerance AI clichés & cringe translationese redlines.
# Tuple: (rule_id, category, regex_pattern, suggestion)
TIER1_RULES: Sequence[Tuple[str, str, str, str]] = (
    (
        "t1_air_freeze",
        "氛围冻结尸词",
        r"空气(?:(?:似乎|仿佛|好像|瞬间|骤然|顿时|在这一刻|在这一瞬间|在这一瞬|在这一秒|就此|都|彻底|像是|宛如|几乎|一下子){1,5})凝固",
        "删掉「空气凝固」，改写一个突然被放大的微声（挂钟秒针、空调外机、易拉罐轻响）或动作停顿。",
    ),
    (
        "t1_time_freeze",
        "时间静止尸词",
        r"(?:(?:仿佛|似乎|好像)?(?:整个世界的)?时间(?:(?:似乎|仿佛|好像|瞬间|骤然|在这一刻|在这一瞬间|在这一瞬|在这一秒|就此|都|彻底|像是|几乎){1,5})静止|仿佛(?:整个世界的)?时间(?:(?:在这一刻|在这一瞬间|在这一瞬|在这一秒|都|彻底){0,4})静止)",
        "删掉「时间静止」，改用具体的感官瞬间或滞后半拍的反应动作。",
    ),
    (
        "t1_dead_silence",
        "死寂氛围尸词",
        r"(?:四周|周遭|空气中|房间里|走廊里)(?:瞬间|骤然|仿佛)?(?:陷入了?死一般[的]?寂静|弥漫着(?:一股|一种)?(?:微妙|诡异|尴尬|压抑|剑拔弩张|难以言喻)的(?:气息|氛围|气氛))",
        "删掉「死寂/弥漫微妙气氛」，用具体的环境杂音或人物僵住的小动作表现冷场。",
    ),
    (
        "t1_mouth_arc",
        "嘴角弧度尸词",
        r"嘴角(?:微微|轻轻|缓缓|悄然|不由得?|不由自主地?)?(?:勾起|扬起|浮现|扯出)(?:了)?(?:一抹|一丝)(?:不易察觉的|似笑非笑的|冷冽的|玩味的|苦涩的|淡淡的)?(?:弧度|笑意|微笑|冷笑|苦笑)?",
        "删除「嘴角勾起一抹……」，改写人物眼神、手部小动作或直接让台词自带调侃/冷感。",
    ),
    (
        "t1_imperceptible_arc",
        "微表情八股",
        r"不易察觉的(?:弧度|笑意|微笑|冷笑|苦笑|神色|情绪|波动)",
        "删掉「不易察觉的……」，镜头不要死盯微表情，改用视线挪开、停顿或小道具动作。",
    ),
    (
        "t1_half_smile",
        "似笑非笑八股",
        r"似笑非笑的(?:弧度|神情|表情|笑容)",
        "改写更具体的神态或台词反讽，避免万能「似笑非笑」。",
    ),
    (
        "t1_eye_flash",
        "眼底闪过尸词",
        r"(?:眼底|眼中|眸底|眸中|眼神中|眉宇间)(?:悄然|瞬间|骤然|不由得?)?(?:闪过|掠过|划过|浮现|泛起)(?:了)?(?:一丝|一抹)(?:不易察觉的|复杂的|难以言喻的)?(?:神色|情绪|光芒|异色|寒芒|冷意|温柔|失落|愧疚)?",
        "删除「眼底闪过一丝……」，不靠眼科特写交代情绪，改由下一句台词的口吻或动作转折体现。",
    ),
    (
        "t1_complex_emotion_look",
        "复杂神色尸词",
        r"(?:复杂|难以言喻|无法言喻|说不清道不明)的(?:神色|情绪|光芒|目光|眼神|心情|感觉|悸动|滋味|紧张感|失落感|压迫感|委屈|愤怒|悲伤|喜悦|感动)",
        "「复杂/难以言喻」等于没写。明确角色此刻具体在纠结哪两件事，并用具体动作呈现。",
    ),
    (
        "t1_obsidian_eyes",
        "眼眸比喻八股",
        r"(?:深邃|幽深|锐利)(?:得)?(?:如同|仿佛|宛如|似)(?:黑曜石|深渊|寒潭|星辰|漩涡)",
        "删掉网文/AI套话眼眸比喻，直接写目光落在哪里、给人什么具体压迫感。",
    ),
    (
        "t1_emotion_surge",
        "抽象情绪涌现尸词",
        r"(?:一股(?:莫名|奇异|温暖|冰冷|酸涩|陌生|强烈|难以言喻|无法形容)的(?:情绪|感觉|暖流|寒意|失落|悲伤|愤怒|悸动|冲动)(?:涌上心头|油然而生|袭上心头|在心底蔓延|席卷全身)?|(?:心头|心中|心底)(?:猛地|骤然|不由得?|不禁)?(?:涌起一阵|泛起一阵|五味杂陈|百感交集)|(?:莫名|复杂)的情绪涌上心头)",
        "禁止情绪标签直接「涌上心头」。改为生理错位感、偏狭内心吐槽或手部小动作。",
    ),
    (
        "t1_voice_hint",
        "声音修饰尸词",
        r"(?:声音|语气|话语)(?:里|中)?(?:带着|透着|夹杂着|流露出)(?:一丝|一抹|几分)",
        "删掉「声音里带着一丝……」，让台词本身的用词、停顿和标点直接带出语气。",
    ),
    (
        "t1_magnetic_voice",
        "音色模板尸词",
        r"(?:低沉|冰冷|轻柔|沙哑)而(?:富有磁性|危险|坚定|温柔)的声音",
        "删掉「低沉而富有磁性」类套话，直接裸写台词或用说话节奏体现声纹。",
    ),
    (
        "t1_gears_of_fate",
        "命运齿轮尸词",
        r"命运的齿轮[^。！？\n]{0,24}(?:转动|咬合|启动)",
        "严禁「命运的齿轮」式预告升华，改用具体的新事件、短信、打断或反差细节作钩子。",
    ),
    (
        "t1_wanru_yiban",
        "宛如一般重复腔",
        r"宛如[^。！？，,\n]{1,16}(?:一般|似的)",
        "「宛如……一般」语义冗余且书面AI味极重，改为直白短比喻或直接写实体动作。",
    ),
    (
        "t1_passive_suo",
        "欧化被动冗余",
        r"被[^。！？，,\n]{1,14}所(?:笼罩|包裹|吞噬|占据|填满|驱使|支配|震撼|感染)",
        "删除「被……所……」欧化被动结构，改为主动语态与具体感官描写。",
    ),
    (
        "t1_en_dub_cliche",
        "欧化美剧机翻腔",
        r"(?:(?:哦|噢)[，,、\s]*(?:我的天|老天爷|见鬼|放松点)|我发誓我不是在开玩笑|看在(?:老天|上帝)的份上|听着[，,]伙计)",
        "清除美剧配音机翻腔，还原成自然当代中文口语（如「你认真的？」「行吧」「别闹了」）。",
    ),
    (
        "t1_raw_anime_cringe",
        "劣质二次元机翻腔",
        r"(?:呀咧呀咧|纳尼[？?!！]|八嘎|卡哇伊内|真是拿你没办法呢|你这家伙(?:居然|竟然)敢)",
        "清除尴尬生肉翻译腔，保留日轻节奏与吐槽内核，使用自然中文口语重写。",
    ),
    (
        "t1_therapist_dialogue",
        "心理咨询师/客服腔",
        r"(?:我(?:完全)?理解你的(?:感受|心情|焦虑|担忧|想法)[，,。]?(?:但|不过|可是)|让我们冷静下来(?:好好)?(?:沟通|谈谈|面对)|我们冷静一下[，,]好好把误会说开)",
        "删除AI客服/心理咨询师式理性劝导，换成嘴硬、打断、答非所问或保留摩擦的活人台词。",
    ),
)

# Tier-2: High-frequency micro-actions / speech crutches.
# Tuple: (family_id, label, regex_pattern, base_allowed_per_1200_chars, suggestion)
TIER2_FAMILIES: Sequence[Tuple[str, str, str, float, str]] = (
    (
        "t2_deep_breath",
        "深吸一口气",
        r"深(?:深)?(?:吸|呼)(?:了)?一口气",
        1.0,
        "减少「深吸一口气」，改用具体道具动作（拧瓶盖、合上本子、拉椅子）过渡。",
    ),
    (
        "t2_eyebrow",
        "挑眉/皱眉",
        r"(?:挑|扬|皱|蹙|拧)(?:(?:了|起|着)(?:一)?(?:下|挑|扬|皱|蹙)?)?眉(?:头)?",
        1.0,
        "避免全员靠眉毛演戏，改写贴合人设的动作或直接给出反应台词。",
    ),
    (
        "t2_sigh",
        "叹气",
        r"(?:轻轻|微微|无奈地?|长长地?)?叹(?:了)?一口气|轻叹(?:一声|道)",
        1.0,
        "降低「叹气」频次，用短促吐槽、翻白眼或无声停顿替代。",
    ),
    (
        "t2_freeze_moment",
        "愣了一下",
        r"(?:微微)?(?:愣|怔|呆)(?:了)?(?:一下|一瞬|一秒|一愣|在原地)",
        1.0,
        "删除多余「愣了一下」，改用滞后半拍的反应句（「……啊？」）或手头动作卡壳。",
    ),
    (
        "t2_mouth_twitch",
        "嘴角微动",
        r"嘴角(?:微微|轻轻|不由得?)?(?:抽|扬|勾|弯|扯|翘|上扬|浮现)",
        1.0,
        "减少镜头反复特写嘴角，改换视线、手部动作或直接进台词。",
    ),
    (
        "t2_slight_smile",
        "微微一笑/轻笑",
        r"微微(?:一)?笑|轻笑(?:了)?一声|勾唇一笑|浅笑(?:着|道|了笑)",
        1.0,
        "避免全员优雅微笑，区分嗤笑、憋笑、敷衍笑或删掉笑容标签直接写话。",
    ),
    (
        "t2_slow_flat_speak",
        "缓缓/淡淡动作",
        r"缓缓(?:开口|说道|道|抬起|转过|闭上|走向|吐出|起身|摇头|点头)|淡淡地?(?:说道|道|说|开口|笑了笑|回道|看了|瞥了)",
        1.0,
        "删掉「缓缓开口/淡淡地说」类装酷标签，直接裸写台词或用动作锚点代替。",
    ),
    (
        "t2_subconscious",
        "下意识地",
        r"下意识地?",
        1.0,
        "删掉「下意识地」，直接描写动作本身更有临场感。",
    ),
    (
        "t2_stock_body",
        "八股生理反应",
        r"(?:心跳|心脏)(?:猛地|骤然|瞬间)?(?:漏了一拍|加速|狂跳)|(?:攥|握)紧(?:了)?拳头|瞳孔(?:骤然|猛然|瞬间)?(?:一缩|地震|猛缩)|呼吸(?:猛地|不由自主地?)?一滞|喉结(?:微微)?滚动|掌心(?:渗出|冒出)(?:一丝)?冷汗|指甲(?:深深)?嵌进掌心",
        1.0,
        "避免「心跳漏拍/攥紧拳头/瞳孔一缩/呼吸一滞」八股紧张模板，改写生活失手细节或感官错位。",
    ),
    (
        "t2_nod_shake",
        "机械点头/摇头",
        r"(?:微微|轻轻|缓缓)?(?:点了点头|摇了摇头)",
        2.0,
        "减少机械点头摇头，用简短回应台词或手头动作交代态度。",
    ),
)

# Tier-3: AI syntactic structures & discourse connectors
# Essay-only markers: almost never belong in light novel narration.
ESSAY_MARKERS: Sequence[Tuple[str, str, str]] = (
    ("t3_zongshang", r"综上所述|总而言之", "汇报总结腔，在小说正文中必须删除。"),
    ("t3_zhideyiti", r"值得一提的是|不可否认(?:的是)?", "论文/评论腔，直接写事实或角色主观吐槽。"),
    ("t3_guigenjiedi", r"归根结底|换句话说|显而易见", "议论文过渡词，删掉后改为直接短句。"),
    ("t3_yucitongshi", r"与此同时", "公文/解说式平行切换，改用具体场景声画切镜。"),
    ("t3_gengzhongyao", r"更重要的是|不仅如此", "报告递进连接词，删去后用具体反差推进。"),
)

# Structural frames: acceptable very sparingly in dialogue/specific context, AI-ish when dense.
STRUCTURAL_FRAMES: Sequence[Tuple[str, str, str, str]] = (
    (
        "t3_not_but",
        "不是……而是……",
        r"(?:不是|并非)[^。！？\n]{1,24}[，,、]?(?:而是)",
        "排查是否为抽象对称套话；若无真实事实纠错或嘴硬辩白，请改为直白陈述。",
    ),
    (
        "t3_notonly_butalso",
        "不仅……更/而且……",
        r"(?:不仅|不但)[^。！？\n]{1,24}[，,、]?(?:更|而且)",
        "拆掉公文式递进对称结构，改为两句长短错落的直陈或吐槽。",
    ),
    (
        "t3_like_yiban",
        "仿佛/如同……一般/似的",
        r"(?:仿佛|犹如|如同)[^。！？，,\n]{1,18}(?:一般|似的)",
        "精简书面比喻尾缀「一般/似的」，改用干脆的「像……」或直接写动作。",
    ),
    (
        "t3_wanru",
        "宛如",
        r"宛如",
        "「宛如」书面腔较重，日轻口语化叙事建议替换为「像」「活像」或直接具象描写。",
    ),
    (
        "t3_shuodaodi",
        "说到底/某种意义上",
        r"说到底|某种(?:意义|程度)上|事实上|恰恰相反",
        "删掉理性分析口头禅，直接用角色主观判断表达。",
    ),
    (
        "t3_bureaucratic_verb",
        "万能动词/官僚结构",
        r"进行(?![到得着中曲过下])(?:了)?(?:一番|一次)?[^，。！？\n]{0,6}(?:分析|讨论|沟通|交流|思考|观察|调查|研究|检查|评估|判断|处理|调整|安排|尝试|探索|反省|反思|梳理|总结|对比|比较|解释|说明|确认|规划|部署|协作|配合|品鉴|审视|对话|交谈|互动|训练|练习|测试|实验|排查|核对|核查|谈判|博弈)|存在着",
        "消除「进行+动词」「存在着」书面官腔，直接还原为单动词（如「观察」「有」）。",
    ),
)

# Transition connectors (monitored by density so 1 natural use isn't over-penalized)
CONNECTOR_PATTERN = re.compile(r"(?:然而|因此|此外)")

# Triadic parallelism patterns inside a single paragraph
TRIADIC_PATTERNS: Sequence[Tuple[str, str]] = (
    ("t3_triad_jiyougeng", r"既[^。！？\n]{1,18}[，,、]?又[^。！？\n]{1,18}[，,、]?(?:更|还|也)"),
    ("t3_triad_wulun", r"(?:无论|不管)[^。！？\n]{1,16}[，,、]?还是[^。！？\n]{1,16}[，,、]?(?:亦或|抑或|或是|还是)"),
    ("t3_triad_first_second", r"首先[^。！？\n]{1,24}其次[^。！？\n]{1,24}(?:最后|再次)"),
)

# Dimension 4: Forced summary / elevation ending patterns
SUMMARY_ENDING_RULES: Sequence[Tuple[str, str, str]] = (
    (
        "sum_maybe_this_is",
        r"(?:也许|或许|大概)[，,]?(?:这|那|青春|成长|人生|生活|命运|爱|爱情|喜欢|羁绊|温柔|友情|相遇|离别|长大|幸福|孤独|遗憾)(?:就|才)是|(?:也许|或许|大概)[，,]?[\u4e00-\u9fff]{1,6}(?:就|才)是(?:这样|如此|一种|一场|所谓)|这(?:或许|也许)正是",
        "砍尾刀：删掉「也许这就是 / 也许青春就是……」式总结金句，把余韵留给读者。",
    ),
    (
        "sum_suddenly_realize",
        r"(?:突然|忽然|猛然|终于|渐渐|此刻)(?:意识到|明白|懂了|领悟到)",
        "砍尾刀：段尾/章尾不要急着替角色总结「明白了什么」，改落在一个具象动作或新悬念上。",
    ),
    (
        "sum_at_this_moment",
        r"[这那](?:一刻|一瞬间|一秒)[，,]?(?:他|她|我|我们|他们)[^。！？\n]{0,20}(?:明白|意识|懂|决定|感到|觉得|知道|无需多言|体会|领悟|发觉)",
        "砍尾刀：删掉「这/那一刻，我明白/觉得……」的旁白说教收尾。",
    ),
    (
        "sum_from_now_on",
        r"(?:从此|从那一刻起|从这一刻起|自那以后)[，,]?(?:一切|生活|命运|他们|我们)",
        "砍尾刀：不要用全知视角预告未来变化，收在当下场景的实体细节。",
    ),
    (
        "sum_new_journey",
        r"(?:新的|全新的|真正的|这一天的|新的一天|今天的|属于[^。！？\n]{1,8}的)(?:全新|校园|美好|精彩|未知)?(?:故事|旅程|篇章|冒险|生活|青春|日常)[^。！？\n]{0,14}(?:才刚刚开始|即将开始|正式开始|就这样(?:正式|悄然)?开始|拉开了?帷幕|悄然展开|就此展开)",
        "砍尾刀：严禁「故事拉开帷幕/就这样正式开始」式廉价总结预告，改用具体反转或突发事件收章。",
    ),
    (
        "sum_full_stop",
        r"(?:画上了|划上了)(?:一个)?(?:圆满的)?句号",
        "砍尾刀：删掉「画上了句号」类小学生作文结语。",
    ),
    (
        "sum_no_matter_future",
        r"(?:无论|不管)(?:未来|前路|明天|今后)[^。！？\n]{0,20}(?:都|也|只要)",
        "砍尾刀：删掉「无论未来多么……只要……」式鸡汤包饺子尾句。",
    ),
    (
        "sum_silently_vow",
        r"(?:暗暗|默默)(?:发誓|下定决心)",
        "砍尾刀：与其「暗暗发誓」，不如直接写角色下一步具体做了什么。",
    ),
    (
        "sum_storm_brewing",
        r"一场(?:更大|全新|未知)的(?:风暴|危机|冒险|考验)[^。！？\n]{0,14}(?:酝酿|逼近|到来|展开)",
        "砍尾刀：删掉「更大风暴正在酝酿」式预告片旁白，直接甩出具体异常线索。",
    ),
    (
        "sum_eternal_bond",
        r"(?:这份|那种)(?:温暖|羁绊|温柔|默契|记忆)[^。！？\n]{0,14}(?:永远|久久|深深|留在了|刻在)",
        "砍尾刀：删掉情感意义升华句，用一件留下的小物件或冷感环境音收束。",
    ),
    (
        "sum_price_of_growth",
        r"(?:成长|人生|青春|相遇)(?:必须|终究|总要)(?:付出|伴随)[^。！？\n]{0,12}(?:代价|离别|遗憾)",
        "砍尾刀：删掉人生哲理说教，用具体生活失重感表现离别与成长。",
    ),
)


# ---------------------------------------------------------------------------
# Helpers & Parsing
# ---------------------------------------------------------------------------

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
WORD_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbfA-Za-z0-9]")
SCENE_BREAK_RE = re.compile(r"^\s*(?:[-*_—=＝＊*·•\s]{3,})\s*$")
HEADING_RE = re.compile(r"^\s*#{1,6}\s+")
FENCE_RE = re.compile(r"^\s*```")

# Quotes extraction
CORNER_QUOTE_RE = re.compile(r"「([^」\n]+)」")
DOUBLE_CORNER_QUOTE_RE = re.compile(r"『([^』\n]+)』")
CURLY_QUOTE_RE = re.compile(r"“([^”\n]+)”")
STRAIGHT_QUOTE_RE = re.compile(r'"([^"\n]+)"')

SPEECH_CUE_BEFORE_RE = re.compile(r"(?:[：:]|[说问道喊答笑叹念嘀咕吐槽低语轻声补充插话打断开口回道冷哼]\s*)$")
SENTENCE_END_PUNCT_RE = re.compile(r"[。！？!?…—]$")


def make_snippet(text: str, start: int, end: int, radius: int = 16) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return f"{prefix}{text[left:right].strip()}{suffix}"


def parse_prose_paragraphs(raw_text: str) -> List[Paragraph]:
    """
    Parse markdown/plain text into prose paragraphs while preserving exact
    1-based line numbers. Skips YAML frontmatter, fenced code blocks,
    markdown headings, and scene dividers.
    """
    if raw_text.startswith("\ufeff"):
        raw_text = raw_text.lstrip("\ufeff")
    lines = raw_text.splitlines()
    n = len(lines)
    idx = 0

    # Skip optional YAML frontmatter at top of file
    if n >= 3 and lines[0].strip() == "---":
        for j in range(1, n):
            if lines[j].strip() in ("---", "..."):
                idx = j + 1
                break

    paragraphs: List[Paragraph] = []
    in_code_fence = False

    while idx < n:
        line_no = idx + 1
        raw_line = lines[idx]
        stripped = raw_line.strip()
        idx += 1

        if FENCE_RE.match(stripped):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence:
            continue
        if not stripped:
            continue
        if HEADING_RE.match(stripped):
            continue
        if SCENE_BREAK_RE.match(stripped):
            if paragraphs:
                paragraphs[-1].is_before_break = True
            continue

        # Strip optional blockquote marker while keeping prose
        if stripped.startswith(">"):
            stripped = stripped.lstrip(">").strip()
            if not stripped:
                continue

        # Strip minimal inline markdown formatting (*, **, _, `) for metric accuracy
        cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", stripped)
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)

        paragraphs.append(Paragraph(line=line_no, text=cleaned))

    return paragraphs


def is_likely_dialogue_span(para_text: str, start: int, end: int, inner: str, is_double_corner: bool = False) -> bool:
    """
    Distinguish genuine spoken dialogue from short inline terms wrapped in
    quotes (e.g. 「沾着草屑的倒霉蛋」 or 『记忆借贷』).
    """
    inner_stripped = inner.strip()
    if not inner_stripped:
        return False

    before = para_text[:start].strip()
    after = para_text[end:].strip()

    # For 『』: treat as dialogue/message line if standalone or explicitly speech-cued with sentence punctuation
    if is_double_corner:
        if not before and (not after or len(after) <= 2):
            return True
        if before == "" and SENTENCE_END_PUNCT_RE.search(inner_stripped):
            return True
        if SPEECH_CUE_BEFORE_RE.search(before) and SENTENCE_END_PUNCT_RE.search(inner_stripped):
            return True
        return False

    # Starts a paragraph -> almost certainly dialogue in LN
    if not before:
        return True
    # Preceded by colon or explicit speech verb
    if SPEECH_CUE_BEFORE_RE.search(before):
        return True
    # Ends with sentence punctuation inside the quote (e.g. 「真的？」)
    if SENTENCE_END_PUNCT_RE.search(inner_stripped):
        return True
    # Full-line or substantial trailing quote
    if not after and len(inner_stripped) >= 4:
        return True
    return False


def extract_dialogue_info(paragraphs: Sequence[Paragraph]) -> Tuple[int, str, bool, List[Tuple[int, List[Tuple[int, int]]]]]:
    """
    Extract dialogue character counts and spans per paragraph.
    Supports both Japanese/Chinese corner quotes (「」/『』) and standard quotes (“” / "").
    Returns:
        (dialogue_chars, primary_quote_style, mixed_dialogue_quotes, per_para_spans)
    """
    corner_count = 0
    curly_count = 0
    straight_count = 0
    total_dialogue_chars = 0
    per_para_spans: List[Tuple[int, List[Tuple[int, int]]]] = []

    for para in paragraphs:
        text = para.text
        spans: List[Tuple[int, int]] = []

        # 1. Corner quotes 「」
        for m in CORNER_QUOTE_RE.finditer(text):
            if is_likely_dialogue_span(text, m.start(), m.end(), m.group(1), is_double_corner=False):
                spans.append((m.start(), m.end()))
                corner_count += 1

        # 2. Curly quotes “”
        for m in CURLY_QUOTE_RE.finditer(text):
            if any(not (m.end() <= s or m.start() >= e) for s, e in spans):
                continue
            if is_likely_dialogue_span(text, m.start(), m.end(), m.group(1), is_double_corner=False):
                spans.append((m.start(), m.end()))
                curly_count += 1

        # 3. Standalone 『』 (e.g., phone text / inner voice / dialogue)
        for m in DOUBLE_CORNER_QUOTE_RE.finditer(text):
            if any(not (m.end() <= s or m.start() >= e) for s, e in spans):
                continue
            if is_likely_dialogue_span(text, m.start(), m.end(), m.group(1), is_double_corner=True):
                spans.append((m.start(), m.end()))
                corner_count += 1

        # 4. Straight quotes "..." fallback (only if containing CJK)
        for m in STRAIGHT_QUOTE_RE.finditer(text):
            if any(not (m.end() <= s or m.start() >= e) for s, e in spans):
                continue
            if CJK_RE.search(m.group(1)) and is_likely_dialogue_span(text, m.start(), m.end(), m.group(1), is_double_corner=False):
                spans.append((m.start(), m.end()))
                straight_count += 1

        spans.sort()
        for s, e in spans:
            seg = text[s:e]
            total_dialogue_chars += len(re.sub(r"\s+", "", seg))

        per_para_spans.append((para.line, spans))

    used_styles = []
    if corner_count > 0:
        used_styles.append("「」")
    if curly_count > 0:
        used_styles.append("“”")
    if straight_count > 0:
        used_styles.append('""')

    if not used_styles:
        quote_style = "none"
    elif len(used_styles) == 1:
        quote_style = used_styles[0]
    else:
        quote_style = "+".join(used_styles)

    mixed_dialogue_quotes = (corner_count > 0 and (curly_count > 0 or straight_count > 0))
    return total_dialogue_chars, quote_style, mixed_dialogue_quotes, per_para_spans


def split_sentences_for_lengths(text: str) -> List[int]:
    """
    Split a text chunk into sentences and return semantic lengths (CJK + alnum chars).
    Handles dialogue brackets cleanly so quotes don't inflate or break sentence splitting.
    """
    # Normalize quote boundaries into soft separators if a quote ends with sentence punctuation
    cleaned = re.sub(r"([。！？!?]+)[」』”\"]", r"\1\n", text)
    cleaned = re.sub(r"[「」『』“”\"'（）()]", "", cleaned)
    parts = re.split(r"[。！？!?\n]+", cleaned)
    lengths: List[int] = []
    for p in parts:
        # Remove leading/trailing ellipses and dashes when measuring core sentence content
        core = WORD_CHAR_RE.findall(p)
        if core:
            lengths.append(len(core))
    return lengths


def compute_burstiness_stats(lengths: Sequence[int]) -> Tuple[float, float, float, float]:
    """Return (mean, std, cv, burstiness)."""
    if not lengths:
        return 0.0, 0.0, 0.0, 0.0
    n = len(lengths)
    mean = sum(lengths) / n
    if mean <= 0:
        return 0.0, 0.0, 0.0, 0.0
    var = sum((x - mean) ** 2 for x in lengths) / n
    std = math.sqrt(var)
    cv = std / mean
    burstiness = (std - mean) / (std + mean) if (std + mean) > 0 else 0.0
    return mean, std, cv, burstiness


def get_closing_segment(text: str) -> Tuple[str, int]:
    """
    Return the last sentence (or last ~45 chars if unpunctuated) of a paragraph
    along with its start offset in `text`.
    """
    stripped = text.rstrip()
    if not stripped:
        return "", 0
    # Find sentence terminators excluding the very end of the string
    body = stripped[:-1]
    matches = list(re.finditer(r"[。！？!?]", body))
    if matches:
        start = matches[-1].end()
        return stripped[start:], start
    return stripped, 0


def detect_repeated_prefix_triad(text: str) -> Optional[Tuple[int, int, str]]:
    """
    Detect 3+ consecutive clauses within one paragraph starting with the exact same
    2-char Chinese prefix (classic AI parallel enumeration like 有人……，有人……，有人……).
    Skips very short stutters (< 5 CJK chars per clause).
    """
    clauses = re.split(r"[，,；;。！？!?]+", text)
    cleaned_clauses: List[Tuple[str, str]] = []
    for c in clauses:
        s = c.strip().lstrip("「『“\"—… ")
        if len(CJK_RE.findall(s)) >= 5:
            prefix = s[:2]
            if len(CJK_RE.findall(prefix)) == 2:
                cleaned_clauses.append((prefix, s))
            else:
                cleaned_clauses.append(("", s))
        else:
            cleaned_clauses.append(("", s))

    run_prefix = ""
    run_count = 0
    run_samples: List[str] = []
    for prefix, clause in cleaned_clauses:
        if prefix and prefix == run_prefix:
            run_count += 1
            run_samples.append(clause)
            if run_count >= 3:
                sample_join = " / ".join(x[:10] + "…" for x in run_samples[:3])
                pos = text.find(run_samples[0][:6])
                start = pos if pos >= 0 else 0
                return start, min(len(text), start + 24), f"三连同头排比「{prefix}……」（{sample_join}）"
        else:
            run_prefix = prefix
            run_count = 1 if prefix else 0
            run_samples = [clause] if prefix else []
    return None


COLLOQUIAL_SKIP_RE = re.compile(r"[我你他她它咱谁这那了着过吗呢吧啊嘛哈喂哦嗯没不]")
STACKED_DE_RE = re.compile(r"(?<![目打有标的])的(?![确])")
PASSIVE_BEI_RE = re.compile(r"(?<![棉植盖铺叠羽丝])被(?!子|窝|褥|单|套|动|告|害|服|面)")
BEI_SUO_RE = re.compile(r"被[^，,。！？!?\n]{1,14}所[\u4e00-\u9fff]{1,4}")
FOUR_CHAR_DUNHAO_RE = re.compile(
    r"[\u4e00-\u9fff]{4}、[\u4e00-\u9fff]{4}、[\u4e00-\u9fff]{4}(?![\u4e00-\u9fff])"
)


def detect_stacked_de(text: str) -> Optional[Tuple[int, int, str]]:
    """
    Detect 3+ stacked modifier '的' within one unpunctuated clause (translationese
    long-attributive pileup like 一个穿着洗得发白的旧校服的身材高瘦的冷漠少年).
    """
    for cm in re.finditer(r"[^，,。！？!?；;：「」『』“”\"\n]+", text):
        clause = cm.group(0)
        de_hits = list(STACKED_DE_RE.finditer(clause))
        if len(de_hits) < 3:
            continue
        for i in range(len(de_hits) - 2):
            span_len = de_hits[i + 2].end() - de_hits[i].start()
            if span_len <= 26:
                seg_start = cm.start() + max(0, de_hits[i].start() - 4)
                seg_end = cm.start() + min(len(clause), de_hits[i + 2].end() + 4)
                return seg_start, seg_end, text[seg_start:seg_end]
    return None


def detect_stacked_bei(text: str) -> Optional[Tuple[int, int, str]]:
    """
    Detect stiff '被……所……' passive translationese or 2+ passive '被' stacked
    inside a single sentence (>= 18 CJK chars, or 3+ at any length).
    """
    m_suo = BEI_SUO_RE.search(text)
    if m_suo:
        return m_suo.start(), m_suo.end(), m_suo.group(0)

    for sm in re.finditer(r"[^。！？!?\n]+", text):
        sent = sm.group(0)
        bei_hits = list(PASSIVE_BEI_RE.finditer(sent))
        if len(bei_hits) >= 3 or (len(bei_hits) >= 2 and len(CJK_RE.findall(sent)) >= 18):
            start = sm.start() + bei_hits[0].start()
            end = sm.start() + min(len(sent), bei_hits[-1].end() + 6)
            return start, end, f"同句连用 {len(bei_hits)} 处「被」"
    return None


def detect_four_char_parallel(text: str) -> Optional[Tuple[int, int, str]]:
    """
    Detect hollow 3+ four-character phrase chains (e.g. 冷静沉着、心思缜密、果断坚毅
    or 阳光明媚，微风轻拂，鸟语花香) while avoiding colloquial narrative beats like
    我看着她，她看着我，谁也没动.
    """
    m_dh = FOUR_CHAR_DUNHAO_RE.search(text)
    if m_dh:
        items = m_dh.group(0).split("、")
        non_colloq = sum(1 for it in items if not COLLOQUIAL_SKIP_RE.search(it))
        if non_colloq >= 2:
            return m_dh.start(), m_dh.end(), m_dh.group(0)

    for sm in re.finditer(r"[^。！？!?；;：:「」『』“”\"\n]+", text):
        seg = sm.group(0)
        parts = [p.strip() for p in re.split(r"[，,]", seg)]
        run: List[str] = []
        for p in parts:
            is_pure_cjk = len(CJK_RE.findall(p)) == len(p)
            if is_pure_cjk and len(p) == 4 and not COLLOQUIAL_SKIP_RE.search(p):
                run.append(p)
                if len(run) >= 3:
                    joined = "，".join(run[:3])
                    pos = text.find(joined, sm.start())
                    start = pos if pos >= 0 else sm.start()
                    return start, min(len(text), start + len(joined)), joined
            elif not run and is_pure_cjk and 5 <= len(p) <= 7 and not COLLOQUIAL_SKIP_RE.search(p[-4:]):
                # Allow short subject/time lead-in before first 4-char phrase (e.g. 今日阳光明媚，微风轻拂，鸟语花香)
                run = [p[-4:]]
            else:
                run = []
    return None


# ---------------------------------------------------------------------------
# Main Audit Engine
# ---------------------------------------------------------------------------

def audit_text(raw_text: str, file_label: str) -> Dict[str, object]:
    paragraphs = parse_prose_paragraphs(raw_text)
    full_prose = "\n".join(p.text for p in paragraphs)
    total_chars = len(re.sub(r"\s+", "", full_prose))
    cjk_chars = len(CJK_RE.findall(full_prose))

    issues: List[Issue] = []

    # Edge case: Empty or near-empty file (no prose content)
    if total_chars == 0 or not paragraphs:
        issues.append(
            Issue(
                priority="P0",
                severity="critical",
                dimension="input",
                rule_id="empty_input",
                line=0,
                match="",
                message="文件缺少可评估的正文内容（去除标题/空行/元数据后有效字数为 0）。",
                suggestion="请写入章节正文后再运行机审。",
            )
        )
        return {
            "file": file_label,
            "status": "empty",
            "score": 0,
            "grade": "D (无效空文本)",
            "passed_strict": False,
            "strict_fail_reasons": ["正文内容为空"],
            "metrics": {
                "total_chars": 0,
                "cjk_chars": 0,
                "paragraph_count": 0,
                "sentence_count": 0,
                "dialogue_ratio": 0.0,
                "quote_style": "none",
                "avg_paragraph_chars": 0.0,
                "max_paragraph_chars": 0,
                "max_paragraph_line": 0,
                "sentence_length_mean": 0.0,
                "sentence_length_std": 0.0,
                "sentence_cv": 0.0,
                "burstiness": 0.0,
                "narration_sentence_count": 0,
                "narration_sentence_cv": 0.0,
                "narration_burstiness": 0.0,
                "exclamation_count": 0,
                "ellipsis_count": 0,
                "em_dash_count": 0,
                "tier1_count": 0,
                "tier2_total_hits": 0,
                "ai_structure_count": 0,
                "summary_ending_count": 0,
            },
            "deductions": {
                "tier1_cliches": 0,
                "tier2_crutch_actions": 0,
                "ai_structures": 0,
                "summary_endings": 0,
                "pacing_and_layout": 0,
            },
            "tier2_frequency": {},
            "issues": [asdict(i) for i in issues],
        }

    # -----------------------------------------------------------------------
    # Dimension 1: Tier-1 Redline Clichés
    # -----------------------------------------------------------------------
    tier1_spans_by_line: Dict[int, List[Tuple[int, int]]] = {}
    tier1_count = 0

    for para in paragraphs:
        raw_hits: List[Tuple[int, int, str, str, str, str]] = []
        for rule_id, category, pattern, suggestion in TIER1_RULES:
            for m in re.finditer(pattern, para.text):
                raw_hits.append((m.start(), m.end(), rule_id, category, m.group(0), suggestion))

        # Deduplicate overlapping Tier-1 hits on the same line (prefer longer match)
        raw_hits.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        kept: List[Tuple[int, int, str, str, str, str]] = []
        for hit in raw_hits:
            if any(not (hit[1] <= k[0] or hit[0] >= k[1]) for k in kept):
                continue
            kept.append(hit)

        if kept:
            tier1_spans_by_line[para.line] = [(k[0], k[1]) for k in kept]
        for start, end, rule_id, category, matched, suggestion in kept:
            tier1_count += 1
            issues.append(
                Issue(
                    priority="P0",
                    severity="critical",
                    dimension="tier1_cliches",
                    rule_id=rule_id,
                    line=para.line,
                    match=matched,
                    message=f"命中 Tier-1 红线（{category}）：「{matched}」",
                    suggestion=suggestion,
                    snippet=make_snippet(para.text, start, end),
                )
            )

    tier1_deduction = min(45, tier1_count * 12)

    # -----------------------------------------------------------------------
    # Dimension 2: Tier-2 Micro-Action / Crutch Repetition
    # -----------------------------------------------------------------------
    scale_1200 = max(1.0, total_chars / 1200.0)
    tier2_frequency: Dict[str, Dict[str, object]] = {}
    tier2_total_hits = 0
    tier2_deduction = 0

    for fam_id, label, pattern, base_per_1200, suggestion in TIER2_FAMILIES:
        hits_lines: List[int] = []
        hits_matches: List[str] = []
        first_snippet = ""
        for para in paragraphs:
            t1_spans = tier1_spans_by_line.get(para.line, [])
            for m in re.finditer(pattern, para.text):
                # Do not double-count spans already caught as Tier-1
                if any(not (m.end() <= s or m.start() >= e) for s, e in t1_spans):
                    continue
                hits_lines.append(para.line)
                hits_matches.append(m.group(0))
                if not first_snippet:
                    first_snippet = make_snippet(para.text, m.start(), m.end())

        count = len(hits_lines)
        threshold = max(1, int(math.floor(base_per_1200 * scale_1200)))
        tier2_total_hits += count
        tier2_frequency[label] = {
            "count": count,
            "threshold": threshold,
            "lines": hits_lines,
        }

        if count > threshold:
            excess = count - threshold
            tier2_deduction += min(6, excess * 3)
            lines_str = ", ".join(f"L{ln}" for ln in hits_lines[:6])
            if len(hits_lines) > 6:
                lines_str += f" 等共{count}处"
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="tier2_crutch_actions",
                    rule_id=fam_id,
                    line=hits_lines[0],
                    match=f"{label} ×{count}",
                    message=f"Tier-2 高频动作复读：「{label}」出现 {count} 次（本章建议上限 ≤ {threshold} 次，位置：{lines_str}）。",
                    suggestion=suggestion,
                    snippet=first_snippet,
                )
            )

    # Aggregate cluster check: even if each crutch only appears once, rotating through 4+ in a short text is classic AI
    cluster_threshold = max(3, int(round(total_chars / 320.0)))
    if total_chars >= 200 and tier2_total_hits > cluster_threshold:
        tier2_deduction += 4
        issues.append(
            Issue(
                priority="P2",
                severity="medium",
                dimension="tier2_crutch_actions",
                rule_id="t2_cluster_density",
                line=0,
                match=f"Tier-2 总计 {tier2_total_hits} 次",
                message=f"Tier-2 模板微动作集群偏密：全篇共出现 {tier2_total_hits} 次（当前篇幅建议 ≤ {cluster_threshold} 次）。",
                suggestion="不要轮番使用「深吸一口气/挑眉/愣住/叹气/缓缓开口」，删除至少一半过渡微动作，改用裸台词或生活道具。",
            )
        )

    tier2_deduction = min(18, tier2_deduction)

    # -----------------------------------------------------------------------
    # Dimension 3: AI Syntactic Structures & Discourse Connectors
    # -----------------------------------------------------------------------
    ai_structure_count = 0
    structure_deduction = 0
    frame_hits: List[Tuple[int, str, str, str, str, str]] = []
    connector_hits: List[Tuple[int, str, str]] = []

    for para in paragraphs:
        t1_spans = tier1_spans_by_line.get(para.line, [])

        # 3a. Essay-only markers (immediately flagged)
        for rule_id, pattern, suggestion in ESSAY_MARKERS:
            for m in re.finditer(pattern, para.text):
                ai_structure_count += 1
                structure_deduction += 4
                issues.append(
                    Issue(
                        priority="P1",
                        severity="high",
                        dimension="ai_structures",
                        rule_id=rule_id,
                        line=para.line,
                        match=m.group(0),
                        message=f"命中论文/报告腔连接词：「{m.group(0)}」",
                        suggestion=suggestion,
                        snippet=make_snippet(para.text, m.start(), m.end()),
                    )
                )

        # 3b. Structural frames
        for rule_id, label, pattern, suggestion in STRUCTURAL_FRAMES:
            for m in re.finditer(pattern, para.text):
                if any(not (m.end() <= s or m.start() >= e) for s, e in t1_spans):
                    continue
                frame_hits.append(
                    (
                        para.line,
                        rule_id,
                        label,
                        m.group(0),
                        suggestion,
                        make_snippet(para.text, m.start(), m.end()),
                    )
                )

        # 3c. Transition connectors
        for m in CONNECTOR_PATTERN.finditer(para.text):
            connector_hits.append((para.line, m.group(0), make_snippet(para.text, m.start(), m.end())))

        # 3d. Triadic parallelism
        triad_found = False
        for rule_id, pattern in TRIADIC_PATTERNS:
            m = re.search(pattern, para.text)
            if m:
                triad_found = True
                ai_structure_count += 1
                structure_deduction += 4
                issues.append(
                    Issue(
                        priority="P1",
                        severity="medium",
                        dimension="ai_structures",
                        rule_id=rule_id,
                        line=para.line,
                        match=m.group(0),
                        message=f"检测到工整三连排比/递进结构：「{m.group(0)[:24]}…」",
                        suggestion="砸碎三连工整结构：砍成不对称两项，或让第三项突然拐弯跑偏成吐槽。",
                        snippet=make_snippet(para.text, m.start(), m.end()),
                    )
                )
                break
        if not triad_found:
            rep = detect_repeated_prefix_triad(para.text)
            if rep is not None:
                start, end, desc = rep
                ai_structure_count += 1
                structure_deduction += 4
                issues.append(
                    Issue(
                        priority="P1",
                        severity="medium",
                        dimension="ai_structures",
                        rule_id="t3_triad_prefix",
                        line=para.line,
                        match=desc,
                        message=f"检测到AI惯用三段同头排比：{desc}",
                        suggestion="保留最有画面感的一两项，其余删去或打断结构，避免工整罗列。",
                        snippet=make_snippet(para.text, start, end),
                    )
                )

        # 3e. Chinese-specific syntax clutter (stacked 的 / stacked 被 / hollow 4-char chains)
        stacked_de = detect_stacked_de(para.text)
        if stacked_de is not None:
            start, end, matched = stacked_de
            if not any(not (end <= s or start >= e) for s, e in t1_spans):
                ai_structure_count += 1
                structure_deduction += 3
                issues.append(
                    Issue(
                        priority="P2",
                        severity="medium",
                        dimension="ai_structures",
                        rule_id="t3_stacked_de",
                        line=para.line,
                        match=matched,
                        message=f"检测到层叠的「的」长定语：「{matched}」",
                        suggestion="拆碎欧化叠罗汉定语，改成两三个利落的短动宾或主谓句（角色刻意拗口吐槽可保留）。",
                        snippet=make_snippet(para.text, start, end),
                    )
                )

        stacked_bei = detect_stacked_bei(para.text)
        if stacked_bei is not None:
            start, end, matched = stacked_bei
            if not any(not (end <= s or start >= e) for s, e in t1_spans):
                ai_structure_count += 1
                structure_deduction += 3
                issues.append(
                    Issue(
                        priority="P2",
                        severity="medium",
                        dimension="ai_structures",
                        rule_id="t3_stacked_bei",
                        line=para.line,
                        match=matched,
                        message=f"检测到被动「被」字句堆叠或翻译腔被动：{matched}",
                        suggestion="尽量还原为主动语态与具体动作；仅在施事者未知或喜剧连环倒霉节奏顺口时保留。",
                        snippet=make_snippet(para.text, start, end),
                    )
                )

        four_char = detect_four_char_parallel(para.text)
        if four_char is not None:
            start, end, matched = four_char
            if not any(not (end <= s or start >= e) for s, e in t1_spans):
                ai_structure_count += 1
                structure_deduction += 3
                issues.append(
                    Issue(
                        priority="P2",
                        severity="medium",
                        dimension="ai_structures",
                        rule_id="t3_four_char_parallel",
                        line=para.line,
                        match=matched,
                        message=f"检测到空泛四字词排比：「{matched}」",
                        suggestion="砍掉同义堆叠的四字成语/短语，换成 1 个具体感官细节或道具动作（承载独立信息时可保留）。",
                        snippet=make_snippet(para.text, start, end),
                    )
                )

    # Evaluate structural frame density (allow 1 sporadic use in >= 700 chars without penalty; always flag bureaucratic verbs or dense frames)
    bureaucratic_hits = [h for h in frame_hits if h[1] == "t3_bureaucratic_verb"]
    other_frame_hits = [h for h in frame_hits if h[1] != "t3_bureaucratic_verb"]

    for line, rule_id, label, matched, suggestion, snippet in bureaucratic_hits:
        ai_structure_count += 1
        structure_deduction += 3
        issues.append(
            Issue(
                priority="P2",
                severity="medium",
                dimension="ai_structures",
                rule_id=rule_id,
                line=line,
                match=matched,
                message=f"命中书面官腔结构（{label}）：「{matched}」",
                suggestion=suggestion,
                snippet=snippet,
            )
        )

    allowed_frames = 1 if total_chars >= 700 else 0
    ai_structure_count += len(other_frame_hits)
    if len(other_frame_hits) > allowed_frames:
        excess_frames = len(other_frame_hits) - allowed_frames
        structure_deduction += excess_frames * 3
        for line, rule_id, label, matched, suggestion, snippet in other_frame_hits:
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="ai_structures",
                    rule_id=rule_id,
                    line=line,
                    match=matched,
                    message=f"AI高频对称/书面句式（{label}）：「{matched}」",
                    suggestion=suggestion,
                    snippet=snippet,
                )
            )

    connector_threshold = max(2, int(round(total_chars / 550.0)))
    if len(connector_hits) > connector_threshold:
        ai_structure_count += len(connector_hits) - connector_threshold
        structure_deduction += min(6, (len(connector_hits) - connector_threshold) * 2)
        lines_str = ", ".join(f"L{ln}" for ln, _, _ in connector_hits[:6])
        issues.append(
            Issue(
                priority="P2",
                severity="medium",
                dimension="ai_structures",
                rule_id="t3_connector_density",
                line=connector_hits[0][0],
                match=f"然而/因此/此外 ×{len(connector_hits)}",
                message=f"逻辑连接词密度过高：「然而/因此/此外」共出现 {len(connector_hits)} 次（建议 ≤ {connector_threshold} 次，位置：{lines_str}）。",
                suggestion="删除机械逻辑过渡词，改用句号断行、动作切换或角色接话推动转折。",
                snippet=connector_hits[0][2],
            )
        )

    structure_deduction = min(18, structure_deduction)

    # -----------------------------------------------------------------------
    # Dimension 4: Paragraph / Scene / Chapter Summary & Elevation Endings
    # -----------------------------------------------------------------------
    summary_ending_count = 0
    summary_deduction = 0
    num_paras = len(paragraphs)

    for idx_p, para in enumerate(paragraphs):
        is_chapter_tail = idx_p >= max(0, num_paras - 2)
        is_scene_tail = para.is_before_break
        closing_seg, seg_offset = get_closing_segment(para.text)
        # In the final 2 paragraphs of the chapter, inspect the whole paragraph so tail taglines don't hide elevation
        inspect_text = para.text if is_chapter_tail else closing_seg
        inspect_offset = 0 if is_chapter_tail else seg_offset

        matched_spans: List[Tuple[int, int]] = []
        for rule_id, pattern, suggestion in SUMMARY_ENDING_RULES:
            m = re.search(pattern, inspect_text)
            if not m:
                continue
            # Avoid duplicating a Tier-1 hit or an earlier summary hit on the exact same span
            abs_start = inspect_offset + m.start()
            abs_end = inspect_offset + m.end()
            t1_spans = tier1_spans_by_line.get(para.line, [])
            if any(not (abs_end <= s or abs_start >= e) for s, e in t1_spans):
                continue
            if any(not (abs_end <= s or abs_start >= e) for s, e in matched_spans):
                continue

            matched_spans.append((abs_start, abs_end))
            summary_ending_count += 1
            if is_chapter_tail or is_scene_tail:
                loc_tag = "章尾" if is_chapter_tail else "场景尾"
                summary_deduction += 8
                issues.append(
                    Issue(
                        priority="P1",
                        severity="high",
                        dimension="summary_endings",
                        rule_id=rule_id,
                        line=para.line,
                        match=m.group(0),
                        message=f"{loc_tag}疑似强行升华/总结癖：「{m.group(0)}」",
                        suggestion=suggestion,
                        snippet=make_snippet(para.text, abs_start, abs_end),
                    )
                )
            else:
                summary_deduction += 4
                issues.append(
                    Issue(
                        priority="P1",
                        severity="medium",
                        dimension="summary_endings",
                        rule_id=rule_id,
                        line=para.line,
                        match=m.group(0),
                        message=f"段尾疑似总结/解释癖：「{m.group(0)}」",
                        suggestion=suggestion,
                        snippet=make_snippet(para.text, abs_start, abs_end),
                    )
                )
                break

    summary_deduction = min(20, summary_deduction)

    # -----------------------------------------------------------------------
    # Dimension 5: Light Novel Layout, Pacing & Burstiness Metrics
    # -----------------------------------------------------------------------
    pacing_deduction = 0

    # 5a. Dialogue ratio & quote compatibility
    dialogue_chars, quote_style, mixed_quotes, per_para_spans = extract_dialogue_info(paragraphs)
    dialogue_ratio = dialogue_chars / total_chars if total_chars > 0 else 0.0

    if mixed_quotes:
        pacing_deduction += 2
        issues.append(
            Issue(
                priority="P3",
                severity="low",
                dimension="pacing_and_layout",
                rule_id="mixed_quote_style",
                line=0,
                match=quote_style,
                message=f"对话引号混用（同时检测到 {quote_style}）。",
                suggestion="日轻正文建议全文统一使用直角引号「」（『』作引中引/书面语），或全书统一标准双引号“”。",
            )
        )

    if total_chars >= 200:
        if dialogue_ratio < 0.15:
            pacing_deduction += 6
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="low_dialogue_ratio",
                    line=0,
                    match=f"{dialogue_ratio * 100:.1f}%",
                    message=f"对话占比过低（{dialogue_ratio * 100:.1f}%），容易流于旁白说明墙。",
                    suggestion="日轻常规正文对话占比建议 40%–65%（独白序章/动作高潮约 25%–35%）。将部分设定与心理转为角色交锋、吐槽或打断对话。",
                )
            )
        elif dialogue_ratio > 0.85:
            pacing_deduction += 6
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="high_dialogue_ratio",
                    line=0,
                    match=f"{dialogue_ratio * 100:.1f}%",
                    message=f"对话占比过高（{dialogue_ratio * 100:.1f}%），版面接近纯剧本缺少画面与心理滤镜。",
                    suggestion="每 2–4 句对话穿插 1 句简短的动作锚点、视线变化或主角内心吐槽。",
                )
            )

    # 5b. Paragraph lengths & Wall-of-text detection
    para_lengths = [len(re.sub(r"\s+", "", p.text)) for p in paragraphs]
    avg_para_chars = sum(para_lengths) / len(para_lengths)
    max_para_chars = max(para_lengths)
    max_para_line = paragraphs[para_lengths.index(max_para_chars)].line

    wall_deduction = 0
    for para, plen in zip(paragraphs, para_lengths):
        if plen > 220:
            wall_deduction += 8
            issues.append(
                Issue(
                    priority="P1",
                    severity="high",
                    dimension="pacing_and_layout",
                    rule_id="wall_paragraph_severe",
                    line=para.line,
                    match=f"{plen} 字",
                    message=f"严重文字墙告警：第 {para.line} 行单段长达 {plen} 字（超过 220 字重度红线）。",
                    suggestion="按镜头切换、感官聚焦或吐槽顿点拆分为 2–4 个短段，恢复日轻留白与呼吸感。",
                    snippet=para.text[:36] + "…",
                )
            )
        elif plen > 160:
            wall_deduction += 4
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="wall_paragraph",
                    line=para.line,
                    match=f"{plen} 字",
                    message=f"文字墙告警：第 {para.line} 行单段 {plen} 字（超出日轻推荐上限 160 字）。",
                    suggestion="切分为更轻快的段落，将关键反转句或吐槽单独成段。",
                    snippet=para.text[:36] + "…",
                )
            )

    if len(paragraphs) >= 5 and avg_para_chars > 95:
        wall_deduction += 5
        issues.append(
            Issue(
                priority="P2",
                severity="medium",
                dimension="pacing_and_layout",
                rule_id="dense_paragraph_avg",
                line=0,
                match=f"均段 {avg_para_chars:.1f} 字",
                message=f"整体段落偏沉重：平均单段 {avg_para_chars:.1f} 字（日轻推荐均值 20–75 字）。",
                suggestion="增加短句独行段和对话换行，减轻屏幕阅读压迫感。",
            )
        )
    pacing_deduction += min(16, wall_deduction)

    # 5c. Sentence length variance & burstiness (overall + narration-only)
    all_sent_lengths: List[int] = []
    narration_sent_lengths: List[int] = []

    for para, (_, d_spans) in zip(paragraphs, per_para_spans):
        all_sent_lengths.extend(split_sentences_for_lengths(para.text))
        # Strip dialogue spans to isolate narration prose rhythm
        if not d_spans:
            narration_sent_lengths.extend(split_sentences_for_lengths(para.text))
        else:
            narr_chunks: List[str] = []
            cursor = 0
            for s, e in d_spans:
                if s > cursor:
                    narr_chunks.append(para.text[cursor:s])
                cursor = e
            if cursor < len(para.text):
                narr_chunks.append(para.text[cursor:])
            narr_joined = "\n".join(c.strip() for c in narr_chunks if c.strip())
            if narr_joined:
                narration_sent_lengths.extend(split_sentences_for_lengths(narr_joined))

    sent_mean, sent_std, sent_cv, sent_burst = compute_burstiness_stats(all_sent_lengths)
    _, _, narr_cv, narr_burst = compute_burstiness_stats(narration_sent_lengths)
    sent_cv_r = round(sent_cv, 3)
    sent_burst_r = round(sent_burst, 3)
    narr_cv_r = round(narr_cv, 3)
    narr_burst_r = round(narr_burst, 3)

    burst_deduction = 0
    if len(all_sent_lengths) >= 8 and total_chars >= 200:
        if sent_cv_r < 0.28:
            burst_deduction += 12
            issues.append(
                Issue(
                    priority="P1",
                    severity="high",
                    dimension="pacing_and_layout",
                    rule_id="low_burstiness_severe",
                    line=0,
                    match=f"CV={sent_cv_r:.3f}, B={sent_burst_r:.3f}",
                    message=(
                        f"句长高度机械均匀（均值 {sent_mean:.1f} 字，标准差 {sent_std:.1f}，"
                        f"变异系数 CV={sent_cv_r:.3f} < 0.28，爆发差 B={sent_burst_r:.3f}）。"
                    ),
                    suggestion="切忌把句子全砍短！请在常规叙述中刻意混排 2–6 字极短断句与 35–60 字连贯吐槽长句。",
                )
            )
        elif sent_cv_r < 0.36:
            burst_deduction += 5
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="low_burstiness",
                    line=0,
                    match=f"CV={sent_cv_r:.3f}, B={sent_burst_r:.3f}",
                    message=(
                        f"句长起伏偏平（均值 {sent_mean:.1f} 字，CV={sent_cv_r:.3f} < 0.36，爆发差 B={sent_burst_r:.3f}）。"
                    ),
                    suggestion="拉开长短句跨度：加入几处名词停顿/极短断句，并将零散并列合为一口气倾泻的长句。",
                )
            )
        elif len(narration_sent_lengths) >= 8 and narr_cv_r < 0.26:
            burst_deduction += 5
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="uniform_narration_rhythm",
                    line=0,
                    match=f"旁白 CV={narr_cv_r:.3f}",
                    message=f"虽然有对话调节，但纯旁白句长过于均匀（旁白 CV={narr_cv_r:.3f} < 0.26）。",
                    suggestion="在旁白段落中穿插 2–6 字短断句或长句心理吐槽，打破均匀的叙述节拍。",
                )
            )
    pacing_deduction += min(14, burst_deduction)

    # 5d. Punctuation abuse (exclamation, ellipsis, em-dash)
    excl_tokens = re.findall(r"[！!]+", full_prose)
    multi_excl = [t for t in excl_tokens if len(t) >= 2]
    ellipsis_tokens = re.findall(r"…{1,}|\.{3,}", full_prose)
    em_dash_tokens = re.findall(r"——|--", full_prose)

    excl_count = len(excl_tokens)
    ellipsis_count = len(ellipsis_tokens)
    em_dash_count = len(em_dash_tokens)

    punct_deduction = 0
    if total_chars >= 120:
        excl_rate = excl_count / (total_chars / 100.0)
        ellipsis_rate = ellipsis_count / (total_chars / 100.0)
        dash_rate = em_dash_count / (total_chars / 100.0)

        if (excl_rate > 3.5 and excl_count >= 6) or len(multi_excl) >= 3:
            punct_deduction += 4
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="exclamation_abuse",
                    line=0,
                    match=f"感叹号 {excl_count} 处（连用 {len(multi_excl)} 处）",
                    message=f"感叹号偏密（{excl_count} 处，每百字 {excl_rate:.2f} 处），过度咆哮会削弱真正高潮的冲击力。",
                    suggestion="将普通吐槽和日常惊呼改回句号或逗号，把「！」留给关键反转与吐槽重拍。",
                )
            )

        if ellipsis_rate > 2.5 and ellipsis_count >= 5:
            punct_deduction += 4
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="ellipsis_abuse",
                    line=0,
                    match=f"省略号 {ellipsis_count} 处",
                    message=f"省略号滥用（{ellipsis_count} 处，每百字 {ellipsis_rate:.2f} 处），导致语气拖沓犹疑。",
                    suggestion="删除非必要的「……」，改用干脆句号、具体停顿动作或直接留白换行。",
                )
            )

        if dash_rate > 0.55 and em_dash_count >= 4:
            punct_deduction += 4
            issues.append(
                Issue(
                    priority="P2",
                    severity="medium",
                    dimension="pacing_and_layout",
                    rule_id="em_dash_abuse",
                    line=0,
                    match=f"破折号 {em_dash_count} 处",
                    message=f"破折号偏密（{em_dash_count} 处，每百字 {dash_rate:.2f} 处），AI 常滥用「——」做解释说明。",
                    suggestion="仅保留对话抢断或强反转所需的「——」，其余解释说明改用逗号或另起短句。",
                )
            )
    elif len(multi_excl) >= 2:
        punct_deduction += 3
        issues.append(
            Issue(
                priority="P3",
                severity="low",
                dimension="pacing_and_layout",
                rule_id="multi_exclamation",
                line=0,
                match=f"连用感叹号 {len(multi_excl)} 处",
                message=f"短文本中出现 {len(multi_excl)} 处连用感叹号（！！/！！！）。",
                suggestion="精简连用感叹号，保留单枚即可。",
            )
        )

    pacing_deduction += min(10, punct_deduction)

    # -----------------------------------------------------------------------
    # Final Score, Grade, Strict Gate & Sorting
    # -----------------------------------------------------------------------
    total_deduction = (
        tier1_deduction
        + tier2_deduction
        + structure_deduction
        + summary_deduction
        + pacing_deduction
    )
    score = max(0, min(100, 100 - total_deduction))

    if score >= 90 and tier1_count == 0:
        grade = "S (地道日轻，活人感强)"
    elif score >= 80 and tier1_count == 0:
        grade = "A (通过机审，少量可精修)"
    elif score >= 65:
        grade = "B (存在明显AI味或节奏病灶，需手术改稿)"
    elif score >= 45:
        grade = "C (重度AI味，建议按六步法重构)"
    else:
        grade = "D (AI模板重灾区，不建议直接发布)"

    strict_fail_reasons: List[str] = []
    if tier1_count > 0:
        strict_fail_reasons.append(f"存在 {tier1_count} 处 Tier-1 零容忍红线命中")
    if score < 80:
        strict_fail_reasons.append(f"综合得分 {score} < 80")
    passed_strict = len(strict_fail_reasons) == 0

    priority_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    issues.sort(key=lambda i: (priority_rank.get(i.priority, 9), severity_rank.get(i.severity, 9), i.line == 0, i.line))

    return {
        "file": file_label,
        "status": "short_sample" if total_chars < 200 else "ok",
        "score": score,
        "grade": grade,
        "passed_strict": passed_strict,
        "strict_fail_reasons": strict_fail_reasons,
        "metrics": {
            "total_chars": total_chars,
            "cjk_chars": cjk_chars,
            "paragraph_count": len(paragraphs),
            "sentence_count": len(all_sent_lengths),
            "dialogue_ratio": round(dialogue_ratio, 4),
            "quote_style": quote_style,
            "avg_paragraph_chars": round(avg_para_chars, 1),
            "max_paragraph_chars": max_para_chars,
            "max_paragraph_line": max_para_line,
            "sentence_length_mean": round(sent_mean, 1),
            "sentence_length_std": round(sent_std, 1),
            "sentence_cv": round(sent_cv, 3),
            "burstiness": round(sent_burst, 3),
            "narration_sentence_count": len(narration_sent_lengths),
            "narration_sentence_cv": round(narr_cv, 3),
            "narration_burstiness": round(narr_burst, 3),
            "exclamation_count": excl_count,
            "ellipsis_count": ellipsis_count,
            "em_dash_count": em_dash_count,
            "tier1_count": tier1_count,
            "tier2_total_hits": tier2_total_hits,
            "ai_structure_count": ai_structure_count,
            "summary_ending_count": summary_ending_count,
        },
        "deductions": {
            "tier1_cliches": tier1_deduction,
            "tier2_crutch_actions": tier2_deduction,
            "ai_structures": structure_deduction,
            "summary_endings": summary_deduction,
            "pacing_and_layout": pacing_deduction,
        },
        "tier2_frequency": tier2_frequency,
        "issues": [asdict(i) for i in issues],
    }


# ---------------------------------------------------------------------------
# Human-Readable Report Formatter
# ---------------------------------------------------------------------------

def format_text_report(report: Dict[str, object]) -> str:
    m = report["metrics"]
    d = report["deductions"]
    issues = report["issues"]
    passed = report["passed_strict"]
    strict_badge = "PASS" if passed else "FAIL"

    lines: List[str] = []
    lines.append("=" * 68)
    lines.append("【日轻去AI化与节奏机审报告】")
    lines.append("=" * 68)
    lines.append(f"文件：{report['file']}")
    lines.append(
        f"规模：{m['total_chars']} 字（汉字 {m['cjk_chars']}） | "
        f"{m['paragraph_count']} 段 | {m['sentence_count']} 句"
    )
    if report["status"] == "short_sample":
        lines.append("提示：样本不足 200 字，统计类节奏惩罚已自动放宽，仅严格校验红线与基础结构。")
    lines.append(f"综合得分：{report['score']} / 100   评级：{report['grade']}")
    lines.append(f"严格门禁（--strict）：{strict_badge}")
    if report["strict_fail_reasons"]:
        lines.append(f"拦截原因：{'；'.join(report['strict_fail_reasons'])}")

    lines.append("")
    lines.append("【分项指标面板】")
    lines.append(f"  1. Tier-1 红线尸词   ：{m['tier1_count']} 处  （扣 {d['tier1_cliches']} 分）")
    lines.append(f"  2. Tier-2 微动作复读 ：总计 {m['tier2_total_hits']} 处  （扣 {d['tier2_crutch_actions']} 分）")
    lines.append(f"  3. AI 句式/连接词    ：{m['ai_structure_count']} 处  （扣 {d['ai_structures']} 分）")
    lines.append(f"  4. 段尾/章尾升华癖   ：{m['summary_ending_count']} 处  （扣 {d['summary_endings']} 分）")
    lines.append(f"  5. 日轻版面与节奏    ：（扣 {d['pacing_and_layout']} 分）")
    lines.append(
        f"     - 对话占比：{m['dialogue_ratio'] * 100:.1f}%（引号风格：{m['quote_style']}）"
    )
    lines.append(
        f"     - 段落字数：均段 {m['avg_paragraph_chars']} 字 / 最长段 {m['max_paragraph_chars']} 字"
        + (f"（L{m['max_paragraph_line']}）" if m["max_paragraph_line"] else "")
    )
    lines.append(
        f"     - 句长节奏：均长 {m['sentence_length_mean']} ± {m['sentence_length_std']} 字 | "
        f"CV={m['sentence_cv']:.3f} | 爆发差 B={m['burstiness']:.3f}"
    )
    if m["narration_sentence_count"] > 0:
        lines.append(
            f"     - 纯旁白节奏（{m['narration_sentence_count']}句）："
            f"CV={m['narration_sentence_cv']:.3f} | 爆发差 B={m['narration_burstiness']:.3f}"
        )
    lines.append(
        f"     - 标点频次：感叹号 {m['exclamation_count']} | 省略号 {m['ellipsis_count']} | 破折号 {m['em_dash_count']}"
    )

    lines.append("")
    lines.append(f"【按优先级排序的修改清单（共 {len(issues)} 项）】")
    if not issues:
        lines.append("  ✔ 未检出明显 AI 味红线与节奏病灶，可进入人工朗读复检。")
    else:
        for idx, item in enumerate(issues, 1):
            loc = f"L{item['line']}" if item["line"] > 0 else "全文"
            lines.append(
                f"  {idx}. [{item['priority']}|{item['severity'].upper()}] ({loc}) {item['message']}"
            )
            if item.get("snippet"):
                lines.append(f"     摘录：{item['snippet']}")
            lines.append(f"     建议：{item['suggestion']}")

    lines.append("=" * 68)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audit_ln.py",
        description="日轻小说去AI化与节奏自动机审工具（零第三方依赖）",
    )
    parser.add_argument("file_path", help="待检测的日轻草稿文件路径（UTF-8 Markdown 或纯文本）")
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="输出结构化 JSON 报告",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="严格模式：若总分 < 80、存在任意 Tier-1 红线命中或正文为空，退出码返回 1",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    path = Path(args.file_path)
    if not path.exists():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 2
    if path.is_dir():
        print(f"Error: path is a directory, not a file: {path}", file=sys.stderr)
        return 2

    try:
        raw_text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        print(f"Error: failed to decode file as UTF-8: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: cannot read file {path}: {exc}", file=sys.stderr)
        return 2

    report = audit_text(raw_text, str(path))

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_text_report(report))

    if args.strict and not report["passed_strict"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
