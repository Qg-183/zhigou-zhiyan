# -*- coding: utf-8 -*-
"""异步任务处理器：把服务层串成完整业务流水线（模块2/3/4/5/6/7核心逻辑）

每个 handler(ctx, payload) 对应一种 task_type：
  transcribe        视频→字幕（模块2前半）
  structure         字幕→教学语义结构化大纲（模块2后半，壁垒①）
  ppt_generate      大纲/文本/清单→PPT文案→python-pptx渲染→打标入向量库（模块3）
  lecture_generate  PPT→通俗讲解稿→分句TTS→分页动画视频→板书→FFmpeg合成（模块4，壁垒②）
  quiz_generate     PPT→习题（模块5）
  grade_short       简答题AI评分（模块5）
  weakness_rebuild  聚合答错→LLM精简→薄弱清单（模块6，壁垒④）
  work_generate     学生费曼作品：清单→PPT→视频（模块7，壁垒③）
"""
import json

from zhgou_zhiyan.core.database import db_session   # Django ORM 适配会话
from zhgou_zhiyan.core.models import (Asset, VideoTranscript, VideoOutline, VideoOutlineNode,
                             PPT, PPTPage, Lecture, LecturePage, Quiz, QuizQuestion,
                             QuizAttempt, AttemptItem, WeaknessItem, StudentWork,
                             KnowledgeTag, KnowledgeRelation, ResourceItem, User,
                             LessonVideo, SegmentReuseLog)
from zhgou_zhiyan.core.task_queue import register, submit, TaskCancelled
from zhgou_zhiyan.core.utils import file_url, size_of
from zhgou_zhiyan.services import (llm_client, prompts, whisper_service, pptx_service,
                          tts_service, video_service, vector_service)


# ============================ 公共小工具 ============================

def _get_tag(db, name: str, subject: str = "计算机") -> KnowledgeTag:
    """知识点标签 取或建（全链路串联索引，壁垒④）"""
    name = (name or "").strip()[:100] or "未分类"
    tag = db.query(KnowledgeTag).filter(KnowledgeTag.name == name,
                                        KnowledgeTag.subject == subject).first()
    if not tag:
        tag = KnowledgeTag(name=name, subject=subject)
        db.add(tag)
        db.commit()
        db.refresh(tag)
        doc_id = vector_service.register_tag(tag.id, tag.name, tag.subject)
        tag.chroma_id = doc_id
        db.commit()
    return tag


def _flatten(nodes, out=None):
    out = [] if out is None else out
    for n in nodes:
        out.append(n)
        _flatten(n.get("children") or [], out)
    return out


def _outline_to_dict(db, outline_id: int) -> dict:
    """DB节点树 → 嵌套dict（喂提示词/前端）"""
    nodes = db.query(VideoOutlineNode).filter(
        VideoOutlineNode.outline_id == outline_id).order_by(
        VideoOutlineNode.sort_no).all()
    by_id = {n.id: {"id": n.id, "title": n.title, "node_type": n.node_type,
                    "content": n.content, "hints": n.hints_json or [],
                    "time_start": n.time_start,
                    "time_end": n.time_end,
                    "tag": (db.get(KnowledgeTag, n.tag_id).name if n.tag_id else ""),
                    "children": []} for n in nodes}
    roots = []
    for n in nodes:
        item = by_id[n.id]
        if n.parent_id and n.parent_id in by_id:
            by_id[n.parent_id]["children"].append(item)
        else:
            roots.append(item)
    return roots


def _save_tree(db, outline_id: int, nodes: list, parent_id=None, seq=0,
               subject="计算机"):
    """递归落库大纲树（同时给节点打标签）。
    hints_json：Kimi框架阶段产出的知识点关键词，随节点落库，
    供内容填充阶段按 id 对位、并供前端导图显示'该讲哪些点'。"""
    for i, n in enumerate(nodes):
        node = VideoOutlineNode(
            outline_id=outline_id, parent_id=parent_id, sort_no=i,
            node_type=n.get("node_type", "section") if n.get("node_type")
            in prompts.NODE_TYPES else "section",
            title=str(n.get("title", ""))[:250],
            content=str(n.get("content", "")),
            hints_json=list(n.get("hints") or [])[:6],
            time_start=float(n.get("time_start", 0) or 0),
            time_end=float(n.get("time_end", 0) or 0))
        tag_names = n.get("tags") or ([n["tag"]] if n.get("tag") else [])
        db.add(node)
        db.flush()
        if tag_names:
            node.tag_id = _get_tag(db, tag_names[0], subject).id
        _save_tree(db, outline_id, n.get("children") or [], node.id, i, subject)
    return len(nodes)


def _register_resource(db, res_type, ref_id, name, owner_id, subject="",
                       tag_id=None, file_path=""):
    db.add(ResourceItem(res_type=res_type, ref_id=ref_id, name=name,
                        owner_id=owner_id, subject=subject, tag_id=tag_id,
                        file_path=file_path,
                        size_bytes=size_of(file_path) if file_path else 0))


# ============================ 模块2：视频解析 ============================

@register("transcribe")
def h_transcribe(ctx, payload):
    """教师视频导入语音转文字。双通道：
    ASR_PROVIDER=qwen（默认）→ 千问ASR在线API；未配Key或失败自动回退本地whisper。
    ASR_PROVIDER=whisper → 本地faster-whisper（全离线模式）。"""
    asset_id = payload["asset_id"]
    with db_session() as db:
        asset = db.get(Asset, asset_id)
        from zhgou_zhiyan.services import qwen_asr_service
        provider = settings.ASR_PROVIDER
        if provider == "qwen" and not settings.QWEN_API_KEY:
            provider = "whisper"          # 缺Key静默降级，不打断流程
        if provider == "qwen":
            ctx.update(4, "千问ASR在线转写…")
            try:
                result = qwen_asr_service.transcribe(
                    asset.file_path,
                    progress_cb=lambda p, s: _safe_update(ctx, p * 0.9, s))
            except Exception as e:
                # 在线失败不炸链路：回退本地whisper（演示机断网同样命中这里）
                ctx.update(4, f"千问ASR失败({type(e).__name__})，回退本地Whisper…")
                result = whisper_service.transcribe(
                    asset.file_path,
                    progress_cb=lambda p, s: _safe_update(ctx, p * 0.9, s))
        else:
            result = whisper_service.transcribe(
                asset.file_path,
                progress_cb=lambda p, s: _safe_update(ctx, p * 0.9, s))
        tr = VideoTranscript(asset_id=asset_id, srt_path=result["srt_path"],
                             segments_json=result["segments"],
                             avg_confidence=result["avg_confidence"])
        db.add(tr)
        db.commit()
        db.refresh(tr)
        _register_resource(db, "video", asset_id, asset.title, asset.owner_id,
                           file_path=asset.file_path)
        db.commit()
        return {"transcript_id": tr.id, "segments": len(result["segments"]),
                "avg_confidence": result["avg_confidence"]}


def _safe_update(ctx, p, s):
    """内部进度回调：先检查取消再上报"""
    ctx.check_cancelled()
    ctx.update(p, s)


@register("structure")
def h_structure(ctx, payload):
    """教学语义结构化 —— 多模型分工两段式：
    ①知识框架（Kimi，role=framework）：只出骨架+类型+时间戳+关键词hints
    ②详细内容填充（DeepSeek，role=content）：按框架叶子批量写80-200字正文
    ——框架先落库可立刻出知识导图，填充作为进度第二段，用户全程可见。
    视频转写走 STRUCTURE_FRAMEWORK（带时间戳回链）；文本/手写走 OUTLINE_FRAMEWORK。"""
    with db_session() as db:
        outline = db.get(VideoOutline, payload["outline_id"])
        is_video = bool(outline.transcript_id)
        if is_video:   # 视频路径：读转写稿
            tr = db.get(VideoTranscript, outline.transcript_id)
            transcript_text = prompts.dump_transcript(tr.segments_json or [])
        else:          # 文本路径：知识点文本/手写规整文本
            asset = db.get(Asset, outline.asset_id)
            transcript_text = asset.content or ""

        # —— 第一段：Kimi 生成知识框架（骨架，不含正文）——
        ctx.update(8, "Kimi 生成知识框架…")
        sys = llm_client.SYS_TEACH
        if is_video:
            user = prompts.STRUCTURE_FRAMEWORK.format(transcript=transcript_text[:24000])
        else:
            user = prompts.OUTLINE_FRAMEWORK.format(text=transcript_text[:16000])
        data = llm_client.chat_json(sys, user, max_tokens=6000, role="framework")
        ctx.check_cancelled()
        ctx.update(30, "保存知识框架（导图已可查看）…")

        if outline.title in ("", None) or not is_video:
            outline.title = data.get("title", outline.title) or outline.title
        nodes = data.get("nodes", [])
        flat = _flatten(nodes)
        _save_tree(db, outline.id, nodes, subject=outline.subject or "计算机")
        outline.node_count = len(flat)
        outline.type_stats = {}
        for n in flat:
            t = n.get("node_type", "section")
            outline.type_stats[t] = outline.type_stats.get(t, 0) + 1
        # 框架先 commit：前端此刻已能拉导图（content 暂空，填充后再刷新）
        db.commit()
        # 退出 with 块后 ORM 实例 detached，跨段只传标量（踩过的坑）
        oid, otitle = outline.id, outline.title

    # —— 第二段：DeepSeek 按叶子节点填充详细内容 ——
    ctx.update(45, "DeepSeek 填充知识点详细内容…")
    with db_session() as db:
        leaves = (db.query(VideoOutlineNode)
                  .filter(VideoOutlineNode.outline_id == oid)
                  .order_by(VideoOutlineNode.id).all())
        leaf_list = [{"id": n.id, "title": n.title,
                      "node_type": n.node_type,
                      "hints": n.hints_json or [],
                      "tag": (db.get(KnowledgeTag, n.tag_id).name if n.tag_id else "")}
                     for n in leaves if not n.content]
        filled = 0
        if leaf_list:
            # 分批喂（每批≤14节点）防 max_tokens 截断；失败批次跳过不阻断
            for i in range(0, len(leaf_list), 14):
                ctx.check_cancelled()
                batch = leaf_list[i:i + 14]
                try:
                    got = llm_client.chat_json(
                        sys, prompts.FILL_CONTENTS.format(
                            nodes_json=json.dumps(batch, ensure_ascii=False)[:6000]),
                        max_tokens=8000, role="content")
                    by_id = {int(c["id"]): c.get("content", "")
                             for c in got.get("contents", []) if c.get("id") is not None}
                    for n in leaves:
                        if n.id in by_id and by_id[n.id]:
                            n.content = by_id[n.id][:800]
                            filled += 1
                except Exception:
                    pass   # 单批失败不影响其余（框架已可用，填充尽力而为）
                ctx.update(45 + int(35 * min(i + 14, len(leaf_list)) / len(leaf_list)),
                           f"DeepSeek 填充知识点内容 {filled}/{len(leaf_list)}…")
        db.commit()

        # 素材入向量库（用落库后节点，有自增id）。
        db_nodes = db.query(VideoOutlineNode).filter(
            VideoOutlineNode.outline_id == oid).all()
        tag_names = {t.id: t.name for t in db.query(KnowledgeTag).all()}
        for n in db_nodes:
            if n.content:
                vector_service.register_material(
                    "outline_node", str(n.id), n.title, n.content,
                    subject="通用",
                    tag=tag_names.get(n.tag_id or -1, ""))
        db.commit()
        ctx.update(88, "检索配套教学资料…")
        _enrich_outline(db, oid)
        o = db.get(VideoOutline, oid)   # 第二段会话内重新取（跨段不传对象）
        db.commit()
        return {"outline_id": oid, "node_count": o.node_count, "title": o.title}


def _enrich_outline(db, outline_id: int):
    """向量库检索配套资料富化节点（模块9→模块2回灌）"""
    nodes = db.query(VideoOutlineNode).filter(
        VideoOutlineNode.outline_id == outline_id).all()
    for n in nodes[:12]:
        q = f"{n.title} {n.content}"[:200]
        hits = vector_service.search(q, top_k=3)
        refs = [{"title": h["meta"].get("title", ""), "text": h["text"][:180],
                 "score": h["score"], "kind": h["meta"].get("kind", "")}
                for h in hits if h["score"] > 0.35][:2]
        if refs:
            n.refs_json = refs


# ============================ 模块3：PPT生成 ============================

@register("ppt_generate")
def h_ppt_generate(ctx, payload, db=None):
    """输入：outline_id 或 asset_id(文本) 或 weakness_ids(学生作品)
    输出：LLM页面文案 + 真实pptx + 标签入库"""
    own = db is None
    if own:
        db = db_session().__enter__()
    try:
        ctx.update(8, "整理素材…")
        owner_id = payload["owner_id"]
        owner = db.get(User, owner_id)
        is_student = payload.get("owner_role") == "student"
        src_tag_id = int(payload.get("tag_id") or 0)   # 由知识点直接生成时，页面统一挂到该知识点

        # 课程归属：前端显式传 course > 源知识点所属课程 > 大纲所属课程
        course_subject = (payload.get("course") or "").strip()
        if not course_subject and src_tag_id:
            t0 = db.get(KnowledgeTag, src_tag_id)
            course_subject = (t0.subject if t0 else "") or ""
        if not course_subject and payload.get("outline_id"):
            o0 = db.get(VideoOutline, payload["outline_id"])
            course_subject = (o0.subject if o0 else "") or ""

        # —— 拆框架与详细内容（多模型组装输入）——
        # outline 树在 structure 任务里已两级就绪：骨架(Kimi)+详细content(DeepSeek)；
        # 此处把 content 摘出来单独喂给组装提示词，并在框架节点上挂 nid 对位引用。
        def _split(tree):
            fr, contents = [], {}
            seq = [0]
            def walk(nodes, out):
                for n in nodes:
                    f = {"title": n["title"], "node_type": n["node_type"],
                         "tag": n.get("tag", ""), "children": []}
                    if n.get("content"):
                        nid = seq[0]; seq[0] += 1
                        f["nid"] = nid
                        contents[str(nid)] = {
                            "title": n["title"], "content": n["content"][:700]}
                    out.append(f)
                    walk(n.get("children") or [], f["children"])
            walk(tree, fr)
            return fr, contents

        outline_id = payload.get("outline_id")
        asset_id = payload.get("asset_id")
        if outline_id:
            outline = db.get(VideoOutline, payload["outline_id"])
            tree = _outline_to_dict(db, outline.id)
            framework, contents = _split(tree)
        elif payload.get("weakness_ids"):
            items = db.query(WeaknessItem).filter(
                WeaknessItem.id.in_(payload["weakness_ids"])).all()
            framework = [{"title": it.title or "知识点", "node_type": "definition",
                          "nid": i, "children": []} for i, it in enumerate(items)]
            contents = {str(i): {
                "title": it.title or "知识点",
                "content": ((it.student_note + "\n") if it.student_note else "") + it.digest}
                for i, it in enumerate(items)}
            outline_id = asset_id = None
        else:
            asset = db.get(Asset, payload["asset_id"])
            # 未走 structure 的兜底路径：现做框架（Kimi）+填充（DeepSeek）
            fw = None
            try:
                fw = llm_client.chat_json(
                    llm_client.SYS_TEACH, prompts.OUTLINE_FRAMEWORK.format(
                        text=(asset.content or "")[:16000]),
                    max_tokens=16000, role="framework")
            except Exception:
                fw = llm_client.chat_json(
                    llm_client.SYS_TEACH, prompts.OUTLINE_FRAMEWORK.format(
                        text=(asset.content or "")[:16000]),
                    max_tokens=8000, role="content")
            framework = fw.get("nodes", [])
            flat_fw = _flatten(framework)
            for i, n in enumerate(flat_fw):
                n["nid"] = i
            batch = [{"id": i, "title": n["title"], "node_type": n["node_type"],
                      "hints": n.get("hints") or []}
                     for i, n in enumerate(flat_fw)][:14]
            contents = {}
            try:
                got = llm_client.chat_json(
                    llm_client.SYS_TEACH, prompts.FILL_CONTENTS.format(
                        nodes_json=json.dumps(batch, ensure_ascii=False)),
                    max_tokens=8000, role="content")
                for c in got.get("contents", []):
                    i = int(c.get("id", -1))
                    if 0 <= i < len(flat_fw):
                        contents[str(i)] = {
                            "title": flat_fw[i]["title"],
                            "content": c.get("content", "")[:700]}
            except Exception:
                pass
            outline_id = asset_id = None
        source_json = json.dumps({"title": "", "nodes": framework},
                                 ensure_ascii=False)

        # —— 第三段：Kimi 按【固定模板+框架+详细内容】组装 PPT 逐页文案 ——
        ctx.update(28, "Kimi 组装PPT页面（固定模板）…")
        assemble_user = prompts.ASSEMBLE_PPT.format(
            page_hint=payload.get("page_hint", 10),
            outline_json=source_json[:12000],
            contents_json=json.dumps(contents, ensure_ascii=False)[:14000])
        data = None
        try:
            # 思考模型预算坑（实测）：kimi-k2.6 大输入时 reasoning 会吃掉大部分
            # completion，16000 token 才够正文；失败再回退内容通道（DeepSeek）
            data = llm_client.chat_json(llm_client.SYS_TEACH, assemble_user,
                                        max_tokens=16000, role="framework")
        except Exception:
            data = llm_client.chat_json(llm_client.SYS_TEACH, assemble_user,
                                        max_tokens=8000, role="content")

        pages = data.get("pages", [])
        subject = data.get("subject", "computer")
        template = {"computer": "cs", "math": "math", "physics": "physics",
                    "chemistry": "chemistry"}.get(subject, payload.get("template", "cs"))
        # 课程归属优先：课程名决定模板（计算机→cs 等），保证课件落在所选课程下
        if course_subject:
            template = {"计算机": "cs", "数学": "math", "物理": "physics",
                        "化学": "chemistry"}.get(course_subject, template)
        title = data.get("title", "教学课件")

        ppt = PPT(owner_id=owner_id, outline_id=outline_id, asset_id=asset_id,
                  weakness_id=payload.get("weakness_ids", [None])[0] if is_student else None,
                  title=title, subject=course_subject or template_map_subject(template),
                  template=template,
                  owner_role="student" if is_student else "teacher",
                  status="ready")
        db.add(ppt)
        # SQLite 适配：flush 会让未提交写事务横跨后续 ctx.update（独立会话写
        # tasks 表撞库级锁）。MySQL 下行锁无此问题，此处提前 commit 两边兼容。
        db.commit()

        ctx.update(48, "写入知识点标签并渲染pptx…")
        page_dicts = []
        for i, p in enumerate(pages, 1):
            tag = db.get(KnowledgeTag, src_tag_id) if src_tag_id else None
            if not tag:
                tag = _get_tag(db, p.get("tag") or title, ppt.subject)
            pg = PPTPage(ppt_id=ppt.id, page_no=i,
                         layout=p.get("layout", "content") if p.get("layout") in
                         ("cover", "toc", "section", "content", "formula",
                          "example", "summary") else "content",
                         title=str(p.get("title", ""))[:250],
                         bullets_json=[str(b) for b in (p.get("bullets") or [])][:8],
                         image_suggestion=str(p.get("image_suggestion", ""))[:300],
                         formula_latex=str(p.get("formula_latex", "")),
                         tag_id=tag.id, notes=str(p.get("notes", "")))
            db.add(pg)
            page_dicts.append({"page_no": i, "layout": pg.layout, "title": pg.title,
                               "bullets": pg.bullets_json,
                               "formula_latex": pg.formula_latex,
                               "image_suggestion": pg.image_suggestion})
            vector_service.register_material(
                "ppt_page", f"{ppt.id}-{i}", pg.title,
                " ".join(pg.bullets_json) + " " + pg.formula_latex,
                subject=ppt.subject, tag=tag.name)
            # 自动配图（可选外部API，未配置Key时跳过仅留建议）
            _try_fetch_image(pg, db)

        db.flush()
        file_path = pptx_service.render_pptx(page_dicts, title, template)
        ppt.file_path = file_path
        ppt.cover_json = pptx_service.build_pages_preview(page_dicts)
        db.commit()   # SQLite：EXTRACT_TAGS 是下一次长网络调用，先清写事务

        # 从内容提取标签并挂上关系（知识图谱雏形）
        # 由知识点直接生成时不再抽取新标签，避免污染课程图谱
        try:
            if not src_tag_id:
                tags = llm_client.chat_json(
                    llm_client.SYS_TEACH,
                    prompts.EXTRACT_TAGS.format(limit=8, text=source_json[:6000]))
                for tn in (tags.get("tags") or [])[:8]:
                    _get_tag(db, tn, ppt.subject)
        except Exception:
            pass

        _register_resource(db, "pptx", ppt.id, title, owner_id,
                           subject=ppt.subject, file_path=file_path)
        if is_student:
            work = db.query(StudentWork).filter(
                StudentWork.ppt_id.is_(None),
                StudentWork.user_id == owner_id,
                StudentWork.title == "").first()
            if work:
                work.ppt_id = ppt.id
        db.commit()
        return {"ppt_id": ppt.id, "pages": len(pages),
                "file_url": file_url(file_path)}
    finally:
        if own:
            db.close()


def template_map_subject(t):
    return {"cs": "计算机", "math": "数学", "physics": "物理",
            "chemistry": "化学"}.get(t, "计算机")


def _try_fetch_image(pg: PPTPage, db):
    """可选配图API（Pexels，加分项非必需）：未配置key仅保留配图建议文字"""
    from zhgou_zhiyan.core.config import settings
    if settings.IMAGE_API != "pexels" or not settings.PEXELS_API_KEY:
        return
    if not pg.image_suggestion or pg.layout == "cover":
        return
    try:
        import httpx
        r = httpx.get("https://api.pexels.com/v1/search",
                      headers={"Authorization": settings.PEXELS_API_KEY},
                      params={"query": pg.image_suggestion[:30], "per_page": 1},
                      timeout=15)
        photos = r.json().get("photos", [])
        if photos:
            img = httpx.get(photos[0]["src"]["large"], timeout=30).content
            from zhgou_zhiyan.core.utils import save_path, new_name
            p = save_path("image", new_name("pexels", "jpg"))
            with open(p, "wb") as f:
                f.write(img)
            pg.image_path = p
    except Exception:
        pass


# ============================ 模块4：讲解视频（片段缓存 + 增量合成） ============================
#
# 任务编排（规范八"不要在一个任务里同步跑完所有页"的实现方式）：
#   lecture_generate(父)   LLM逐页改写讲稿 → 算全页 segment_key →
#                          与上次成片 diff → 为每页提交 clip_render 子任务后【立即返回】
#   clip_render(子×N)      单页 ensure_segment（缓存命中≈0ms；未命中抢锁渲染）
#                          → 回写该页状态 → 若本页是最后完成页，提交 video_compose(一次)
#   video_compose(尾)      按页序 compose_lesson（画面concat + 整轨响度归一 + srt）
#                          → 写 lesson_video/Lecture/storyboard → 登记资源
# 为什么用"链式推进"而不是父任务阻塞等子任务：task_queue 线程池只有 N 个
# worker，父任务占着线程等子任务 → 子任务排队无线程可用 → 自死锁。
# 父任务"提交完即退出"、由最后一个子任务拉起合成，是 DB 轮询队列下最稳的编排。
#
# 并发/幂等护栏：round（轮次号）随每次重生成+1，子任务与 compose 都携带 round，
# 过期轮次的任务醒来发现 round 不匹配即直接退出，防止"改页重渲"与"整片重生成"
# 交叉时旧任务把新结果覆盖掉。

from zhgou_zhiyan.services import segment_repo

VIDEO_COMPOSE_VERSION = 2   # lesson_video.segment_keys 内 meta 的格式版本


def _load_lesson_context(db, lecture):
    """读 PPT 页面（dict 化，供 key 计算/渲染）与既有定稿讲稿"""
    ppt = db.get(PPT, lecture.ppt_id)
    pages = (db.query(PPTPage).filter(PPTPage.ppt_id == ppt.id)
             .order_by(PPTPage.page_no).all())
    page_dicts = []
    for pg in pages:
        d = {"page_no": pg.page_no, "layout": pg.layout, "title": pg.title,
             "bullets": pg.bullets_json or [], "bullets_json": pg.bullets_json or [],
             "formula_latex": pg.formula_latex or "",
             "image_suggestion": pg.image_suggestion, "image_path": pg.image_path,
             "tag_id": pg.tag_id, "notes": pg.notes or "",
             "subject": ppt.subject if ppt else "计算机"}
        d["page_role"] = video_service.derive_page_role(d)
        page_dicts.append(d)
    return ppt, page_dicts


def _speed_to_float(speed) -> float:
    """'+10%'/'1.1'/1.1 → float（segment_key 与 TTS rate 都用数值口径）"""
    try:
        s = str(speed).strip()
        if s.endswith("%"):
            return round(1 + int(s[:-1] or 0) / 100.0, 2)
        return round(float(s or 1), 2)
    except (TypeError, ValueError):
        return 1.0


def _lv_meta(lv) -> dict:
    """segment_keys 字段约定：[key, key, ...]，重生成轮次记在 storyboard meta"""
    sb = lv.storyboard or {}
    return sb.get("_meta", {}) if isinstance(sb, dict) else {}


def _set_lv_meta(db, lv, meta: dict):
    """JSON 列脏检测陷阱（实测踩过）：浅拷贝后原地改嵌套对象，新旧值 ==
    相等 → SQLAlchemy 不标脏 → UPDATE 静默丢失。必须 deepcopy 改完再整体
    赋值，并用 flag_modified 强制标脏双保险。"""
    from copy import deepcopy
    from zhgou_zhiyan.core.orm_shims import flag_modified
    sb = deepcopy(lv.storyboard) if isinstance(lv.storyboard, dict) else {}
    sb["_meta"] = meta
    lv.storyboard = sb
    flag_modified(lv, "storyboard")
    db.flush()


# storyboard._meta JSON 读-改-写的进程级串行锁。
# MySQL 靠 SELECT FOR UPDATE 行锁；SQLite 方言忽略 FOR UPDATE，而 worker 是
# 同进程线程（uvicorn 单进程部署），用 threading.Lock 即可完整覆盖并发场景。
# 注意：多进程部署 SQLite 时需换文件锁（单机演示不适用）。
import threading as _threading
_LV_RMW_LOCK = _threading.Lock()


def _bump_page_state(lv_id: int, page_no: int, patch: dict,
                     also_compose=None):
    """并发安全地更新某页状态（规范六/编排关键）。

    clip_render 多 worker 并行写同一个 storyboard._meta JSON —— 直接
    "读旧快照→改→写回" 会互相覆盖（丢更新），导致"全部页完成"判定失灵、
    video_compose 永不触发。此函数用 SELECT ... FOR UPDATE 行锁把
    读-改-写串行化；also_compose 回调在同一把锁内决定并标记 compose_round，
    保证"最后完成页触发合成"恰好发生一次。写回走 deepcopy+flag_modified
    （JSON 突变检测陷阱，见 _set_lv_meta 注释）。
    返回 (最新meta, 是否应提交compose)。
    """
    from copy import deepcopy
    from zhgou_zhiyan.core.orm_shims import flag_modified
    with _LV_RMW_LOCK:   # SQLite 下 FOR UPDATE 被方言忽略，靠此锁串行化 RMW
        with db_session() as db:
            lv = (db.query(LessonVideo)
                  .filter(LessonVideo.id == lv_id)
                  .with_for_update().first())
            if not lv:
                return None, False
            sb = deepcopy(lv.storyboard) if isinstance(lv.storyboard, dict) else {}
            meta = sb.get("_meta", {})
            pages = dict(meta.get("pages", {}))
            key = str(page_no)
            pages[key] = {**pages.get(key, {}), **patch}
            meta["pages"] = pages
            fire = False
            if also_compose:
                fire = also_compose(lv, meta, pages)
            sb["_meta"] = meta
            lv.storyboard = sb
            flag_modified(lv, "storyboard")
            db.commit()
            return meta, fire


@register("lecture_generate")
def h_lecture_generate(ctx, payload, db=None):
    """编排入口：讲稿生产（LLM）→ diff → 派发 clip_render 子任务链。
    payload: {lecture_id, force_pages?: [int], inline?: bool}
    inline=True：全部页在本任务内同步渲染（供 work_generate 连续进度复用，
    不占额外worker、无死锁风险）；默认走三任务链（新 /api/videos 入口）。"""
    own = db is None
    if own:
        db = db_session().__enter__()
    try:
        lecture = db.get(Lecture, payload["lecture_id"])
        ppt, page_dicts = _load_lesson_context(db, lecture)
        n = len(page_dicts)
        voice = lecture.voice or ""
        speed_f = _speed_to_float(lecture.speed)
        template_id = ppt.template or "cs"
        force_pages = set(payload.get("force_pages") or [])

        # —— 阶段1：逐页改写通俗讲稿（壁垒②：不朗读PPT原文；先全量出稿便于衔接）——
        ctx.update(5, "AI改写通俗讲解稿（不朗读PPT原文）…")
        scripts, prev_tail = [], ""
        for i, pg in enumerate(page_dicts):
            ctx.check_cancelled()
            lp = (db.query(LecturePage).filter(
                LecturePage.lecture_id == lecture.id,
                LecturePage.page_no == pg["page_no"]).first())
            if lp and lp.script_text:
                # 讲稿已生成过（单页重生成/重试路径）：直接复用，LLM零成本
                scripts.append((lp.script_text, lp.highlight_selector or ""))
            elif pg["notes"].startswith("[定稿]"):
                scripts.append((pg["notes"].replace("[定稿]", "", 1), ""))
            else:
                sec_hint = max(45, (lecture.target_minutes or 0) * 60 // max(n, 1))
                out = llm_client.chat_json(
                    llm_client.SYS_TEACH,
                    prompts.PPT_TO_SCRIPT.format(
                        word_hint=int(sec_hint * 4.2), sec_hint=sec_hint,
                        title=pg["title"],
                        bullets="；".join(pg["bullets"]),
                        formula=pg["formula_latex"] or "无",
                        layout=pg["layout"], prev_tail=prev_tail[-80:]),
                    max_tokens=1200)
                scripts.append((out.get("script", ""), out.get("highlight", "")))
            prev_tail = scripts[-1][0]
            ctx.update(5 + int(20 * (i + 1) / max(n, 1)), f"改写讲解稿 {i + 1}/{n}")

        # —— 讲稿落 LecturePage（幂等：存在则更新）——
        for i, pg in enumerate(page_dicts):
            lp = (db.query(LecturePage).filter(
                LecturePage.lecture_id == lecture.id,
                LecturePage.page_no == pg["page_no"]).first())
            if not lp:
                lp = LecturePage(lecture_id=lecture.id, page_no=pg["page_no"])
                db.add(lp)
            lp.script_text, lp.highlight_selector = scripts[i]
            pg["highlight_selector"] = scripts[i][1]
        db.commit()

        # —— Verity 内容校验（多智能体升级：讲稿完成后异步审查，软卡点）——
        # 不阻断主链：审查失败静默；block 未处置时 lecture 详情返回 blocked 状态
        # 批量微课（juno扇出，payload标记 skip_review）不触发：避免并发审查挤占队列
        if not payload.get("skip_review"):
            try:
                submit("verity_review", {"target_type": "lecture",
                                         "target_id": lecture.id},
                       lecture.owner_id or 0, ref_id=lecture.id)
            except Exception:
                pass

        # —— 讲稿审核门（教师先审后渲）：未审核则停在 review 状态等待批准 ——
        # inline（费曼/微课）放行；force_pages（单页重渲，讲稿未变）放行；
        # 已审核过的全量重渲直接继续
        if (not payload.get("skip_review") and not payload.get("inline")
                and not force_pages and not lecture.script_reviewed):
            lecture.status = "review"
            db.commit()
            return {"need_review": True, "lecture_id": lecture.id, "pages": n}

        # —— 逐页算 segment_key + 与上次成片 diff（规范七①②）——
        for pg in page_dicts:
            pg["render_mode"] = video_service.route_render_mode(
                pg, pg["page_role"], bool(lecture.include_board))
        keys = [video_service.make_segment_key(
            pg, scripts[i][0], template_id, voice, speed_f)
            for i, pg in enumerate(page_dicts)]
        page_keys = [{"page_no": pg["page_no"], "segment_key": k,
                      "force": pg["page_no"] in force_pages}
                     for pg, k in zip(page_dicts, keys)]
        last = segment_repo.latest_done_lesson(db, ppt.id)
        plan = video_service.diff_pages(page_keys, (last.segment_keys if last else []))

        # lesson_video 行：同 (ppt, 轮次参数) 复用一行，重生成时 round+1
        lv = (db.query(LessonVideo).filter(
            LessonVideo.ppt_id == ppt.id).order_by(
            LessonVideo.id.desc()).first())
        rnd = (_lv_meta(lv).get("round", 0) + 1) if lv else 1
        if not lv:
            lv = LessonVideo(ppt_id=ppt.id, owner_id=lecture.owner_id,
                             owner_role=lecture.owner_role)
            db.add(lv)
        lv.status = "rendering"
        lv.segment_keys = [pk["segment_key"] for pk in page_keys]
        # 注意：storyboard 在 done 前是"过程态"（dict 含 _meta + pages 进度），
        # done 后仍是该 dict 结构，前端按 pages 渲染进度/时间轴。
        pages_state = {str(p["page_no"]): {
            "state": ("queued" if p["state"] == "render" else "cached"),
            "segment_key": p["segment_key"], "fail_reason": ""}
            for p in plan}
        # 缓存预判的 cached 页在 clip_render 里仍会走 ensure_segment（磁盘缺文件
        # 自动降级重渲），diff 只用于进度预估，不作为跳过渲染的依据——
        # 这是"禁止假装增量"的实现保证：每页都真实过缓存校验。
        _set_lv_meta(db, lv, {"round": rnd, "compose_round": 0,
                              "lecture_id": lecture.id, "voice": voice,
                              "speed": speed_f, "template": template_id,
                              "pages": pages_state,
                              "page_nos": [pg["page_no"] for pg in page_dicts],
                              "scripts": {str(pg["page_no"]): scripts[i][0]
                                          for i, pg in enumerate(page_dicts)},
                              "title_deck": ppt.title,
                              "include_board": bool(lecture.include_board),
                              "total_pages": n})
        lecture.status = "generating"
        db.commit()
        lv_id, meta_round = lv.id, rnd

        if payload.get("inline"):
            # —— 内联模式（费曼作品）：本任务内逐页 ensure_segment，进度连续 ——
            scripts_by_page = {pg["page_no"]: scripts[i][0]
                               for i, pg in enumerate(page_dicts)}
            segs, done = [], 0
            for pg in page_dicts:
                ctx.check_cancelled()
                r = video_service.ensure_segment(
                    pg, scripts_by_page[pg["page_no"]],
                    ppt_id=ppt.id, template_id=template_id, title_deck=ppt.title,
                    voice_id=voice, speed=speed_f,
                    knowledge_point_id=pg["tag_id"],
                    include_board=bool(lecture.include_board),
                    lesson_video_id=lv_id, user_id=lecture.owner_id,
                    progress_cb=None,
                    force=(pg["page_no"] in force_pages))
                segs.append(dict(r, page_no=pg["page_no"]))
                done += 1
                ctx.update(30 + int(55 * done / n), f"片段生产 {done}/{n}")
            out = _finalize_compose(ctx, lv_id, lecture.id, segs, db, round_=rnd)
            return out

        # —— 链式模式：派发 clip_render 子任务后父任务立即结束（不占worker等待）——
        ctx.update(90, "派发页片段渲染任务…")
        for i, (pg, pk) in enumerate(zip(page_dicts, page_keys)):
            submit("clip_render", {
                "lesson_video_id": lv_id, "round": rnd, "page_no": pg["page_no"],
                "page": pg, "script": scripts[i][0], "ppt_id": ppt.id,
                "template_id": template_id, "title_deck": ppt.title,
                "voice": voice, "speed": speed_f,
                "knowledge_point_id": pg["tag_id"],
                "include_board": bool(lecture.include_board),
                "owner_id": lecture.owner_id,
                "force": bool(pk["force"])},
                lecture.owner_id, ref_id=lv_id)
        return {"lecture_id": lecture.id, "lesson_video_id": lv_id,
                "round": rnd, "plan": plan,
                "pages": n, "estimated_reuse": sum(
                    1 for p in plan if p["state"] == "cached")}
    finally:
        if own:
            db.close()


@register("clip_render")
def h_clip_render(ctx, payload):
    """单页三件套生产（缓存命中即返回；未命中抢锁渲染）。
    状态回写走 _bump_page_state 行锁（多worker并行改同一JSON防丢更新）；
    "全部页终结→触发合成"的判定与 compose_round 标记也在同一把锁内完成。"""
    lv_id, rnd = payload["lesson_video_id"], payload["round"]
    page_no = payload["page_no"]
    meta, _ = _bump_page_state(lv_id, page_no, {})
    if meta is None or meta.get("round") != rnd:
        return {"skipped": "过期轮次"}              # 已被新轮次取代
    _bump_page_state(lv_id, page_no, {"state": "rendering"})

    try:
        r = video_service.ensure_segment(
            payload["page"], payload["script"], ppt_id=payload["ppt_id"],
            template_id=payload["template_id"],
            title_deck=payload["title_deck"], voice_id=payload["voice"],
            speed=payload["speed"],
            knowledge_point_id=payload["knowledge_point_id"],
            include_board=payload["include_board"],
            lesson_video_id=lv_id, user_id=payload["owner_id"],
            force=bool(payload.get("force")))
        state, fail = "done", ""
    except Exception as e:
        r, state, fail = None, "failed", f"{type(e).__name__}: {e}"[:300]
        # 静默自动重试（≤1次）：失败对用户不可见，重试成功则不写 failed 态
        if not payload.get("retry_attempt"):
            try:
                import time as _tt
                _tt.sleep(5)
                rp = dict(payload)
                rp["retry_attempt"] = 1
                submit("clip_render", rp, payload.get("owner_id") or 0,
                       ref_id=lv_id)
                return {"retrying": True, "page_no": page_no}
            except Exception:
                pass

    def decide(lv, meta_, pages):
        """锁内判定：本轮全部页终结 且 未提交过compose → 放行一次"""
        all_pages = meta_.get("total_pages", len(pages))
        terminal = [p for p in pages.values()
                    if p["state"] in ("done", "failed")]
        if len(terminal) >= all_pages and meta_.get("compose_round", 0) < rnd:
            meta_["compose_round"] = rnd
            return True
        return False

    patch = {"state": state, "fail_reason": fail,
             "reused": bool((r or {}).get("reused"))}
    # 只在本页确实拿到 key 时覆盖（失败时保留派发阶段预置的 segment_key）
    if (r or {}).get("segment_key"):
        patch["segment_key"] = r["segment_key"]
    meta2, fire = _bump_page_state(lv_id, page_no, patch, also_compose=decide)

    if fire:
        with db_session() as db:
            pages = (meta2 or {}).get("pages", {})
            all_pages = (meta2 or {}).get("total_pages", len(pages))
            failed = [int(k) for k, v in pages.items() if v["state"] == "failed"]
            if len(failed) >= all_pages:
                lv = db.get(LessonVideo, lv_id)
                lv.status = "failed"
                lv.error_msg = f"全部{all_pages}页渲染失败: {failed[:3]}"
                lec = db.get(Lecture, (meta2 or {}).get("lecture_id") or 0)
                if lec:
                    lec.status = "failed"
                db.commit()
            else:
                submit("video_compose", {"lesson_video_id": lv_id, "round": rnd,
                                         "skip_pages": failed},
                      payload["owner_id"], ref_id=lv_id)
    return {"page_no": page_no, "state": state, "fail_reason": fail}


def _finalize_compose(ctx, lv_id, lecture_id, segs, db, round_=None):
    """合成+落库公共段（链式/内联两条路共用，避免两处实现漂移）"""
    lv = db.get(LessonVideo, lv_id)
    meta = _lv_meta(lv)
    lv.status = "composing"
    db.commit()
    ctx.update(88 if not round_ else 92, "拼接画面+统一混音…")
    # 成片路径规范三：data_store/videos/<lesson_video_id>.mp4 / .srt
    out = video_service.compose_lesson(segs, str(lv_id),
                                       progress_cb=lambda f, m: ctx.update(
                                           85 + int(10 * f), m))
    # 统计（规范五②）：复用/新渲计数与节省耗时
    reused = [s for s in segs if s.get("reused")]
    rendered = [s for s in segs if not s.get("reused")]
    saved_ms = sum(s.get("render_ms", 0) for s in reused) if reused else 0
    lv.status = "done"
    lv.segment_keys = [s["segment_key"] for s in segs]
    sb_out = {"_meta": dict(meta, round=round_ if round_ is not None
                            else meta.get("round", 1),
                            compose_done=True),
              "pages": out["storyboard"]}
    lv.storyboard = sb_out
    lv.video_path = out["video"]
    lv.subtitle_path = out["srt"]
    lv.total_duration = out["duration"]
    lv.reused_count = len(reused)
    lv.rendered_count = len(rendered)
    lv.saved_ms = int(saved_ms)
    lec = db.get(Lecture, lecture_id)
    result = {"lesson_video_id": lv_id, "duration": out["duration"],
              "video_url": file_url(out["video"]), "srt_url": file_url(out["srt"]),
              "reused_count": len(reused), "rendered_count": len(rendered),
              "saved_ms": int(saved_ms), "storyboard": out["storyboard"]}
    if lec:
        lecture_pages = {p.page_no: p for p in db.query(LecturePage).filter(
            LecturePage.lecture_id == lec.id).all()}
        off = {sb["page_no"]: sb for sb in out["storyboard"]}
        for s in segs:
            lp = lecture_pages.get(s["page_no"])
            if lp:
                lp.audio_path, lp.audio_duration = s["audio_path"], s["duration_sec"]
                lp.video_clip = s["video_path"]
                t = off.get(s["page_no"], {})
                lp.start_sec, lp.end_sec = t.get("start_sec", 0), t.get("end_sec", 0)
        lec.video_path = out["video"]
        lec.storyboard_json = out["storyboard"]
        lec.duration = out["duration"]
        lec.status = "ready"
        ppt = db.get(PPT, lec.ppt_id)
        _register_resource(db, "lecture_video", lec.id,
                           (ppt.title if ppt else "") + " 讲解视频",
                           lec.owner_id,
                           subject=ppt.subject if ppt else "",
                           file_path=out["video"])
    db.commit()
    return result


@register("video_compose")
def h_video_compose(ctx, payload):
    """按页序拼接成片（画面concat + 整轨响度归一 + 累加页偏移生成srt）"""
    lv_id, rnd = payload["lesson_video_id"], payload["round"]
    skip = set(payload.get("skip_pages") or [])
    with db_session() as db:
        lv = db.get(LessonVideo, lv_id)
        meta = _lv_meta(lv)
        if meta.get("round") != rnd:
            return {"skipped": "过期轮次"}
        ppt = db.get(PPT, lv.ppt_id)
        keys = list(lv.segment_keys or [])
        pstates = meta.get("pages", {})
        page_nos = meta.get("page_nos") or sorted(
            int(k) for k in pstates)
        segs = []
        for i, k in enumerate(keys):
            pgno = page_nos[i] if i < len(page_nos) else None
            if pgno is None or int(pgno) in skip:
                continue
            ps = pstates.get(str(pgno), {})
            if ps.get("state") != "done":
                continue
            seg = segment_repo.get_segment(db, k)
            if not seg:
                continue   # 理论上 done 必有；磁盘竞态时跳过该页而非炸整片
            segs.append({"page_no": pgno, "segment_key": k,
                         "video_path": seg.video_path,
                         "audio_path": seg.audio_path,
                         "subtitle_path": seg.subtitle_path,
                         "duration_sec": seg.duration_sec,
                         # 复用计数取 clip_render 完成时写入的页级 reused 标志
                         # （当时唯一知道"命中还是新渲"的地方）。不能用
                         # segment_reuse_log 反推：force 强刷页不写日志、跨课程
                         # 轮次日志也属于上一轮，反推会漏计。
                         "reused": bool(ps.get("reused")),
                         "render_ms": seg.render_ms})
        if not segs:
            lv.status = "failed"
            lv.error_msg = "无可用片段，合成终止"
            db.commit()
            return {"error": "no_segments"}
        return _finalize_compose(ctx, lv_id, meta.get("lecture_id") or 0,
                                 segs, db, round_=rnd)


# ============================ 模块5：习题生成 ============================

@register("quiz_generate")
def h_quiz_generate(ctx, payload):
    with db_session() as db:
        ppt = db.get(PPT, payload["ppt_id"])
        pages = db.query(PPTPage).filter(PPTPage.ppt_id == ppt.id).order_by(
            PPTPage.page_no).all()
        pages_json = json.dumps([{
            "page": p.page_no, "title": p.title, "bullets": p.bullets_json,
            "formula": p.formula_latex,
            "tag": db.get(KnowledgeTag, p.tag_id).name if p.tag_id else ""}
            for p in pages], ensure_ascii=False)
        ctx.update(20, "大模型生成习题…")
        data = llm_client.chat_json(
            llm_client.SYS_TEACH,
            prompts.QUIZ_GENERATE.format(
                single=payload.get("single", 5), blank=payload.get("blank", 3),
                short=payload.get("short", 2), ppt_json=pages_json[:20000]),
            max_tokens=8000)

        quiz = Quiz(ppt_id=ppt.id, owner_id=ppt.owner_id,
                    title=payload.get("title") or f"{ppt.title} 随堂检测",
                    total_score=0)
        db.add(quiz)
        db.commit()   # SQLite：flush会让写事务横跨下面的 ctx.update 撞库锁
        ctx.update(60, "落库并绑定知识点…")
        for i, q in enumerate(data.get("questions", []), 1):
            tag = _get_tag(db, q.get("tag", ""), ppt.subject)
            qq = QuizQuestion(quiz_id=quiz.id, seq=i,
                              q_type=q.get("q_type", "single")
                              if q.get("q_type") in
                              ("single", "multi", "blank", "short") else "single",
                              stem=str(q.get("stem", "")),
                              options_json=[str(o) for o in (q.get("options") or [])],
                              answer=str(q.get("answer", "")),
                              explanation=str(q.get("explanation", "")),
                              score=int(q.get("score", 5)),
                              tag_id=tag.id, source="ai")
            db.add(qq)
            quiz.total_score += qq.score
        _register_resource(db, "quiz", quiz.id, quiz.title, quiz.owner_id,
                           subject=ppt.subject)
        db.commit()
        return {"quiz_id": quiz.id, "count": len(data.get("questions", []))}


@register("grade_short")
def h_grade_short(ctx, payload):
    """提交测验后异步：简答题AI评分（LLM）"""
    attempt_id = payload["attempt_id"]
    with db_session() as db:
        attempt = db.get(QuizAttempt, attempt_id)
        items = (db.query(AttemptItem).filter(
            AttemptItem.attempt_id == attempt_id, AttemptItem.auto == 0).all())
        if not items:
            return {"graded": 0}
        got = 0
        for i, it in enumerate(items, 1):
            ctx.check_cancelled()
            q = db.get(QuizQuestion, it.question_id)
            out = llm_client.chat_json(
                "你是严谨的阅卷老师，只输出JSON。",
                prompts.GRADE_SHORT.format(
                    score=q.score, stem=q.stem, answer=q.answer,
                    points=q.explanation, user_answer=it.user_answer),
                max_tokens=400)
            it.score = min(max(float(out.get("score", 0) or 0), 0), q.score)
            it.is_correct = 1 if out.get("is_correct") else 0
            it.ai_feedback = str(out.get("feedback", ""))
            ctx.update(int(90 * i / len(items)), f"AI批改简答题 {i}/{len(items)}")
        db.commit()
        _finalize_attempt(db, attempt_id)
        return {"graded": len(items)}


def _finalize_attempt(db, attempt_id: int):
    """汇总成绩 → 触发薄弱清单重建（模块5→6自动衔接）"""
    attempt = db.get(QuizAttempt, attempt_id)
    items = db.query(AttemptItem).filter(
        AttemptItem.attempt_id == attempt_id).all()
    total = sum(it.score for it in items)
    qs = {db.get(QuizQuestion, it.question_id).score: 0 for it in items}
    full = 0
    correct = 0
    for it in items:
        q = db.get(QuizQuestion, it.question_id)
        full += q.score
        correct += 1 if it.is_correct else 0
    attempt.total_score = total
    attempt.correct_rate = round(correct / max(len(items), 1), 3)
    attempt.status = "graded"
    attempt.submitted_at = attempt.submitted_at or __import__("datetime").datetime.now()
    db.commit()
    from zhgou_zhiyan.core.task_queue import submit
    submit("weakness_rebuild", {"user_id": attempt.user_id}, attempt.user_id,
           ref_id=attempt_id)


# ============================ 模块6：薄弱知识清单 ============================

@register("weakness_rebuild")
def h_weakness_rebuild(ctx, payload):
    """聚合答错知识点，剔除已掌握，LLM精简清单（壁垒④全链路标签）"""
    user_id = payload["user_id"]
    with db_session() as db:
        ctx.update(15, "聚合全部答题记录…")
        attempts = (db.query(QuizAttempt)
                    .filter(QuizAttempt.user_id == user_id,
                            QuizAttempt.status == "graded").all())
        stat = {}  # tag_id -> {...}
        for at in attempts:
            for it in at.items:
                q = db.get(QuizQuestion, it.question_id)
                if not q or not q.tag_id:
                    continue
                s = stat.setdefault(q.tag_id, {"wrong": 0, "total": 0,
                                               "wrong_ids": []})
                s["total"] += 1
                if not it.is_correct:
                    s["wrong"] += 1
                    s["wrong_ids"].append(q.id)
        weak_tags = {tid: s for tid, s in stat.items()
                     if s["wrong"] >= 1 and s["wrong"] / max(s["total"], 1) >= 0.4}
        # 已掌握（本次全对且历史无错）→ 从旧清单剔除
        for old in db.query(WeaknessItem).filter(
                WeaknessItem.user_id == user_id).all():
            s = stat.get(old.tag_id)
            if s and s["wrong"] == 0:
                old.mastery = "mastered"
            elif s:
                old.error_count = s["wrong"]
                old.wrong_question_ids = s["wrong_ids"]
                old.mastery = "improving" if s["wrong"] / max(s["total"], 1) < 0.4 else "weak"

        ctx.update(40, "AI生成精简知识清单…")
        attempt_stats_json = json.dumps([{
            "tag": db.get(KnowledgeTag, tid).name, **s} for tid, s in weak_tags.items()],
            ensure_ascii=False)
        history = [{"tag": db.get(KnowledgeTag, o.tag_id).name if o.tag_id else "",
                    "mastery": o.mastery}
                   for o in db.query(WeaknessItem).filter(
                       WeaknessItem.user_id == user_id).all()]
        try:
            data = llm_client.chat_json(
                llm_client.SYS_TEACH,
                prompts.WEAKNESS_LIST.format(
                    attempt_stats_json=attempt_stats_json[:16000],
                    history_json=json.dumps(history, ensure_ascii=False)),
                max_tokens=3000)
            items = {i.get("tag", ""): i for i in data.get("items", [])}
        except Exception:
            items = {}

        for tid, s in weak_tags.items():
            tag = db.get(KnowledgeTag, tid)
            ai = items.get(tag.name, {})
            exist = db.query(WeaknessItem).filter(
                WeaknessItem.user_id == user_id,
                WeaknessItem.tag_id == tid).first()
            # 回链原PPT页/原视频（清单带跳转，壁垒④闭环）
            rel_q = db.get(QuizQuestion, s["wrong_ids"][0]) if s["wrong_ids"] else None
            # Django 模型无 .quiz 关系属性（SQLAlchemy 遗留写法），用 quiz_id 查
            rel_quiz = db.get(Quiz, rel_q.quiz_id) if rel_q and rel_q.quiz_id else None
            rel_ppt = db.get(PPT, rel_quiz.ppt_id) if rel_quiz and rel_quiz.ppt_id else None
            rel_p = (db.query(PPTPage).filter(
                PPTPage.ppt_id == rel_ppt.id, PPTPage.tag_id == tid).first()
                if rel_ppt else None)
            rel_lecture = (db.query(Lecture).filter(
                Lecture.ppt_id == rel_ppt.id).first() if rel_ppt else None)
            if exist:
                exist.digest = ai.get("digest", exist.digest)
                exist.title = exist.title or tag.name
                exist.related_ppt_id = exist.related_ppt_id or (rel_ppt.id if rel_ppt else None)
                exist.related_page = exist.related_page or (rel_p.page_no if rel_p else 0)
                exist.related_video_id = exist.related_video_id or (rel_lecture.id if rel_lecture else None)
            else:
                db.add(WeaknessItem(
                    user_id=user_id, tag_id=tid, title=tag.name,
                    digest=ai.get("digest", f"错{s['wrong']}/{s['total']}次，建议回看课件"),
                    error_count=s["wrong"], wrong_question_ids=s["wrong_ids"],
                    mastery="weak",
                    related_ppt_id=rel_ppt.id if rel_ppt else None,
                    related_page=rel_p.page_no if rel_p else 0,
                    related_video_id=rel_lecture.id if rel_lecture else None))
        db.commit()
        # Sage：连续掌握度θ更新（简化BKT；失败不影响清单主链）
        try:
            from zhgou_zhiyan.services import adaptive_service
            adaptive_service.update_theta(
                user_id, {tid: {"wrong": s["wrong"], "total": s["total"]}
                          for tid, s in stat.items()})
        except Exception:
            pass
        ctx.update(90, "完成")
        return {"weak_count": len(weak_tags)}


# ============================ 模块7：学生费曼作品 ============================

@register("work_generate")
def h_work_generate(ctx, payload):
    """学生以薄弱清单为素材 → 生成PPT → 改写讲稿 → 生成讲解视频
    （复用模块3/4管道，进度整体折算，标记学生作品）—— 壁垒③闭环收口"""
    user_id = payload["user_id"]
    weakness_ids = payload["weakness_ids"]
    with db_session() as db:
        items = db.query(WeaknessItem).filter(
            WeaknessItem.id.in_(weakness_ids),
            WeaknessItem.user_id == user_id).all()
        title = "我的费曼讲解：" + "、".join(i.title for i in items[:3])
        work = StudentWork(user_id=user_id, weakness_ids=weakness_ids,
                           title=title)
        db.add(work)
        db.commit()
        db.refresh(work)
        work_id = work.id

    # —— PPT ——（owner_role=student 标记学生作品，内部自开会话，0-50%）
    ctx.update(2, "以学生清单生成PPT…")
    ppt_res = h_ppt_generate(ctx, {
        "owner_id": user_id, "owner_role": "student",
        "weakness_ids": weakness_ids, "page_hint": max(6, len(items) * 2)})
    ppt_id = ppt_res["ppt_id"]
    with db_session() as db:
        w = db.get(StudentWork, work_id)
        w.ppt_id = ppt_id
        db.commit()

    # —— 讲解视频 ——（50-98%）
    ctx.update(50, "生成学生版讲解视频…")
    with db_session() as db:
        lec = Lecture(ppt_id=ppt_id, owner_id=user_id, owner_role="student",
                      style="plain", voice=payload.get("voice", ""),
                      speed=payload.get("speed", "+0%"),
                      include_board=1, status="generating")
        db.add(lec)
        db.commit()
        db.refresh(lec)
        lec_id = lec.id

    _orig_update = ctx.update

    def scale_update(p, s=""):
        _orig_update(50 + int(48 * p / 100), s)
    ctx.update = scale_update
    try:
        # inline=True：学生作品链在主任务内同步跑完全部页（保持"整体连续进度"
        # 的原语义）；链式三任务只服务 /api/videos 新入口
        h_lecture_generate(ctx, {"lecture_id": lec_id, "inline": True})
    finally:
        ctx.update = _orig_update

    with db_session() as db:
        w = db.get(StudentWork, work_id)
        w.lecture_id = lec_id
        db.commit()
        _register_resource(db, "work", work_id, title, user_id)
        db.commit()
    return {"work_id": work_id, "ppt_id": ppt_id, "lecture_id": lec_id}


def task_handlers_get(name):
    from zhgou_zhiyan.core.task_queue import task_handlers
    return task_handlers[name]


# ==================== 多智能体升级：Agent 任务处理器 ====================

@register("luna_graph_build")
def h_luna_graph_build(ctx, payload):
    """Luna：知识点依赖图谱全量重建（节点属性+依赖边+环检测）"""
    from django.db import close_old_connections
    close_old_connections()
    from zhgou_zhiyan.services import graph_service
    ctx.update(5, "Luna 图谱构建启动…")
    r = graph_service.build_graph(payload.get("subject") or "计算机",
                                  progress_cb=lambda f, m: ctx.update(
                                      int(f * 100), m))
    return r


@register("ppt_fill_missing")
def h_ppt_fill_missing(ctx, payload):
    """单任务串行补齐课程内所有无 PPT 知识点。

    批量补齐采用知识点已有定义/层级/先修关系直接组装课件（不调用大模型），
    保证稳定、快速、不污染知识图谱；教师后续可在「PPT生成」对单个知识点重新AI生成。
    """
    from django.db import close_old_connections
    close_old_connections()
    from api.models import KnowledgeTag, KnowledgeTagExt, PPTPage, PPT, KnowledgeRelation

    subject = payload["subject"]
    owner_id = int(payload["owner_id"])
    owner_role = payload.get("owner_role") or "teacher"
    db = db_session().__enter__()
    try:
        return _fill_missing_ppts(ctx, payload, subject, owner_id, owner_role, db,
                                  KnowledgeTag, KnowledgeTagExt, PPTPage, PPT,
                                  KnowledgeRelation)
    finally:
        db.close()


def _example_pages(name, desc, subject):
    """知识点课件的例题精讲 + 生活中的例子（LLM 优先，失败降级模板，保证必有例题页）"""
    data = {"example_title": f"{name} · 例题精讲",
            "example_bullets": ["【题目】请结合定义说明该知识点的核心特征，并举一个应用实例。",
                                "【解题思路】回顾定义 → 找出关键条件 → 分步推导 → 检验结论",
                                f"【参考答案要点】{desc[:60]}"],
            "example_notes": desc,
            "life_bullets": [f"【生活场景】留意生活中与「{name}」相关的现象，用本课概念解释其原理。"]}
    try:
        got = llm_client.chat_json(
            llm_client.SYS_TEACH,
            prompts.PPT_EXAMPLE.format(name=name, desc=desc[:300], subject=subject),
            max_tokens=1200, role="content")
        if got.get("example_bullets"):
            data.update({k: got[k] for k in
                         ("example_title", "example_bullets", "example_notes", "life_bullets")
                         if got.get(k)})
    except Exception:
        pass   # 大模型不可用时用模板兜底，不阻断批量补齐
    return [
        {"page_no": 5, "layout": "example",
         "title": str(data.get("example_title") or f"{name} · 例题精讲")[:40],
         "bullets": [str(b) for b in data.get("example_bullets")][:5],
         "image_suggestion": "", "formula_latex": "",
         "notes": str(data.get("example_notes") or "")},
        {"page_no": 6, "layout": "content", "title": "生活中的例子",
         "bullets": [str(b) for b in (data.get("life_bullets") or [])][:4],
         "image_suggestion": "", "formula_latex": "", "notes": ""},
    ]


def _fill_missing_ppts(ctx, payload, subject, owner_id, owner_role, db,
                       KnowledgeTag, KnowledgeTagExt, PPTPage, PPT, KnowledgeRelation):
    tags = list(KnowledgeTag.objects.filter(subject=subject).order_by("id"))
    has = set(PPTPage.objects.filter(tag_id__in=[t.id for t in tags])
              .values_list("tag_id", flat=True))
    missing = [t for t in tags if t.id not in has]
    total = len(missing)
    done = 0
    failed = []
    level_cn = {"remember": "识记", "understand": "理解",
                "apply": "应用", "analyze": "分析"}
    for i, t in enumerate(missing, 1):
        ctx.update(max(1, int((i - 1) / max(total, 1) * 95)),
                   f"补齐PPT {i}/{total}：{t.name}")
        try:
            ext = KnowledgeTagExt.objects.filter(tag_id=t.id).first()
            desc = (getattr(ext, "desc", "") or "").strip() or f"{t.name} 的核心概念与教学要点。"
            lvl = level_cn.get(getattr(ext, "cognitive_level", ""), "理解")
            diff = int((getattr(ext, "difficulty", 0.5) or 0.5) * 100)
            pre = list(KnowledgeRelation.objects.filter(
                to_tag_id=t.id, relation_type="prerequisite", is_deleted=0)
                .values_list("from_tag_id", flat=True))
            pre_names = list(KnowledgeTag.objects.filter(id__in=pre)
                             .values_list("name", flat=True))[:4]
            pages = [
                {"page_no": 1, "layout": "cover", "title": t.name,
                 "bullets": [f"课程：{subject}", f"认知层级：{lvl}"], "image_suggestion": ""},
                {"page_no": 2, "layout": "toc", "title": "本节内容",
                 "bullets": ["概念定义", "学习要求", "例题精讲", "生活中的例子", "课堂小结"],
                 "image_suggestion": ""},
                {"page_no": 3, "layout": "content", "title": "概念定义",
                 "bullets": [s for s in desc.replace("；", "。").split("。") if s][:4],
                 "image_suggestion": ""},
                {"page_no": 4, "layout": "content", "title": "学习要求",
                 "bullets": [f"认知层级：{lvl}", f"建议难度：{diff}%",
                             ("先修知识：" + "、".join(pre_names)) if pre_names else "本知识点为入门概念"],
                 "image_suggestion": ""},
            ]
            pages += _example_pages(t.name, desc, subject)
            pages.append({"page_no": 7, "layout": "summary", "title": "课堂小结",
                          "bullets": ["掌握核心定义", "会做本课例题并说明思路",
                                      "能用生活场景解释知识点", "厘清与先修知识的关系"],
                          "image_suggestion": ""})
            title = f"{t.name} · 知识点课件"
            ppt = PPT(owner_id=owner_id, title=title, subject=subject,
                      template="cs", owner_role=owner_role, status="ready")
            db.add(ppt)
            db.commit()
            for p in pages:
                db.add(PPTPage(ppt_id=ppt.id, page_no=p["page_no"],
                               layout=p["layout"], title=p["title"],
                               bullets_json=p["bullets"], image_suggestion="",
                               formula_latex="", tag_id=t.id, notes=p.get("notes", "")))
            db.flush()
            file_path = pptx_service.render_pptx(pages, title, "cs")
            ppt.file_path = file_path
            ppt.cover_json = pptx_service.build_pages_preview(pages)
            db.commit()
            _register_resource(db, "pptx", ppt.id, title, owner_id,
                               subject=subject, file_path=file_path)
            done += 1
        except Exception as e:      # 单个失败不阻断整体补齐
            db.rollback()
            failed.append({"tag_id": t.id, "name": t.name, "error": str(e)[:120]})
    return {"total": total, "done": done, "failed": failed, "subject": subject}


@register("course_generate")
def h_course_generate(ctx, payload):
    """教师创建课程后：AI 生成知识点 → 自动构建该课程独立知识图谱"""
    from django.db import close_old_connections
    close_old_connections()
    from api.models import Course, KnowledgeTag, KnowledgeTagExt
    from zhgou_zhiyan.services import graph_service

    cid = int(payload["course_id"])
    name = payload["name"]
    desc = payload.get("description") or ""
    count = int(payload.get("count") or 16)
    course = Course.objects.filter(pk=cid).first()
    if not course:
        return {"error": "课程不存在"}
    try:
        ctx.update(5, "AI 规划课程知识点…")
        system = ("你是课程知识工程专家（Luna）。请根据课程名称与描述规划一组由浅入深、"
                  "覆盖完整的知识点，只输出合法JSON："
                  '{"nodes":[{"name":"<知识点名，不超过20字>",'
                  '"desc":"<一句话学科定义，不超过50字>",'
                  '"cognitive_level":"remember|understand|apply|analyze",'
                  '"difficulty":<0~1小数>}]}')
        user = (f"课程名称：{name}\n课程描述：{desc or '无'}\n"
                f"请规划约 {count} 个知识点，名称不能重复，覆盖课程主要章节。")
        data = llm_client.chat_json(system, user, max_tokens=6000, role="content")
        created = 0
        for it in (data.get("nodes") or [])[:60]:
            nm = str(it.get("name") or "").strip()[:100]
            if not nm:
                continue
            tag, is_new = KnowledgeTag.objects.get_or_create(
                name=nm, subject=name,
                defaults={"course_id": cid, "source": "ai"})
            if not is_new:
                continue
            created += 1
            lvl = str(it.get("cognitive_level") or "understand")
            if lvl not in ("remember", "understand", "apply", "analyze"):
                lvl = "understand"
            try:
                diff = max(0.0, min(1.0, float(it.get("difficulty") or 0.5)))
            except Exception:
                diff = 0.5
            KnowledgeTagExt.objects.update_or_create(
                tag_id=tag.id,
                defaults={"cognitive_level": lvl, "difficulty": diff,
                          "desc": str(it.get("desc") or "")[:200],
                          "curriculum_code": "", "is_teacher_edited": 0})
            try:
                vector_service.register_tag(tag.id, tag.name, tag.subject)
            except Exception:
                pass

        ctx.update(45, f"已生成 {created} 个知识点，开始自动连线…")
        r = graph_service.build_graph(
            name, progress_cb=lambda f, m: ctx.update(45 + int(f * 0.5), m))
        Course.objects.filter(pk=cid).update(status="ready")
        return {"course_id": cid, "nodes": created, **r}
    except Exception:
        Course.objects.filter(pk=cid).update(status="failed")
        raise


@register("verity_review")
def h_verity_review(ctx, payload):
    """Verity：内容校验（讲稿/PPT文案 → 教材证据比对 → 拦截待审）"""
    from django.db import close_old_connections
    close_old_connections()
    from zhgou_zhiyan.services import review_service
    ctx.update(5, "Verity 审查启动…")
    r = review_service.review_target(
        payload["target_type"], payload["target_id"],
        progress_cb=lambda f, m: ctx.update(int(f * 100), m))
    return r


@register("juno_micro_lesson")
def h_juno_micro_lesson(ctx, payload):
    """Juno：单知识点5分钟微课。复用该知识点现有课件页 → 组mini-PPT →
    短讲稿 → 讲解视频（Prism 路由自动决定哪些页走 Manim）。
    payload: {tag_id, owner_id}"""
    from django.db import close_old_connections
    close_old_connections()
    from api.models import PPT as DPPT, PPTPage as DPPTPage
    from api.models import Lecture as DLec
    from zhgou_zhiyan.services import teacher_agent_service
    tag_id = payload["tag_id"]
    tag = KnowledgeTag.objects.filter(pk=tag_id).first()
    if not tag:
        return {"error": "知识点不存在"}
    # 自动重试时：清掉上一轮失败留下的孤儿微课（同名PPT+未完成lecture），重新起链
    if payload.get("retry_attempt"):
        for old_lec in DLec.objects.filter(
                owner_id=payload["owner_id"],
                status__in=("generating", "failed", "queued")):
            op = DPPT.objects.filter(pk=old_lec.ppt_id,
                                     title=f"微课·{tag.name}").first()
            if op:
                DPPTPage.objects.filter(ppt_id=op.id).delete()
                op.delete()
                old_lec.delete()
    ctx.update(5, f"Juno：微课《{tag.name}》组页…")
    pages = teacher_agent_service.plan_micro_pages(tag_id)
    if not pages:
        return {"error": f"『{tag.name}』还没有可用课件页"}
    # 新PPT壳 + 复制页（notes 带 [定稿] 保留原讲稿风格线索）
    ppt = DPPT(owner_id=payload["owner_id"], owner_role="teacher",
               title=f"微课·{tag.name}", subject=tag.subject,
               template="cs", status="ready")
    ppt.save()
    for i, pg in enumerate(pages, 1):
        DPPTPage(ppt_id=ppt.id, page_no=i, layout=pg["layout"],
                 title=pg["title"], bullets_json=pg["bullets"],
                 image_suggestion=pg["image_suggestion"],
                 formula_latex=pg["formula"], tag_id=tag_id,
                 notes=pg["notes"]).save()
    ctx.update(15, "生成微课讲解视频…")
    lec = DLec(ppt_id=ppt.id, owner_id=payload["owner_id"], owner_role="teacher",
               subject=tag.subject, style="plain", include_board=1, target_minutes=3,
               status="generating")
    lec.save()
    _orig = ctx.update

    def scale(p, s=""):
        _orig(15 + int(83 * p / 100), s)
    ctx.update = scale
    try:
        h_lecture_generate(ctx, {"lecture_id": lec.id, "inline": True,
                                 "skip_review": True})
    finally:
        ctx.update = _orig
    return {"ppt_id": ppt.id, "lecture_id": lec.id, "tag": tag.name}


@register("juno_batch_micro")
def h_juno_batch_micro(ctx, payload):
    """Juno：批量微课扇出（逐知识点提交独立任务，泳道 graph_id 关联）"""
    from django.db import close_old_connections
    close_old_connections()
    from zhgou_zhiyan.core.task_queue import submit as _submit
    tag_ids = payload.get("tag_ids") or []
    owner = payload["owner_id"]
    gid = payload.get("graph_id") or 0
    ids = []
    for i, tid in enumerate(tag_ids):
        ctx.update(int(90 * (i + 1) / max(len(tag_ids), 1)), f"派发微课 {i + 1}/{len(tag_ids)}…")
        ids.append(_submit("juno_micro_lesson", {"tag_id": tid, "owner_id": owner},
                           owner, ref_id=tid))
    return {"dispatched": len(ids), "task_ids": ids, "graph_id": gid}


@register("ask_generate")
def h_ask_generate(ctx, payload):
    """学生提问申请 → 教师通过后自动生成专属讲解视频。
    链路：LLM把问题扩写成讲解素材 → 复用PPT流水线 → 讲稿(自动过审) → 视频。"""
    from django.db import close_old_connections
    close_old_connections()
    from api.models import AskRequest, Asset, Lecture as DLec
    from zhgou_zhiyan.services import llm_client
    ask = AskRequest.objects.filter(pk=payload["ask_id"]).first()
    if not ask:
        return {"error": "申请不存在"}
    ctx.update(4, "把问题扩写成讲解素材…")
    stu = User.objects.filter(pk=ask.user_id).first()
    try:
        material = llm_client.chat(
            [{"role": "system", "content":
              "你是备课助手。学生提出了一个没听懂的问题，请把它扩写成一段可直接做课件的讲解素材："
              "先复述问题核心，再分3-5个层次讲透（概念→原理→例子→易错点），400-700字，纯文本。"},
             {"role": "user", "content": f"学生（{stu.class_name or ''}）的问题：{ask.question}"}],
            temperature=0.4, max_tokens=1200)
    except Exception as e:
        ask.status = "pending"
        ask.note = f"自动生成失败待重试：{str(e)[:80]}"
        ask.save(update_fields=["status", "note"])
        return {"error": f"素材生成失败：{str(e)[:80]}"}
    title = ("答疑 · " + ask.question)[:60]
    asset = Asset.objects.create(owner_id=payload["owner_id"], type="text",
                                 title=title, content=material,
                                 extra_json={"len": len(material), "from_ask": ask.id})
    ctx.update(12, "生成讲解课件…")
    ppt_res = h_ppt_generate(ctx, {"owner_id": payload["owner_id"],
                                   "owner_role": "teacher",
                                   "asset_id": asset.id, "page_hint": 5})
    ppt_id = ppt_res["ppt_id"]
    ctx.update(55, "生成讲解视频…")
    lec = DLec(ppt_id=ppt_id, owner_id=payload["owner_id"], owner_role="teacher",
               style="plain", include_board=1, target_minutes=2,
               script_reviewed=1, status="generating")
    lec.save()
    ask.ppt_id = ppt_id
    ask.lecture_id = lec.id
    ask.save(update_fields=["ppt_id", "lecture_id"])
    _orig = ctx.update

    def scale(p, s=""):
        _orig(55 + int(43 * p / 100), s)
    ctx.update = scale
    try:
        h_lecture_generate(ctx, {"lecture_id": lec.id, "inline": True,
                                 "skip_review": True})
    finally:
        ctx.update = _orig
    ask.status = "done"
    ask.save(update_fields=["status"])
    # 资源索引由 h_lecture_generate 内部 _register_resource 统一登记，此处勿重复
    return {"lecture_id": lec.id, "ppt_id": ppt_id, "ask_id": ask.id}
