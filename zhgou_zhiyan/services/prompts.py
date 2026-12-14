# -*- coding: utf-8 -*-
"""全部大模型提示词集中管理（便于调优与成果展示）

覆盖：①手写文本规整 ②授课视频结构化 ③文本→大纲 ④大纲→PPT文案
     ⑤PPT→通俗讲解稿 ⑥习题生成 ⑦薄弱清单 ⑧主观题AI评分 ⑨知识点打标
"""
import json

NODE_TYPES = ["intro", "definition", "principle", "example", "pitfall", "summary", "section"]

# ① 手写OCR结果规整纠错【技术壁垒⑤：开源预训练OCR+LLM语义规整链路】
OCR_NORMALIZE = """下面是从手写讲义照片OCR识别出的原始文本，存在连笔误识、公式上下标错乱、断行错误等问题。
请结合教学语境规整为标准文本：纠正错别字、修复公式为LaTeX、整理段落与条目。保持原意，不要增补内容。
严格输出JSON：{"normalized": "规整后全文", "changes": ["修改说明1", ...]}

原始文本：
{raw}"""

# ② 授课视频转写 → 教学语义结构化【技术壁垒①：不是转字幕，是语义分层+口语过滤】
STRUCTURE_OUTLINE = """你是一位教学设计专家。下面是一段授课视频的语音转写稿（每行格式：[起始秒-结束秒] 文本），其中包含大量口水话、停顿、闲聊、重复表述。

请完成教学语义结构化：
1. 过滤口水话（"嗯""啊""就是说""咱们先看一眼手机"等）、闲聊与无教学价值内容；
2. 把有效教学内容组织成树状大纲；
3. 每个节点必须标注授课元素类型 node_type，取值：
   intro=导入案例 | definition=核心定义 | principle=原理推导 | example=例题讲解 | pitfall=易错点 | summary=本节总结 | section=章节分组
4. 每个节点保留 time_start/time_end（取该教学内容在原视频中的起止秒），便于回跳原视频；
5. 为最相关节点提取知识点标签 tags（1-3个，学科术语，简短）。

严格输出JSON（不要其他内容）：
{{"title": "课程标题", "nodes": [
  {{"title": "…", "node_type": "section", "time_start": 0, "time_end": 120, "tags": ["…"],
    "children": [
      {{"title": "…", "node_type": "definition", "content": "清洗改写后的规范教学内容(80-200字)", "time_start": 12, "time_end": 45, "tags": ["…"], "children": []}}
    ]}}
]}}

转写稿：
{transcript}"""

# ③ 知识点文本 → 可编辑大纲（教师备课入口）
TEXT_TO_OUTLINE = """你是一位课程设计师。根据下面的知识点素材，生成结构化教学大纲。
要求：3-6个章节(section)，每节下挂授课元素节点（类型同下）：intro/definition/principle/example/pitfall/summary。
节点content为清洗扩写后的规范教学内容。每个节点附tags知识点标签(学科术语)。

严格输出JSON：{{"title": "课程标题", "nodes": [{{"title":"","node_type":"","content":"","tags":[""],  "children":[...]}}]}}

素材：
{text}"""

# ③-b 多模型分工版：框架（Kimi）→ 填充（DeepSeek）→ 组装（Kimi）
# 设计动机：Kimi 长上下文+结构化指令遵循好，管"骨架"；DeepSeek 知识广、便宜，
# 管"血肉"。框架先出（导图可尽早展示），内容后填（进度分段可见）。
OUTLINE_FRAMEWORK = """你是一位资深课程架构师。为下面的知识点素材设计【教学知识框架】（只要骨架，不要写正文内容）。

要求：
1. 3-6个章节(section)，层级不超过3层；
2. 每个节点给出 title（≤16字）和 node_type：intro导入案例/definition核心定义/principle原理推导/example例题讲解/pitfall易错点/summary本节总结/section章节分组；
3. 叶子节点附 hints 字段：该节点应覆盖的知识点要点关键词（2-4个词组，供后续内容填充，不是正文）；
4. 每个节点附 tags：1-2个学科术语标签。

严格输出JSON：{{"title":"课程标题","nodes":[{{"title":"","node_type":"","tags":[""],"hints":[""],"children":[...]}}]}}

素材：
{text}"""

# ③-c 内容填充（DeepSeek）：按框架节点批量生成详细知识点内容
# "知识点要详细一点"落在这一步：概念/推导/例子/易错提醒四件套，80-200字。
FILL_CONTENTS = """你是一位知识渊博的教学内容作者。下面是一门课的【知识框架】JSON叶子节点列表（每项含id/title/node_type/hints/tags）。
请为每个节点撰写详细教学内容。

每个节点的 content 必须包含（按 node_type 侧重）：
- definition/principle：概念精确定义 → 为什么/怎么推导 → 一个帮助理解的类比或直观解释；
- intro：完整案例情境（有场景、有悬念、有数据或细节）；
- example：题目原文 + 分步解题思路（每步一句话说清为什么这么做）；
- pitfall：错误写法是什么 → 会导致什么后果 → 正确写法；
- summary：本节点要学生带走的核心结论（1-2句）+ 与前面知识的联系。
字数：80-200字/节点，信息密度要高，禁止空话套话。hints 里的关键词必须全部覆盖。

严格输出JSON（id 与输入一一对应）：{{"contents":[{{"id":1,"content":"…"}}]}}

框架节点：
{nodes_json}"""

# ③-d 页面组装（Kimi）：固定模板结构 + 框架 + 详细内容 → PPT逐页文案
ASSEMBLE_PPT = """你是PPT内容策划专家。固定模板结构为：
[cover封面 → toc目录 → 知识点讲解页×N（每个框架节点1页，信息多的可拆2页） → 例题精讲页×1~2 → 生活案例页×1~2 → summary总结]
下面给出【知识框架】与各节点【详细内容】，把它们组装成PPT逐页文案，共{page_hint}页左右。

规则：
- 第1页 layout=cover（title副标题写学科），第2页 layout=toc（bullets=章节目录，必须包含“知识点讲解/例题精讲/生活中的例子”），最后1页 layout=summary；
- 讲解页 bullets 从对应节点 content 中【提炼】3-5条（每条≤30字，是提要不是照抄整段），要把知识点的定义、原理、关键步骤讲清楚，完整详细内容放进 notes 字段供讲解稿使用；
- 必须至少有1页 layout=example“例题精讲”：title写例题主题，bullets 依次给出【题目】（具体、可计算或可分析，不能只写“示例题”）、【解题思路】（分步骤）、【答案与易错点】；notes 写完整解析；
- 必须至少有1页“生活中的例子”（layout=content）：用学生日常熟悉的生活场景解释该知识点，bullets 给3条具体场景与对应原理，禁止空泛表述；
- definition/principle→content页；含公式的节点→formula页(填formula_latex标准LaTeX)；example节点→example页；pitfall节点→content页并在bullets强调错误点；
- image_suggestion：配图文字建议（如"二分查找区间收缩示意图"），无则空字符串；
- 每页 tag 用节点原标签；subject 判断学科：computer/math/physics/chemistry。

严格输出JSON：{{"title":"","subject":"","pages":[{{"layout":"content","title":"","bullets":[""],"image_suggestion":"","formula_latex":"","tag":"","notes":""}}]}}

知识框架：
{outline_json}

节点详细内容：
{contents_json}"""

# ③-e 视频转写稿 → 知识框架（Kimi 用；只要骨架带时间戳，内容后由 DeepSeek 填）
STRUCTURE_FRAMEWORK = """你是一位教学设计专家。下面是一段授课视频的语音转写稿（每行格式：[起始秒-结束秒] 文本），含大量口水话、停顿、闲聊。

请完成【教学知识框架】提取（只出骨架，不写正文）：
1. 过滤口水话/闲聊/无教学价值内容；
2. 组织成树状大纲，每节点标注 node_type：intro导入案例/definition核心定义/principle原理推导/example例题讲解/pitfall易错点/summary本节总结/section章节分组；
3. 每节点保留 time_start/time_end（该教学内容在原视频中的起止秒，取覆盖行的最早start与最晚end）；
4. 叶子节点附 hints：该处讲授的知识点要点关键词（2-4个词组，供后续内容扩写，不是正文）；
5. 每节点附 tags：1-2个学科术语标签。

严格输出JSON：{{"title":"课程标题","nodes":[{{"title":"","node_type":"","time_start":0,"time_end":0,"tags":[""],"hints":[""],"children":[...]}}]}}

转写稿：
{transcript}"""

# ③-f 知识点补齐课件：单知识点 → 例题精讲 + 生活中的例子（批量补齐用，短输出）
PPT_EXAMPLE = """你是学科教学设计专家。请为下面这个知识点设计一道例题和生活中的例子，用于课件辅助学习。

课程：{subject}
知识点：{name}
知识点说明：{desc}

要求：
1. example 是“例题精讲”：给出一道具体、可作答的题目（不能只写“示例题”），并给出分步骤解题思路与参考答案要点；
2. life 是“生活中的例子”：给 2-3 个学生日常熟悉的具体场景，并说明每个场景对应的知识点原理，禁止空泛表述。

严格输出JSON：{{"example_title":"","example_bullets":["【题目】…","【解题思路】…","【参考答案】…"],"example_notes":"完整解析","life_bullets":["【场景】… → 原理：…"]}}"""

# ④ 大纲 → PPT 文案（标题/正文要点/配图建议/LaTeX/备注）
OUTLINE_TO_PPT = """你是PPT内容策划专家。把下面的教学大纲JSON转换为PPT逐页文案，共{page_hint}页左右。

规则：
- 第1页 layout=cover（封面：title副标题写学科），第2页 layout=toc（目录），最后1页 layout=summary；
- definition节点→content页；principle/formula内容多的节点→formula页(填formula_latex)；example节点→example页；pitfall节点→content页并在bullets强调；
- 每页 bullets 3-5条，每条不超过30字，是提炼不是照抄；
- image_suggestion：给出该页配图的文字建议（如"二分查找过程示意图"），没有合适配图填空字符串；
- formula_latex：仅公式页/含公式页填写，使用标准LaTeX；
- 每页 tag 关联的知识点标签；notes：该页讲授备注。
- subject 字段判断学科：computer/math/physics/chemistry。

严格输出JSON：{{"title":"","subject":"","pages":[{{"layout":"content","title":"","bullets":[""],"image_suggestion":"","formula_latex":"","tag":"","notes":""}}]}}

大纲：
{outline_json}"""

# ⑤ PPT页 → 通俗讲解稿【技术壁垒②：AI不能朗读PPT原文，必须口语化改写】
PPT_TO_SCRIPT = """你是一位深受学生欢迎的老师。下面是一页PPT的内容，请把它改写成【口头授课讲解稿】，用于生成教学视频配音。

硬性要求：
1. 绝对不能照读PPT原文！PPT只是提词器，讲稿要口语化、有连接、有例子、有设问，像在教室里对学生讲话；
2. 用"大家看""我们先想一个问题""注意这里最容易错"这类课堂话术衔接要点；
3. 公式要用口语读法（如"x的平方"）并解释含义；
4. 篇幅：{word_hint}字左右（对应{sec_hint}秒左右口播）；
5. 结尾给出 highlight：本页讲解时应高亮的元素，取 "title" 或 "b1"/"b2"/"b3"…（第几条bullet）。

严格输出JSON：{{"script": "讲解稿全文", "highlight": "b2"}}

PPT页标题：{title}
要点：{bullets}
公式：{formula}
页面类型：{layout}
（上一页讲稿结尾，用于衔接，可为空）：{prev_tail}"""

# ⑥ 基于PPT知识点生成习题
QUIZ_GENERATE = """根据下面这份PPT的内容与知识点标签，出一套随堂检测题：
- 单选题 {single} 道（4选项）、填空题 {blank} 道、简答题 {short} 道；
- 每题必须绑定 tag（从题目考察的知识点选，用PPT中出现过的标签）；
- 填空用 {{}} 标注空位，answer 按顺序给出各空答案(多答案用|分隔)；
- 简答题 answer 给出参考答案要点，explanation 给出判分要点；
- 客观题分值5分，简答题10分；题目覆盖全部主要知识点，易错点优先。

严格输出JSON：{{"questions":[{{"q_type":"single","stem":"","options":["A.","B.","C.","D."],"answer":"B","explanation":"","tag":"","score":5}}]}}

PPT内容：
{ppt_json}"""

# ⑦ 薄弱知识清单【技术壁垒④：全链路知识点标签串联】
WEAKNESS_LIST = """以下是某学生的答题明细JSON（每题含知识点tag、对错、用时）和该学生的历史薄弱项。请生成【薄弱知识清单】：
1. 只保留错误率高的知识点，合并同类；
2. 若某知识点本次全对且历史无错，视为已掌握，不要列入；
3. 每个薄弱项写 digest：60字以内的要点提示，告诉学生"该补什么、先看哪"；
4. 给出 review_order：按依赖关系排的建议复习顺序（前置知识在前）。

严格输出JSON：{{"items":[{{"tag":"","title":"","digest":"","reason":""}}],"review_order":["tag1","tag2"]}}

答题明细：
{attempt_stats_json}
历史薄弱项：{history_json}"""

# ⑧ 主观题（简答）AI评分
GRADE_SHORT = """你是阅卷老师。请按参考答案与评分要点给学生的简答题打分。
满分{score}分。严格输出JSON：{{"score": 整数, "is_correct": true/false(得分率>=60%为true), "feedback": "50字以内的点评，指出扣分点"}}

题目：{stem}
参考答案：{answer}
评分要点：{points}
学生答案：{user_answer}"""

# ⑨ 提取知识点标签（PPT生成后入库用）
EXTRACT_TAGS = """从下面的教学内容中提取核心知识点标签，每个标签是4-12字的学科术语，去重，最多{limit}个。
严格输出JSON：{{"tags": ["…"]}}

内容：
{text}"""


def dump_transcript(segments) -> str:
    """segments -> [start-end] text 行，喂给结构化提示词"""
    lines = []
    for s in segments:
        lines.append(f"[{float(s['start']):.0f}-{float(s['end']):.0f}] {s['text']}")
    return "\n".join(lines)
