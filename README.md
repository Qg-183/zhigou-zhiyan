# 智构知演 · 双向闭环教学内容生成平台

> Django + Vue 3 全栈 · 教师/学生/管理三端闭环 · 3D 吉祥物「知麟」 · 在线 API 与全离线双模式

---

## 一、系统概述

把「备 — 教 — 学 — 练 — 评」组织成可追溯的闭环：教师把知识点或授课视频交给 AI 流水线，产出大纲、PPT、讲解视频与习题；学生在讲解视频、习题、手写笔记之间沉淀个人薄弱清单，再把学会的讲出来；平台统一管理资源、任务与学情。

### 1. 三条闭环

- **主线1（教师主动备课）**：知识点文本/手写讲义 → AI大纲 → AI PPT → 通俗讲解稿 → 时序对齐讲解视频 → 习题 → 薄弱知识清单 → 学生费曼输出（自主生成PPT+视频）
- **主线2（授课视频二次备课）**：上传讲师视频 → Whisper转写 → 教学语义结构化 → 向量库检索配套资料 → AI PPT → 全新通俗讲解视频
- **主线3（知识图谱闭环 Luna）**：AI 多信号召回→LLM判边→破环/约简→连通缝合→分层布局自动连完所有线 → 教师只审阅修订 → 一键同步给学生 → 学生按掌握度查看与补强

### 2. 三个端

| 端 | 角色 | 页面与能力 |
|---|---|---|
| 教师端 | teacher | 教师仪表盘、课程管理、PPT 生成、知识点备课、授课视频解析、PPT 在线编辑、视频生成配置、习题管理与批改、班级学情看板、知识图谱、内容审查、批量微课、答疑审核、资源素材库 |
| 学生端 | student | 学生首页（学习闭环）、课程知识图谱、视频学习、习题作答、薄弱知识清单、手写笔记识别、我的作品、我的答疑 |
| 管理端 | admin | 管理后台、学情总览、资源素材库、任务中心（队列进度与失败重试）、知识图谱审阅 |

### 3. AI 侧组成

- **5-Agent 协同引擎**：Luna（知识图谱）、Verity（内容校验）、Prism（Manim 板书）、Sage（测评诊断）、Juno（后台微课），按确定性流程编排，进度在任务中心可见
- **AI 助手**：任意页面右下角的悬浮问答，按登录角色调整回答口径（「结论 → 解析 → 例子」），知识点提问带出处
- **3D 吉祥物「知麟」**：三端各一只，登录页招手欢迎，登录后常驻右下角并按角色换动作（详见第三节）

### 4. 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Django 4.2（DRF 风格视图层），SQLite 单文件（默认）/ MySQL 可切 |
| 前端 | Vue 3 + Vite + Element Plus + Pinia + ECharts，Django 单端口直出构建产物 |
| AI 能力 | DeepSeek / Kimi / Qwen（在线），Ollama（离线）；Whisper ASR、PaddleOCR、EdgeTTS / CosyVoice、python-pptx、Manim、FFmpeg |
| 检索 | Chroma 本地向量库（持久化目录 `data_store/chroma`） |

---

## 二、目录结构

```
智构知演平台/                        ← Django 项目根（manage.py 所在目录）
├── manage.py                        # Django 管理入口（migrate / runserver）
├── zhgou_zhiyan/                    # Django 项目包（与项目同名的 startproject 包）
│   ├── __init__.py
│   ├── settings.py                  # 项目设置
│   ├── urls.py                      # 总路由（挂载 /api）
│   ├── wsgi.py / asgi.py
│   ├── core/                        # 共享配置、数据库适配、任务队列
│   └── services/                    # 大模型、OCR、PPT、TTS、视频生成等业务服务
├── api/                             # Django 应用
│   ├── apps.py / models.py          # 应用配置与数据模型
│   ├── migrations/                  # 数据库迁移
│   ├── urls.py                      # /api 接口路由，由项目总路由挂载
│   └── views/                       # 按功能组织的视图（auth、ppts、lectures 等）
├── data_store/                      # 本地运行数据（SQLite 数据库、上传素材、生成文件）
├── frontend/                        # Vue 3 前端
│   ├── package.json / vite.config.js / index.html
│   ├── src/
│   │   ├── router/ stores/ api/     # 路由守卫(角色隔离)/Pinia/axios封装(含分片上传)
│   │   ├── layouts/MainLayout.vue
│   │   ├── components/              # OutlineTree/TaskProgress/PptPreview/Katex/AiAssistant/MascotBuddy
│   │   ├── utils/mascotLoader.js    # 吉祥物按需加载（WebGL 不可用时回退 2D）
│   │   ├── styles/theme.scss        # 深蓝科技教育风全局主题
│   │   └── views/
│   │       ├── Login.vue            # 登录 / 注册（左侧 3D 吉祥物，按角色切换）
│   │       ├── teacher/             # 教师端 13 页：仪表盘、课程、PPT 生成、备课、视频解析、PPT 编辑、视频生成、习题、学情看板、图谱、审查、微课、答疑审核
│   │       ├── student/             # 学生端 8 页：首页、图谱、视频学习、做题、薄弱清单、手写识别、作品、答疑
│   │       ├── admin/               # 管理端：Console 后台 + Overview 学情总览
│   │       ├── Resources.vue        # 资源素材库（教师 / 管理）
│   │       └── Tasks.vue            # 任务中心（管理，队列与重试）
│   ├── public/                      # mascot.js（3D 吉祥物渲染器）、mascot2d.js、three.min.js、mascot3d/（三端模型与贴图）、mascot/*.png
│   └── dist/                        # 构建产物，Django 单端口直出
├── 3D教育问答机器人/                 # 吉祥物独立工程：三视图抠图 → 3D 建模脚本（tools/）、演示页、悬浮问答挂件
├── tools/                           # 本地工具环境（Manim 等）
├── requirements-online.txt          # 在线API模式
├── requirements-offline.txt         # 全离线本地模式
├── .env.example                     # 复制为 .env 后填写
└── README.md
```

---

## 三、快速启动（在线API模式）

### 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | ≥ 3.10 | 推荐 Anaconda |
| Node.js | ≥ 18 | 仅开发前端时需要 |
| MySQL | ≥ 8.0 | 可选；默认 SQLite 免装 |
| FFmpeg | 任意 | 加入 PATH，视频处理必须 |

### Step 0 — 最短路径（不装 Node，用仓库自带的 dist 直接跑）

```bash
git clone https://gitee.com/QuiteGlow/zhgou-zhiyan.git
cd zhgou-zhiyan
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-online.txt

copy .env.example .env      # Windows；macOS/Linux 用 cp .env.example .env
python manage.py migrate    # 首次自动建 data_store/ 与数据表
python manage.py runserver
```

打开 http://127.0.0.1:8000 就能登录。前端已构建在 `frontend/dist`，由 Django 单端口直出，登录页与登录后都有 3D 吉祥物。

仓库**不含** `data_store/`（166 MB 运行数据与上传素材，涉及隐私），克隆后是干净空库：

- 首次启动时 `api/apps.py` 自动写入 4 个演示账号（见下方账号表），不用手工建
- `LLM_API_KEY` 留空也能登录、浏览界面；AI 大纲 / PPT / 讲解视频等生成功能需填一个 DeepSeek Key
- 想连 MySQL：`.env` 里改 `DB_BACKEND=mysql` 并填连接信息，再执行 `migrate`

### Step 1 — 数据库（分步版，与 Step 0 等价）

```bash
# 以下命令均在项目根目录（manage.py 所在目录）执行
# 默认 DB_BACKEND=sqlite：单文件 data_store/zhgou_zhiyan.db，开箱即用
# 切 MySQL 时在 .env 写 DB_BACKEND=mysql 并填连接信息
# 建表统一走 Django 迁移（数据模型位于 api/models.py）
python manage.py migrate
```

### Step 2 — 后端（分步版，与 Step 0 等价）

```bash
# 项目根目录执行
pip install -r requirements-online.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env，至少填这一项（在线模式必须）：
#   LLM_API_KEY=sk-你的DeepSeek密钥

# 启动（默认端口8000，与前端 vite proxy 对齐）
python manage.py runserver 0.0.0.0:8000 --noreload
```

验证：http://127.0.0.1:8000/api/health 返回 JSON；
异步链路（LLM→TTS→视频合成）由进程内任务 worker 执行，进度走 /api/tasks 轮询/SSE。

### Step 3 — 前端（只在要改界面时才需要）

> 仓库自带构建好的 `frontend/dist`，只想运行可直接用 Step 0；下面这步用于二次开发。

```bash
cd frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5173，用演示账号登录：

| 账号 | 密码 | 角色 |
|---|---|---|
| teacher01 | teach-demo-2026 | 教师 |
| student01 | learn-demo-2026 | 学生（张小明 / 计算机2301） |
| student02 | learn-demo-2026 | 学生（李小红 / 计算机2301） |
| admin | admin-demo-2026 | 管理员 |

### 系统吉祥物「知麟」

三端各一只 3D 吉祥物（教师：学院风小礼服；学生：卫衣 + 耳机；管理：发光科技外套），按三视图 1:1 重建为网格模型，带招手、欢呼、点头、审批等动作。

| 位置 | 表现 |
|---|---|
| 登录页（左侧视觉区） | 三端各一只，随右侧角色卡片切换；循环播放该角色的「欢迎使用」招手动作（学生端快速挥手 → 欢呼跳起，教师端慢速挥手 → 点头致意，管理端挥手 → 审批通过） |
| 登录后（右下角） | 常驻 3D 吉祥物，随登录角色自动换装；每 9~16 秒自己换一个该角色的专属动作，提问时思考、回答时讲解、答对时欢呼；点一下展开问答面板，面板标题栏显示吉祥物头像 |

- 渲染脚本与素材在 `frontend/public/`：`mascot.js`（3D 网格渲染器）、`mascot2d.js`（WebGL 不可用时的 2D 精灵回退）、`three.min.js`、`mascot3d/`（三端网格 `.bin` + 三向贴图 `.webp`）、`mascot/*.png`（2D 素材与头像）
- 前端按需加载（登录页、登录后各自首次挂载时），加载失败不影响页面功能
- 建模脚本、逐页源码与素材核对脚本见同项目 `../3D教育问答机器人/`

---

## 四、全离线本地模式（无外网环境）

### 1. 大模型 → Ollama

```bash
# 安装 Ollama：https://ollama.com
ollama pull qwen2.5:7b
ollama serve   # 默认11434端口
```

`.env` 修改：
```
LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:7b
EMBED_MODE=hash          # 或 ollama（需 ollama pull mxbai-embed-large）
```

### 2. TTS → CosyVoice 本地推理

```bash
git clone --recursive https://github.com/FunAudioLLM/CosyVoice.git
cd CosyVoice && pip install -e .
# 从 ModelScope 下载模型权重 iic/CosyVoice2-0.5B 放到 models/CosyVoice2-0.5B
```

`.env` 修改：
```
TTS_MODE=cosy
COSY_MODEL_DIR=models/CosyVoice2-0.5B
```

> 来不及装 CosyVoice 时保留 `TTS_MODE=edge`（EdgeTTS 免费无需Key），可按需说明离线切换方案。

### 3. 手写模型说明（重点能力）

**基础版（推荐）**：直接使用 PaddleOCR 官方开源**手写预训练权重**，开箱即用，**不需要从零训练**。
学生端「手写笔记识别」页已内置三段式模型优化链（全部本地运行）：
1. **优化①图像增强**：OpenCV 缩放/去阴影/双边滤波，显著提升拍照讲义识别输入质量；
2. **优化②逐行修正**：OCR 逐行输出置信度+手写行子图，低置信度标红，学生对照原图修正；
3. **优化③微调数据飞轮**：学生"改过的行≠识别原文"自动沉淀为 (子图→正确文本) 标注样本，
   样本池 ≥ `OCR_MIN_SAMPLES_FOR_FINETUNE`（默认50）可**一键本地微调** rec 模型
   （`ocr_finetune` 异步任务，微调 ≠ 从零训练，仍从官方预训练权重出发只跑2个epoch），
   完成后新权重自动写入 `.env.runtime` 并热加载——**越用越准**。

启用一键微调（可选，不配置不影响识别与样本积累）：
```bash
git clone https://github.com/PaddlePaddle/PaddleOCR D:/PaddleOCR
# .env 填入：PADDLEOCR_HARNESS=D:/PaddleOCR
```

配置 `.env`：`OCR_HANDWRITE_MODEL=models/my-hw-finetune`

**核心优化手段**：OCR 原始识别 → LLM 语义规整纠错 → 低置信度弹窗人工修正，
三段式降低对识别精度的硬性要求，不是把 OCR 练到完美。

### 4. 离线预下载清单

| 资源 | 位置 | 说明 |
|---|---|---|
| faster-whisper 权重 | `~/.cache/huggingface/` | 首次运行自动下载，离线需预下载 |
| PaddleOCR 模型 | `~/.paddleocr/` | 首次运行自动下载 |
| FFmpeg | 系统 PATH | 视频抽音/合成必须 |
| LaTeX（可选） | MiKTeX/TeXLive | Manim 公式板书需要，缺失自动降级文本板书 |

---

## 五、外部API vs 本地运行（部署说明）

| 能力 | 运行方式 |
|---|---|
| **大模型**（大纲/PPT文案/讲稿/出题/评分） | 在线：DeepSeek API（仅需一个Key）；离线：Ollama Qwen2.5 |
| **EdgeTTS** 配音 | 在线免费接口（无需Key）；离线：CosyTTS |
| **Pexels 配图**（可选） | 外部API，不接入时仅保留配图建议文字 |
| Whisper 语音转写 | 🖥 本地，无API |
| PaddleOCR 手写识别 | 🖥 本地，无API |
| python-pptx PPT渲染 | 🖥 本地库，无API |
| Manim 板书动画 | 🖥 本地，无API |
| FFmpeg 视频合成 | 🖥 本地工具，无API |
| Chroma 向量检索 | 🖥 本地持久化，无API |
| MySQL 数据存储 | 🖥 本地，无API |

---

## 六、技术壁垒（写入代码注释，设计要点）

1. **教学语义结构化**（`prompts.py STRUCTURE_OUTLINE`）：不是转字幕，区分导入案例/核心定义/原理/例题/易错点/总结六类授课元素，过滤口水话。
2. **PPT与视频强时序对齐**（`video_service.build_page_clip`）：讲解稿是通俗改写不读原文；storyboard `[{page_no, start_sec, end_sec, highlight}]` 驱动逐条渐显动画，播放器 `@timeupdate` 同步翻页。
3. **双向闭环**（`handlers.h_work_generate`）：学生薄弱清单 → 复用模块3/4管道生成专属讲解视频，教师端查看点评。
4. **知识点标签全链路串联**（`knowledge_tags`表 + `weakness_items.related_*`）：视频节点/PPT页/习题/清单统一 tag_id，精准定位盲区并双向跳转。
5. **手写识别四段式优化**（`ocr_service.py + hw_notes.py + ocr_finetune任务`）：OpenCV图像增强 + 开源预训练OCR逐行置信度 + LLM语义规整 + 学生修正沉淀样本**一键微调热加载（数据飞轮，越用越准）**，全程无需从零训练。
6. **学科图谱零孤立自动连通**（`graph_service.py`）：多源加权召回 + LLM 判边 + Tarjan 破环 + 传递约简 + 并查集分量缝合，任何学科建图后连通分量恒为 1；教师修订与删除具备优先级记忆，AI 重建不覆盖、不复活。

---

## 七、已验证（当前 Django 4.2 单栈实测）

```bash
# 项目根目录执行
python manage.py check                                # 0 issues
python manage.py migrate                              # 迁移至最新
python -c "import os,django; os.environ.setdefault('DJANGO_SETTINGS_MODULE','zhgou_zhiyan.settings'); django.setup(); import api.urls as u; print(len(u.urlpatterns))"
# /api 路由数（以实际输出为准）

python -c "import os,django; os.environ.setdefault('DJANGO_SETTINGS_MODULE','zhgou_zhiyan.settings'); django.setup(); from zhgou_zhiyan.core.task_queue import task_handlers; print(len(task_handlers), sorted(task_handlers))"
# 17 类异步任务处理器全部注册：
# ask_generate / clip_render / grade_short / juno_batch_micro / juno_micro_lesson /
# lecture_generate / lecture_regen_page / luna_graph_build / ocr_finetune / ppt_generate /
# quiz_generate / structure / transcribe / verity_review / video_compose /
# weakness_rebuild / work_generate
```

> 建表统一由 `python manage.py migrate` 完成（模型位于 `api/models.py`）。

## 八、Luna 知识图谱（AI 自动连完所有线）

- **算法流水线**（`zhgou_zhiyan/services/graph_service.py`）：向量语义 0.6 + 大纲/PPT/习题共现 0.3 + 认知层级先验 0.1 召回候选 → LLM 分批判边 → Tarjan SCC 破环 → 传递约简 → 弱连通分量桥接（LLM + 算法兜底）→ 最长路径分层 + 重心排序输出 `layer/x/y`，保证 `components=1、isolated=0`。
- **教师只审阅**：连线可改类型/反转方向/删除；删除记入黑名单，AI 重建不覆盖教师修订、不复活教师已删除边；节点可微调认知层级、难度、课标与定义。
- **难度配色**：教师端默认按 `difficulty` 四级着色（绿 <35% / 蓝 35~55% / 橙 55~75% / 红 ≥75%），可切换按认知层级；学生端默认按掌握度四色（薄弱/巩固中/已掌握/未测评），可切换按难度。
- **草稿/发布隔离**：教师改的是工作区实时数据；点击「同步给学生」冻结为 `KnowledgeGraphSnapshot`（递增版本、置 active），学生端只读最新已同步快照，并叠加个人 `mastery_theta` 与推荐学习节点。

## 九、模块4升级：页级片段缓存 + 增量合成

讲解视频从"整片一次渲完"升级为**页级片段三件套 + 内容寻址缓存**：

- **三件套**：每页 `video.mp4`(无声画面,1080p/30fps) + `audio.wav`(配音,44.1k/16bit/mono) + `subtitle.json`(页内句区间，实测时长非字数均分)，存 `data_store/clips/<key前2位>/<key>/`
- **内容寻址**：`segment_key = sha256(规范化模板/角色/标题/要点/公式/高亮/讲稿/音色/语速/画幅)`；页码、上传人、任务ID不进键——同内容必同键，跨课程直接复用
- **增量合成**：改一页只重渲那一页，其余从缓存拼接；画面 concat + 整轨两遍 loudnorm 归一(-14 LUFS/≤-1dBTP) 后统一混音
- **并发互斥**：`segment_render_lock` 主键锁，同 key 并发只渲一次，超时5分钟可抢占；渲染失败不留半成品缓存
- **统计**：整片/全局两级复用率、节省渲染耗时、跨课程复用次数（教师仪表盘3卡 + 管理后台片段缓存页 + `GET /api/videos/cache/stats`）
- **前端**：片段复用面板（生成前预估）、按页进度列表（失败单页重试）、成片按页缩略跳转+按页重渲

## 十、许可证

本项目采用 MIT 许可证，详见根目录 `LICENSE`。可自由使用、修改、分发与商用，保留版权与许可声明即可。吉祥物「知麟」的形象与三端 3D 模型为本项目原创资产，转载时请注明来源。

