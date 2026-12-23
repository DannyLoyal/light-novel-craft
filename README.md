# light-novel-craft

面向 AI Coding / Writing Agent（Antigravity、Claude Code、Codex、OpenCode、Cursor 等）的**中文日式轻小说创作与去 AI 化精修 Skill**。

它不是一张泛泛的「文笔润色提示词」，而是一套融合了真实日轻名作工法、轻小说写作教材、反 AI 小说病灶规则，以及**零依赖 Python 自动机审脚本**的可执行创作工作流。

## 为什么专门做一个日轻 Skill？

通用中文去 AI 工具（如 `Humanizer-zh`）擅长清理博客、报告和技术文档里的公文腔与空话，但直接套用到小说创作时会遇到两类问题：

1. **小说特有的 AI 味抓不住**：如「空气仿佛凝固」「嘴角勾起一抹不易察觉的弧度」「深吸一口气/缓缓开口」微动作复读、心理咨询师式讲道理对白、三回合光速「包饺子」和解、设定说明书灌输，以及美剧配音腔/劣质生肉二次元腔。
2. **部分非虚构规则与日轻文体冲突**：日轻依赖刻意的短句换行、延迟吐槽、主语省略与空气留白，且改 AI 小说草稿时必须把抽象情绪词重铸为具体动作与道具细节，不能只做删减。

`light-novel-craft` 专攻**中文日式轻小说**，同时吸收了 `Humanizer-zh` 克制的「保留边界」理念（防矫枉过正、不为展示工作量硬改已通顺段落）与中文句法检查点（层叠的「的」、被字句堆叠、空泛四字词排比）。

## 技法融合来源

本 Skill 将多部日轻写作教材与不同流派代表作的创作技法拆解、融合为统一工程规则（全部示例均为原创编写，不含任何受版权保护的原著摘录）：

- **写作教材与文库评审要点**：大塚英志《角色小说作法》、榎本秋轻小说写作法、电击小说大赏 / GA 文库 / MF 文库 J / カクヨム / 小説家になろう 评审与创作要点。
- **多流派代表作工法**：
  - 吐槽与独白视角：《凉宫春日》系列（阿虚体远距离比喻与延迟吐槽）、《我的青春恋爱物语果然有问题》（自嘲偏转与青春痛感）
  - 对话驱动与喜剧节拍：《物语》系列（高密度漫才接球）、《青春猪头少年》系列（干练互撩与克制留白）、《为美好的世界献上祝福》（缺陷绑定与套路逆转）
  - 设定渗透与潜台词：《狼与香辛料》（借日常交易渗透世界观与算账潜台词）、《Re:Zero》/《无职转生》（生活代价、心理落差与强章末钩子）
  - 日常悬疑与余韵：《古典部》系列（日常微违和）、《三日间的幸福》（感伤故事忌感伤文体的白描留白）

## 目录结构

仓库根目录即为完整 Skill 目录，可直接克隆安装：

```text
light-novel-craft/
├── SKILL.md                               # Skill 主入口：模式分流、十大去AI铁律、五步闭环与强制机审
├── references/
│   ├── craft-synthesis.md                 # 角色工学、三页阅读契约、五类章末钩子、冰山渗透法、五大流派配方
│   ├── prose-and-dialogue.md              # 版面呼吸硬指标、一元视角独白、40%-65%对话驱动、去机翻校准与场景微笔法
│   ├── anti-ai-styleguide.md              # AI味七大病灶、Tier-1/2/3黑名单与保留边界、六步改稿法、12组原创对照
│   └── templates-and-rubric.md            # 6套工具：企画冰山卡/声纹卡/张力表/节拍禁词表/连载记忆锚点/100分验收表
├── scripts/
│   └── audit_ln.py                        # 零依赖 Python 3 自动机审脚本（支持 --strict 与 --json）
├── examples/
│   └── demo-contrast-and-sample.md        # 完整「AI重灾区→地道日轻」蜕变示范 + 三大流派原创校准样本
├── LICENSE
└── README.md
```

## 安装方法

仓库根目录包含标准 `SKILL.md` 及完整资源文件，兼容 **Gemini CLI、Antigravity、Claude Code、Codex、OpenCode** 等主流 Agent。

### Gemini CLI（推荐一键安装）

```bash
# 方式 1：使用 Gemini CLI 原生命令直接从 GitHub 安装
gemini skills install https://github.com/DannyLoyal/light-novel-craft.git

# 方式 2：手动克隆到全局 Skills 目录（所有项目通用）
git clone https://github.com/DannyLoyal/light-novel-craft.git ~/.gemini/skills/light-novel-craft

# 方式 3：手动克隆到当前项目目录（仅当前工作区生效）
git clone https://github.com/DannyLoyal/light-novel-craft.git .gemini/skills/light-novel-craft
```

安装后可在终端运行 `gemini skills list`，或在会话中输入 `/skills list` 确认 `light-novel-craft` 已加载。

### Antigravity

```bash
# 全局安装
git clone https://github.com/DannyLoyal/light-novel-craft.git ~/.gemini/config/skills/light-novel-craft

# 或项目级安装（在项目根目录执行）
git clone https://github.com/DannyLoyal/light-novel-craft.git .agents/skills/light-novel-craft
```

### Claude Code

```bash
git clone https://github.com/DannyLoyal/light-novel-craft.git ~/.claude/skills/light-novel-craft
```

### Codex / OpenCode / OpenClaw

```bash
# OpenCode
git clone https://github.com/DannyLoyal/light-novel-craft.git ~/.config/opencode/skills/light-novel-craft
```

## 使用方式

安装后直接向 Agent 提需求即可触发：

### 模式 A：从零创作或长篇连载

> 用 `light-novel-craft` 帮我企划并写一篇校园日常微悬疑日轻第一章，约 2000 字。主角是社恐打工仔，女主爱挑刺但嘴硬心软。

Agent 会按渐进式工作流依次执行：
1. 填写企画冰山卡、角色声纹卡（含「防工具人三问」）与关系张力表；
2. 拆解单章四段节拍并下达**本场禁词令**（禁说直白情绪词与客套词）；
3. 落盘撰写正文（统一 `「」` 引号、40%–65% 对话驱动、常规段 20–80 字）；
4. 运行 `scripts/audit_ln.py --strict` 机审并按六步外科手术精修至过审；
5. 刷新跨章连载记忆锚点（防止后续章节 OOC 或忘设定）。

### 模式 B：存量 AI 味草稿「去 AI + 日轻化」改稿

> 用 `light-novel-craft` 给 `draft.md` 做去 AI 化改稿，改成轻快的日轻吐槽风格，保留原有剧情和原本通顺的句子。

### 独立运行 Python 自动机审脚本

`scripts/audit_ln.py` 仅使用 Python 3 标准库，无需安装任何第三方依赖：

```bash
# 常规体检报告
python3 scripts/audit_ln.py path/to/chapter.md

# 严格门禁模式（总分 < 80、存在任意 Tier-1 红线尸词或正文为空时返回退出码 1）
python3 scripts/audit_ln.py path/to/chapter.md --strict

# 输出结构化 JSON（便于集成到脚本或工作流）
python3 scripts/audit_ln.py path/to/chapter.md --json --strict
```

机审覆盖六大维度：
- **Tier-1 红线尸词**（一票否决）：时间/空气凝固、嘴角弧度/眼底神色、抽象情绪涌现、廉价宿命感、欧化美剧腔、客服腔。
- **Tier-2 微动作与生理八股复读**：单项频次上限 + 全篇集群密度双重监控。
- **Tier-3 AI 句式与中文语病**：汇报/论文腔、对称连接词、三连排比、官僚动词、**层叠的「的」**、**被字句堆叠**、**空泛四字词排比**。
- **强行升华尾刀**：识别段尾、场景尾、章尾的总结说教句。
- **日轻版面与节奏**：兼容 `「」`/`『』` 与 `“”` 引号及混用告警、对话占比、160/220 字文字墙、全篇及纯旁白句长变异系数（CV / 爆发差）、感叹号/省略号/破折号滥用。

## 实测对比

仓库内 [examples/demo-contrast-and-sample.md](./examples/demo-contrast-and-sample.md) 提供了完整的原创改造对比与三大流派校准样本，使用 `scripts/audit_ln.py --strict` 实测结果如下：

| 样本 | 字数 | 机审得分 | `--strict` 门禁 | 关键指标 |
| :--- | :---: | :---: | :---: | :--- |
| 反面：AI 味重灾区草稿 | 434 | `26 / 100` (D) | FAIL (exit 1) | 7 处 Tier-1、4 处 Tier-2、章尾升华、434 字单段文字墙 |
| 正面：外科手术精修稿 | 617 | `100 / 100` (S) | PASS (exit 0) | 0 问题、对话占比 40.4%、最长段 54 字、`CV = 0.693` |
| 样本 A：校园毒舌吐槽 | 446 | `100 / 100` (S) | PASS (exit 0) | 0 问题、对话占比 52.0%、`CV = 0.609` |
| 样本 B：异世界轻喜剧 | 458 | `100 / 100` (S) | PASS (exit 0) | 0 问题、对话占比 70.1%、`CV = 0.453` |
| 样本 C：日常微悬疑 | 448 | `100 / 100` (S) | PASS (exit 0) | 0 问题、对话占比 43.3%、`CV = 0.581` |

## 致谢与参考

- 反 AI 克制编辑原则（「保留边界」、避免表演式改稿）与中文语病检查维度参考了 [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh) 与 [blader/humanizer](https://github.com/blader/humanizer)。
- Skill 目录结构遵循 Antigravity / Agent Skills 渐进式披露（Progressive Disclosure）规范。

## License

[MIT](./LICENSE)
