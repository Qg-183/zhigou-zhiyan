# -*- coding: utf-8 -*-
"""异步任务队列（线程池 worker + MySQL 任务表状态机）

设计要点（前端所有生成类操作统一走这里）：
- submit(task_type, payload, owner_id) 入队即返回 task_id，不阻塞请求
- worker 从 queued 队列取任务执行，注册 handler：task_handlers[task_type]
- 每个阶段调用 ctx.update(progress, stage) 写库 → 前端轮询/SSE 实时进度
- ctx.check_cancelled() 在阶段边界检查取消位 → status=cancelled
- 任务内部若需新子任务（如 work_generate = ppt_generate + lecture_generate），
  handler 直接复用同一函数链，不再入队，保证进度是整体连续值
"""
import json
import os
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from .database import db_session
from .models import Task

task_handlers = {}  # task_type -> fn(ctx, payload: dict)


def register(task_type):
    def deco(fn):
        task_handlers[task_type] = fn
        return fn
    return deco


class TaskContext:
    """传给 handler 的上下文：进度上报 / 取消检查 / 结果写回"""

    def __init__(self, task_id):
        self.task_id = task_id
        self._cancel = False

    def update(self, progress: int, stage: str = ""):
        # SQLite 兜底：即便个别写路径与网络长事务短暂交叠，busy_timeout(20s)
        # 仍超时抛 locked 时，短退避重试；MySQL 下该异常不会出现，零影响。
        for attempt in range(4):
            try:
                with db_session() as db:
                    t = db.get(Task, self.task_id)
                    if t:
                        t.progress = min(int(progress), 99)
                        if stage:
                            t.stage = stage
                        db.commit()
                        self._cancel = bool(t.cancel_requested)
                return
            except Exception as e:
                if "database is locked" not in str(e) or attempt == 3:
                    raise
                time.sleep(1.5 * (attempt + 1))

    def check_cancelled(self):
        for attempt in range(4):
            try:
                with db_session() as db:
                    db.refresh(t := db.get(Task, self.task_id))
                    if t and (t.cancel_requested or t.status == "cancelled"):
                        raise TaskCancelled(self.task_id)
                return
            except TaskCancelled:
                raise
            except Exception as e:
                if "database is locked" not in str(e) or attempt == 3:
                    raise
                time.sleep(1.5 * (attempt + 1))

    def is_cancelled(self) -> bool:
        try:
            self.check_cancelled()
            return False
        except TaskCancelled:
            return True


class TaskCancelled(Exception):
    pass


def submit(task_type: str, payload: dict, owner_id: int, ref_id: int = 0) -> int:
    """入队，返回 task_id"""
    with db_session() as db:
        t = Task(task_type=task_type, payload_json=payload,
                 owner_id=owner_id, ref_id=ref_id, status="queued")
        db.add(t)
        db.commit()
        return t.id


def _cleanup_failed_work(payload):
    """work_generate 重试前清半成品：删除该用户最近一条无成片的失败作品及其PPT"""
    try:
        from api.models import StudentWork, PPT, PPTPage, Lecture
        from zhgou_zhiyan.core.utils import safe_remove
        w = (StudentWork.objects.filter(user_id=payload["user_id"])
             .order_by("-id").first())
        if w and not w.lecture_id:
            if w.ppt_id:
                p = PPT.objects.filter(pk=w.ppt_id).first()
                if p:
                    if p.file_path:
                        safe_remove(os.path.abspath(p.file_path))
                    PPTPage.objects.filter(ppt_id=p.id).delete()
                    p.delete()
            w.delete()
    except Exception:
        pass


def _run_task(task_id: int):
    with db_session() as db:
        t = db.get(Task, task_id)
        if not t or t.status != "queued":
            return
        t.status = "running"
        t.stage = "任务开始"
        db.commit()
        task_type, payload = t.task_type, t.payload_json or {}

    ctx = TaskContext(task_id)
    handler = task_handlers.get(task_type)
    try:
        if not handler:
            raise RuntimeError(f"未注册的任务处理器: {task_type}")
        result = handler(ctx, payload) or {}
        with db_session() as db:
            t = db.get(Task, task_id)
            t.status, t.progress, t.stage = "done", 100, "完成"
            t.result_json = json.loads(json.dumps(result, ensure_ascii=False, default=str))
            db.commit()
    except TaskCancelled:
        with db_session() as db:
            t = db.get(Task, task_id)
            t.status, t.stage = "cancelled", "已取消"
            db.commit()
    except BaseException as e:      # BaseException：子进程崩溃级挂起等也不留假running
        traceback.print_exc()
        with open("data_store/task_errors.log", "a", encoding="utf-8") as _f:
            _f.write(f"\n=== task={task_id} type={task_type} ===\n{traceback.format_exc()}")
        # 自动重试：生成类任务失败对用户不可见，静默重派（退避后回 queued）
        _retry_max = {"juno_micro_lesson": 2, "work_generate": 1,
                      "clip_render": 1, "quiz_generate": 1}
        _att = (payload.get("retry_attempt") or 0)
        if task_type in _retry_max and _att < _retry_max[task_type]:
            try:
                if task_type == "work_generate":
                    # 清理本轮失败产生的半成品作品（含其PPT/视频文件），防孤儿
                    _cleanup_failed_work(payload)
                import time as _tt
                _tt.sleep(6 * (_att + 1))
                new_payload = dict(payload)
                new_payload["retry_attempt"] = _att + 1
                with db_session() as db:
                    t = db.get(Task, task_id)
                    t.status, t.progress, t.stage = "queued", 0, "自动重试中"
                    t.payload_json = new_payload
                    t.error_msg = ""
                    db.commit()
                return
            except Exception:
                pass
        try:
            with db_session() as db:
                t = db.get(Task, task_id)
                t.status, t.stage = "failed", "失败"
                t.error_msg = f"{e.__class__.__name__}: {e}"[:2000]
                db.commit()
        except Exception:
            pass


class TaskQueue:
    """DB 轮询式队列：简单可靠，任务状态天然持久化（重启不丢历史，可续跑queued）"""

    def __init__(self, workers: int = 3):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="task")
        self._stop = threading.Event()

    def start(self):
        # 孤儿回收：进程被杀时 running 任务无人写回结果，重启统一标 failed
        # （否则任务中心/前端轮询永远卡在假 running）
        with db_session() as db:
            orphans = db.query(Task).filter(Task.status == "running").all()
            for o in orphans:
                o.status, o.stage = "failed", "失败"
                o.error_msg = "服务重启中断（孤儿任务回收）"
            if orphans:
                db.commit()
        # 启动时把上次遗留的 queued 任务重新入池
        with db_session() as db:
            ids = [r.id for r in db.query(Task).filter(Task.status == "queued").all()]
        for i in ids:
            self.pool.submit(_run_task, i)
        threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self):
        while not self._stop.is_set():
            time.sleep(1.5)
            with db_session() as db:
                rows = (db.query(Task.id).filter(Task.status == "queued")
                        .order_by(Task.id).limit(5).all())
            for (tid,) in rows:
                self.pool.submit(_run_task, tid)

    def cancel(self, task_id: int) -> bool:
        """请求取消：queued/running 置位，running 在阶段边界生效"""
        with db_session() as db:
            t = db.get(Task, task_id)
            if not t:
                return False
            if t.status == "queued":  # 未开工直接终止
                t.status, t.stage = "cancelled", "已取消"
            else:
                t.cancel_requested = 1
            db.commit()
            return True


queue = TaskQueue(workers=3)
