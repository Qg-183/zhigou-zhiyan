# -*- coding: utf-8 -*-
"""Django ORM 模型 —— 与 FastAPI 版 zhgou_zhiyan/core/models.py 逐列等价。

迁移原则（实现口径：真正使用 Django 框架，不是壳）：
- db_table / name 与原 SQL 完全一致 → 同一份 SQLite/MySQL 文件两边都能读；
- JSONField 用 Django 内置（SQLite 落 TEXT、MySQL 落 JSON，自动序列化）；
- 原 Integer 0/1 布尔位保持 IntegerField（不改成 BooleanField），
  保证序列化值与 FastAPI 版逐字节一致，前端零感知；
- Enum → TextChoices（DB 层即 varchar，与原 MySQL enum 取值兼容）。
"""
from django.db import models


class User(models.Model):
    ROLE_CHOICES = [("teacher", "teacher"), ("student", "student"), ("admin", "admin")]
    username = models.CharField(max_length=64, unique=True)
    password_hash = models.CharField(max_length=128)
    role = models.CharField(max_length=10, default="student", choices=ROLE_CHOICES)
    display_name = models.CharField(max_length=64, default="")
    class_name = models.CharField(max_length=64, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "users"


class Asset(models.Model):
    type = models.CharField(max_length=16)   # text/doc/handwriting/video
    owner_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    content = models.TextField(null=True, blank=True, default="")
    raw_content = models.TextField(null=True, blank=True, default="")
    file_path = models.CharField(max_length=512, default="")
    duration = models.FloatField(default=0)
    extra_json = models.JSONField(default=dict, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "assets"


class HwNote(models.Model):
    user_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    image_path = models.CharField(max_length=512, default="")
    pre_path = models.CharField(max_length=512, default="")
    sample_dir = models.CharField(max_length=512, default="")
    raw_text = models.TextField(default="", blank=True)
    normalized_text = models.TextField(default="", blank=True)
    corrected_text = models.TextField(default="", blank=True)
    lines_json = models.JSONField(default=list, null=True, blank=True)
    avg_confidence = models.FloatField(default=0)
    model_source = models.CharField(max_length=12, default="official")
    need_review = models.IntegerField(default=0)
    status = models.CharField(max_length=12, default="pending")
    asset_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hw_notes"


class HwSample(models.Model):
    note_id = models.IntegerField(null=True, blank=True)
    user_id = models.IntegerField(null=True, blank=True)
    crop_path = models.CharField(max_length=512, default="")
    ocr_text = models.TextField(null=True, blank=True, default="")
    correct_text = models.TextField(null=True, blank=True, default="")
    confidence = models.FloatField(default=0)
    used = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hw_samples"


class VideoSegment(models.Model):
    """页级片段缓存（内容寻址）——与 FastAPI 版同表同义"""
    segment_key = models.CharField(max_length=64, unique=True)
    ppt_id = models.IntegerField()
    page_no = models.IntegerField()
    knowledge_point_id = models.IntegerField(null=True, blank=True)
    template_id = models.CharField(max_length=64, default="generic-teaching-v1")
    page_role = models.CharField(max_length=32, default="content")
    render_mode = models.CharField(max_length=32, default="static")
    script_hash = models.CharField(max_length=64)
    voice_id = models.CharField(max_length=64)
    speed = models.FloatField(default=1.0)
    video_path = models.CharField(max_length=512)
    audio_path = models.CharField(max_length=512)
    subtitle_path = models.CharField(max_length=512, default="")
    duration_sec = models.FloatField(default=0)
    render_ms = models.IntegerField(default=0)
    file_bytes = models.IntegerField(default=0)
    hit_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    last_hit_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "video_segment"


class LessonVideo(models.Model):
    ppt_id = models.IntegerField()
    owner_id = models.IntegerField()
    owner_role = models.CharField(max_length=16, default="teacher")
    status = models.CharField(max_length=16, default="pending")
    segment_keys = models.JSONField(default=list)
    storyboard = models.JSONField(default=list, null=True, blank=True)
    total_duration = models.FloatField(default=0)
    video_path = models.CharField(max_length=512, default="")
    subtitle_path = models.CharField(max_length=512, default="")
    reused_count = models.IntegerField(default=0)
    rendered_count = models.IntegerField(default=0)
    saved_ms = models.IntegerField(default=0)
    error_msg = models.CharField(max_length=1024, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "lesson_video"


class SegmentReuseLog(models.Model):
    segment_id = models.IntegerField()
    segment_key = models.CharField(max_length=64)
    lesson_video_id = models.IntegerField()
    user_id = models.IntegerField(null=True, blank=True)
    source_ppt_id = models.IntegerField(null=True, blank=True)
    saved_ms = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "segment_reuse_log"


class SegmentRenderLock(models.Model):
    segment_key = models.CharField(max_length=64, primary_key=True)
    locked_by = models.CharField(max_length=64)
    locked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "segment_render_lock"


class UploadSession(models.Model):
    file_key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    filename = models.CharField(max_length=255, null=True, blank=True)
    total_chunks = models.IntegerField(null=True, blank=True)
    chunk_size = models.IntegerField(null=True, blank=True)
    uploaded_chunks = models.JSONField(default=list, null=True, blank=True)
    status = models.CharField(max_length=12, default="pending")
    owner_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "upload_sessions"


class VideoTranscript(models.Model):
    asset_id = models.IntegerField(null=True, blank=True)
    srt_path = models.CharField(max_length=512, default="")
    segments_json = models.JSONField(default=list, null=True, blank=True)
    avg_confidence = models.FloatField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "video_transcripts"


class Course(models.Model):
    """教师创建的课程；课程名同时作为知识点/图谱的 subject 分区键"""
    name = models.CharField(max_length=32, unique=True)
    description = models.CharField(max_length=255, default="")
    owner_id = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, default="ready")   # generating/ready/failed
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "courses"


class KnowledgeTag(models.Model):
    name = models.CharField(max_length=128)
    subject = models.CharField(max_length=32, default="计算机")
    course_id = models.IntegerField(null=True, blank=True, db_index=True)
    chroma_id = models.CharField(max_length=64, default="")
    source = models.CharField(max_length=8, default="ai")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "knowledge_tags"
        unique_together = (("name", "subject"),)


class KnowledgeRelation(models.Model):
    from_tag_id = models.IntegerField(null=True, blank=True)
    to_tag_id = models.IntegerField(null=True, blank=True)
    relation_type = models.CharField(max_length=16, default="related")
    # prerequisite先修/related关联/extends延伸（Luna 建图；低置信边不参与推荐）
    confidence = models.FloatField(default=0.8)
    source = models.CharField(max_length=8, default="ai")   # ai/teacher（教师修订优先）
    # AI 判定/算法补全说明（前端 tooltip 与教师审核依据）
    reason = models.CharField(max_length=128, default="")
    # 教师删除的 AI 边软删除为 teacher+is_deleted=1（黑名单，AI 重建不复活）
    is_deleted = models.IntegerField(default=0)
    # 是否为弱连通分量缝合时的算法兜底补全边
    is_auto_bridged = models.IntegerField(default=0)

    class Meta:
        db_table = "knowledge_relations"


class VideoOutline(models.Model):
    asset_id = models.IntegerField(null=True, blank=True)
    transcript_id = models.IntegerField(null=True, blank=True)
    owner_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    subject = models.CharField(max_length=32, default="计算机")
    status = models.CharField(max_length=12, default="draft")
    node_count = models.IntegerField(default=0)
    type_stats = models.JSONField(default=dict, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "video_outlines"


class VideoOutlineNode(models.Model):
    outline_id = models.IntegerField(null=True, blank=True)
    parent_id = models.IntegerField(null=True, blank=True)
    sort_no = models.IntegerField(default=0)
    node_type = models.CharField(max_length=16, default="section")
    title = models.CharField(max_length=255, default="")
    content = models.TextField(default="", blank=True)
    hints_json = models.JSONField(default=list, null=True, blank=True)
    time_start = models.FloatField(default=0)
    time_end = models.FloatField(default=0)
    tag_id = models.IntegerField(null=True, blank=True)
    refs_json = models.JSONField(default=list, null=True, blank=True)

    class Meta:
        db_table = "video_outline_nodes"
        ordering = ["sort_no"]


class PPT(models.Model):
    owner_id = models.IntegerField(null=True, blank=True)
    outline_id = models.IntegerField(null=True, blank=True)
    asset_id = models.IntegerField(null=True, blank=True)
    weakness_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    subject = models.CharField(max_length=32, default="计算机")
    template = models.CharField(max_length=32, default="cs")
    owner_role = models.CharField(max_length=10, default="teacher")
    status = models.CharField(max_length=10, default="draft")
    file_path = models.CharField(max_length=512, default="")
    cover_json = models.JSONField(default=dict, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ppts"


class PPTPage(models.Model):
    ppt_id = models.IntegerField()
    page_no = models.IntegerField()
    layout = models.CharField(max_length=12, default="content")
    title = models.CharField(max_length=255, default="")
    bullets_json = models.JSONField(default=list, null=True, blank=True)
    image_suggestion = models.CharField(max_length=512, default="")
    image_path = models.CharField(max_length=512, default="")
    formula_latex = models.TextField(default="", blank=True)
    tag_id = models.IntegerField(null=True, blank=True)
    notes = models.TextField(default="", blank=True)

    class Meta:
        db_table = "ppt_pages"
        ordering = ["page_no"]


class Lecture(models.Model):
    ppt_id = models.IntegerField(null=True, blank=True)
    owner_id = models.IntegerField(null=True, blank=True)
    owner_role = models.CharField(max_length=10, default="teacher")
    subject = models.CharField(max_length=32, default="计算机")
    style = models.CharField(max_length=10, default="plain")
    voice = models.CharField(max_length=64, default="")
    speed = models.CharField(max_length=8, default="+0%")
    target_minutes = models.IntegerField(default=0)
    include_board = models.IntegerField(default=1)
    script_reviewed = models.IntegerField(default=0)   # 讲稿教师审核（1=已审可渲染）
    status = models.CharField(max_length=12, default="queued")
    video_path = models.CharField(max_length=512, default="")
    duration = models.FloatField(default=0)
    storyboard_json = models.JSONField(default=list, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "lectures"


class LecturePage(models.Model):
    lecture_id = models.IntegerField(null=True, blank=True)
    page_no = models.IntegerField(null=True, blank=True)
    script_text = models.TextField(default="", blank=True)
    audio_path = models.CharField(max_length=512, default="")
    audio_duration = models.FloatField(default=0)
    video_clip = models.CharField(max_length=512, default="")
    start_sec = models.FloatField(default=0)
    end_sec = models.FloatField(default=0)
    highlight_selector = models.CharField(max_length=64, default="")

    class Meta:
        db_table = "lecture_pages"
        ordering = ["page_no"]


class Quiz(models.Model):
    ppt_id = models.IntegerField(null=True, blank=True)
    owner_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    class_name = models.CharField(max_length=64, default="")
    total_score = models.IntegerField(default=0)
    status = models.CharField(max_length=12, default="draft")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "quizzes"


class QuizQuestion(models.Model):
    quiz_id = models.IntegerField(null=True, blank=True)
    seq = models.IntegerField(default=1)
    q_type = models.CharField(max_length=10, default="single")
    stem = models.TextField()
    options_json = models.JSONField(default=list, null=True, blank=True)
    answer = models.TextField(default="", blank=True)
    explanation = models.TextField(default="", blank=True)
    score = models.IntegerField(default=5)
    tag_id = models.IntegerField(null=True, blank=True)
    source = models.CharField(max_length=8, default="ai")

    class Meta:
        db_table = "quiz_questions"
        ordering = ["seq"]


class QuizAttempt(models.Model):
    quiz_id = models.IntegerField(null=True, blank=True)
    user_id = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, default="ongoing")
    total_score = models.FloatField(default=0)
    correct_rate = models.FloatField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    duration_sec = models.IntegerField(default=0)

    # 共享代码 handlers 里 `for it in at.items` 沿用了 SQLA 关系名，
    # Django 反向管理器需 .all()；此 property 让两种写法通用（迁移零改动）
    @property
    def items(self):
        return list(AttemptItem.objects.filter(attempt_id=self.id))

    class Meta:
        db_table = "quiz_attempts"


class AttemptItem(models.Model):
    attempt_id = models.IntegerField(null=True, blank=True)
    question_id = models.IntegerField(null=True, blank=True)
    user_answer = models.TextField(default="", blank=True)
    is_correct = models.IntegerField(default=0)
    score = models.FloatField(default=0)
    auto = models.IntegerField(default=1)
    ai_feedback = models.TextField(default="", blank=True)
    duration_sec = models.IntegerField(default=0)

    class Meta:
        db_table = "attempt_items"


class WeaknessItem(models.Model):
    user_id = models.IntegerField(null=True, blank=True)
    tag_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    digest = models.TextField(default="", blank=True)
    error_count = models.IntegerField(default=0)
    wrong_question_ids = models.JSONField(default=list, null=True, blank=True)
    mastery = models.CharField(max_length=12, default="weak")
    mastery_theta = models.FloatField(default=0.2)   # 简化BKT连续掌握度0~1（Sage）
    theta_ci = models.FloatField(default=0.1)        # 置信半径（半宽）
    related_video_id = models.IntegerField(null=True, blank=True)
    related_ppt_id = models.IntegerField(null=True, blank=True)
    related_page = models.IntegerField(default=0)
    student_note = models.TextField(default="", blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "weakness_items"


class StudentWork(models.Model):
    user_id = models.IntegerField(null=True, blank=True)
    weakness_ids = models.JSONField(default=list, null=True, blank=True)
    ppt_id = models.IntegerField(null=True, blank=True)
    lecture_id = models.IntegerField(null=True, blank=True)
    title = models.CharField(max_length=255, default="")
    review_status = models.CharField(max_length=12, default="pending")
    teacher_comment = models.TextField(default="", blank=True)
    annotations_json = models.JSONField(default=list, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "student_works"


class ResourceItem(models.Model):
    res_type = models.CharField(max_length=20)
    ref_id = models.IntegerField()
    name = models.CharField(max_length=255, default="")
    subject = models.CharField(max_length=32, default="")
    owner_id = models.IntegerField(null=True, blank=True)
    tag_id = models.IntegerField(null=True, blank=True)
    file_path = models.CharField(max_length=512, default="")
    audit_status = models.CharField(max_length=12, default="approved")
    size_bytes = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "resource_items"


class VideoNote(models.Model):
    """视频学习页笔记：文字 + 可选视频截图（canvas 抓帧上传）"""
    lecture_id = models.IntegerField()
    user_id = models.IntegerField(null=True, blank=True)
    page_no = models.IntegerField(default=0)        # 记录时所在讲解页
    sec = models.FloatField(default=0)              # 记录时视频时间点（点击可跳回）
    text = models.TextField(default="", blank=True)
    image_path = models.CharField(max_length=512, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "video_notes"
        ordering = ["-id"]


class Task(models.Model):
    task_type = models.CharField(max_length=48)
    ref_id = models.IntegerField(default=0)
    owner_id = models.IntegerField(null=True, blank=True)
    agent = models.CharField(max_length=12, default="")   # luna/verity/prism/sage/juno（编排泳道）
    graph_id = models.IntegerField(default=0)             # 教学生产图ID（同链任务共享）
    stage_no = models.IntegerField(default=0)             # 链内阶段序号（泳道排序）
    status = models.CharField(max_length=12, default="queued")
    progress = models.IntegerField(default=0)
    stage = models.CharField(max_length=128, default="")
    payload_json = models.JSONField(default=dict, null=True, blank=True)
    result_json = models.JSONField(default=dict, null=True, blank=True)
    error_msg = models.TextField(default="", blank=True)
    cancel_requested = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tasks"


# ==================== 多智能体升级（2026-12）扩展 ====================
# 原则：能扩展现有表就不新建。KnowledgeTag/KnowledgeRelation 即图谱底座，
# VideoSegment 即渲染资产缓存，Task 即 Agent 执行载体。

class KnowledgeTagExt(models.Model):
    """图谱节点扩展属性（1:1 挂 knowledge_tags，独立表避免动主模型迁移风险）"""
    tag = models.OneToOneField(KnowledgeTag, on_delete=models.CASCADE,
                               related_name="ext", db_column="tag_id")
    curriculum_code = models.CharField(max_length=64, default="")  # 课标条目号
    cognitive_level = models.CharField(max_length=12, default="understand")
    # remember识记/understand理解/apply应用/analyze分析（布鲁姆，Sage层级变式消费）
    difficulty = models.FloatField(default=0.5)                     # 0~1，Luna 初估+Sage 校准
    desc = models.TextField(default="", blank=True)
    # 教师微调标记：1=教师改过，AI 重建节点属性时不覆盖
    is_teacher_edited = models.IntegerField(default=0)

    class Meta:
        db_table = "knowledge_tag_ext"


class KnowledgeGraphSnapshot(models.Model):
    """教师同步给学生的正式图谱快照（草稿/发布态隔离）

    - 教师工作区始终读写 KnowledgeTag/KnowledgeRelation 实时数据（draft）；
    - 点击「同步给学生」时冻结为一条快照，学生端只读该快照；
    - class_name 为空串表示全学科通用，非空表示仅同步给该班级。
    """
    subject = models.CharField(max_length=32, default="计算机")
    class_name = models.CharField(max_length=64, default="", blank=True)
    version = models.IntegerField(default=1)
    graph_data = models.JSONField(default=dict)        # {nodes, edges, stats} 完整冻结
    sync_note = models.CharField(max_length=128, default="", blank=True)
    published_by = models.IntegerField(default=0)
    published_at = models.DateTimeField(auto_now_add=True)
    is_active = models.IntegerField(default=1)         # 同作用域仅最新版本为1

    class Meta:
        db_table = "knowledge_graph_snapshots"
        ordering = ["-version"]


class ContentReview(models.Model):
    """Verity 校验记录：claim→evidence→verdict，教师裁决留痕"""
    target_type = models.CharField(max_length=24)     # lecture_script/ppt_text/quiz
    target_id = models.IntegerField()
    claim = models.TextField()                        # 原子知识声明
    evidence = models.JSONField(default=list)         # [{source, quote, score}]
    verdict = models.CharField(max_length=8, default="pass")   # pass/flag/block
    confidence = models.FloatField(default=0.0)
    reason = models.TextField(default="", blank=True)
    rewrite = models.TextField(default="", blank=True)         # 自动改写结果
    teacher_action = models.CharField(max_length=12, default="")  # ''/confirm/reject/fix
    teacher_note = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_reviews"
        ordering = ["-id"]


class AgentRunLog(models.Model):
    """全链路 Agent 调用追踪（输入/输出摘要/模型/token/耗时/降级事件）"""
    agent = models.CharField(max_length=12)           # luna/verity/prism/sage/juno
    task_id = models.IntegerField(default=0)
    action = models.CharField(max_length=48)          # 例 manim_generate/review_claim
    model = models.CharField(max_length=48, default="")
    tokens = models.IntegerField(default=0)
    ms = models.IntegerField(default=0)
    ok = models.IntegerField(default=1)
    degraded = models.CharField(max_length=48, default="")   # 降级去向，空=未降级
    detail = models.JSONField(default=dict)

    class Meta:
        db_table = "agent_run_log"
        ordering = ["-id"]


class AskRequest(models.Model):
    """学生不懂知识点 → 上报教师 → 教师审核 → 一键生成专属讲解视频"""
    user_id = models.IntegerField()                  # 提问学生
    question = models.TextField()
    source = models.CharField(max_length=16, default="manual")   # manual/assistant/weakness
    status = models.CharField(max_length=12, default="pending")  # pending/accepted/rejected/done
    note = models.TextField(default="", blank=True)  # 教师批注（reject原因等）
    ppt_id = models.IntegerField(null=True, blank=True)
    lecture_id = models.IntegerField(null=True, blank=True)
    accepted_by = models.IntegerField(null=True, blank=True)     # 处理教师
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ask_requests"
        ordering = ["-id"]
