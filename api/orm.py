# -*- coding: utf-8 -*-
"""兼容层核心：列引用捕获 + Query 翻译 + autocommit Session。

设计：不重写业务 handlers，只在启动时把 zhgou_zhiyan.core.models 的类重定向为 Django 模型，
并给每个字段的类属性套一层描述符 —— 类访问 Model.col 返回 _Col（可参与
==/in_/desc 构造表达式），实例访问 obj.col 原样返回字段值。
所有查询最终由 Django ORM 执行器生成 SQL。
"""
from django.db import models as _m


def _pk(model):
    return model._meta.pk.attname


class _Col:
    __slots__ = ("model", "name")

    def __init__(self, model, name):
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "name", name)

    def __eq__(self, o):  return _Expr("eq", self, o)
    def __ne__(self, o):  return _Expr("ne", self, o)
    def __lt__(self, o):  return _Expr("lt", self, o)
    def __gt__(self, o):  return _Expr("gt", self, o)
    def __le__(self, o):  return _Expr("le", self, o)
    def __ge__(self, o):  return _Expr("ge", self, o)
    def in_(self, v):     return _Expr("in", self, list(v))
    def is_(self, v):     return _Expr("isnull", self, v is None)
    def isnot(self, v=None): return _Expr("isnull", self, not (v is None))
    def contains(self, s):   return _Expr("contains", self, s)
    def startswith(self, s): return _Expr("startswith", self, s)
    def desc(self):       return _Order(self, False)
    def asc(self):        return _Order(self, True)
    def label(self, _):   return self
    def __getitem__(self, k): return _JSON(self, k)
    def __hash__(self):   return hash((id(self.model), self.name))


class _JSON:
    __slots__ = ("col", "key")

    def __init__(self, col, key):
        self.col, self.key = col, key

    def as_string(self):
        return self

    def __eq__(self, o):
        return _Expr("json", self.col, (self.key, o))

    __hash__ = lambda self: id(self)


class _Expr:
    __slots__ = ("op", "col", "val")

    def __init__(self, op, col, val):
        self.op, self.col, self.val = op, col, val

    # 业务里有 (A==x) | (B==y) 的 OR 过滤（lectures 学生可见范围）
    def __or__(self, other):
        return _Or(self, other)

    def __and__(self, other):
        return _And(self, other)


class _Or:
    __slots__ = ("a", "b")

    def __init__(self, a, b):
        self.a, self.b = a, b


class _And:
    __slots__ = ("a", "b")

    def __init__(self, a, b):
        self.a, self.b = a, b


class _Order:
    __slots__ = ("col", "asc")

    def __init__(self, col, asc):
        self.col, self.asc = col, asc


class _Agg:
    def __init__(self, kind, col):
        self.kind, self.col = kind, col


class _Func:
    def count(self, c): return _Agg("count", c)
    def sum(self, c):   return _Agg("sum", c)
    def avg(self, c):   return _Agg("avg", c)
    def max(self, c):   return _Agg("max", c)
    def min(self, c):   return _Agg("min", c)
    def coalesce(self, a, b): return _Coalesce(a, b)


class _Coalesce:
    def __init__(self, a, b): self.a, self.b = a, b


func = _Func()


def _kw(e):
    """_Expr → Django filter kwargs"""
    c, op, v = e.col, e.op, e.val
    if op == "json":
        return {f"{c.name}__{v[0]}": v[1]}
    if op == "isnull":
        return {c.name + "__isnull": v}
    if op in ("contains", "startswith"):
        return {c.name + "__" + op: v}
    if op == "in":
        return {c.name + "__in": [getattr(x, _pk(type(x))) if isinstance(x, _m.Model) else x for x in v]}
    if op == "eq":
        return {c.name: getattr(v, _pk(type(v))) if isinstance(v, _m.Model) else v}
    if op == "ne":
        return {c.name + "__ne": getattr(v, _pk(type(v))) if isinstance(v, _m.Model) else v}
    sym = {"lt": "__lt", "gt": "__gt", "le": "__lte", "ge": "__gte"}[op]
    return {c.name + sym: v}


def _order_key(o):
    if isinstance(o, _Order):
        return ("" if o.asc else "-") + o.col.name
    if isinstance(o, _Col):
        return o.name
    return str(o)


def _to_q(node):
    """_Or/_And/_Expr 树 → Django Q 对象"""
    from django.db.models import Q as _Q
    if isinstance(node, _Expr):
        return _Q(**_kw(node))
    if isinstance(node, _Or):
        return _to_q(node.a) | _to_q(node.b)
    if isinstance(node, _And):
        return _to_q(node.a) & _to_q(node.b)
    raise TypeError(node)


def _real_model(x):
    """接受真实模型类或 _ModelProxy，统一返回真实类"""
    if isinstance(x, _ModelProxy):
        return object.__getattribute__(x, "_real")
    return x


def _norm(c):
    """实体归一：_Col / _ModelProxy / Django模型类 / DeferredAttribute /
    反向关系描述符 → (真实模型, 列名)。zhgou_zhiyan.core.models 单栈化后业务代码
    直接持有 Django 模型类（M.col 返回 DeferredAttribute），全部走这里。"""
    if isinstance(c, _Col):
        return c.model, c.name
    if isinstance(c, _ModelProxy):
        real = object.__getattribute__(c, "_real")
        return real, real._meta.pk.attname
    if isinstance(c, type) and issubclass(c, _m.Model):
        return c, c._meta.pk.attname
    da = getattr(c, "field", None)
    if da is not None:                     # DeferredAttribute / 各类描述符
        model = getattr(da, "model", None)
        name = getattr(da, "attname", None) or getattr(da, "name", None)
        if model is not None and name:
            return model, name
    raise TypeError(f"无法解析查询实体: {c!r}")


def _snapshot(obj):
    return {f.attname: getattr(obj, f.attname)
            for f in type(obj)._meta.concrete_fields}


def _pk_val_of(x):
    """对象/模型类/代理 → 主键值（类返回 None，防误当 id 查询）"""
    if isinstance(x, _m.Model):
        return x.pk
    if isinstance(x, _ModelProxy):
        return None
    return x


class Query:
    def __init__(self, model, aggs=None, cols=None, session=None):
        self.model = model
        self.s = session
        self.qs = model._default_manager.all()
        self.aggs = aggs or []
        self.cols = cols or []
        self._group = None

    def filter(self, *exprs):
        from django.db.models import Q as _Q
        for e in exprs:
            if isinstance(e, _Expr):
                self.qs = self.qs.filter(**_kw(e))
            elif isinstance(e, (_Or, _And)):
                self.qs = self.qs.filter(_to_q(e))
        return self

    def filter_by(self, **kw):
        self.qs = self.qs.filter(**kw)
        return self

    def order_by(self, *cols):
        if not self.cols and not self.aggs:
            self.qs = self.qs.order_by(*[_order_key(c) for c in cols])
        return self

    def group_by(self, *cols):
        self._group = [c.name if isinstance(c, _Col) else _order_key(c) for c in cols]
        return self

    def limit(self, n):
        self.qs = self.qs[:n]
        return self

    def offset(self, n):
        self.qs = self.qs[n:]
        return self

    def join(self, *a, **k):
        return self   # 扁平外键：统计 join 无 real 语义需求

    def with_for_update(self, **kw):
        # handlers 的行锁查询。并发保护已由 handlers._LV_RMW_LOCK 线程锁 +
        # SQLite 库级文件锁双重覆盖（单进程部署），此处 no-op 语义等价：
        # SELECT ... FOR UPDATE 在 SQLite 方言本就是空操作。多进程部署需另配。
        return self

    def populate_existing(self):
        return self

    def all(self):
        if self._group is not None and (self.aggs or self.cols):
            from django.db.models import Count, Sum, Avg
            # 输出列序 = group_keys + aggs（SQLA 里 group_by 列写在 query 首位）
            gkeys = list(self._group) or [c.name for c in self.cols]
            ann = {}
            for i, a in enumerate(self.aggs):
                alias = f"_agg{i}"
                fld = a.col.name if isinstance(a.col, _Col) else "id"
                fn = {"count": Count, "sum": Sum, "avg": Avg}[a.kind]
                ann[alias] = fn(fld)
            qs = self.qs
            for o in getattr(self, "_orders", []):
                qs = qs.order_by(o)
            # Django 语义：values(GROUP BY键) → annotate(聚合) → values(输出列)
            # 顺序颠倒会把 GROUP BY 重置为主键（曾导致分组失效）
            rows = list(qs.values(*gkeys).annotate(**ann).values(
                *gkeys, *ann.keys()))
            out = []
            for r in rows:
                if isinstance(r, dict):
                    out.append(tuple(r.get(v) for v in list(gkeys) + list(ann)))
                else:
                    out.append(tuple(r))
            return out
        if self.cols:
            return [tuple(r) for r in self.qs.values_list(
                *[c.name if isinstance(c, _Col) else str(c) for c in self.cols])]
        return self._tr(list(self.qs))

    def first(self):
        if self.cols:
            rows = self.all()
            return rows[0] if rows else None
        return self._tr(self.qs.first())

    def _tr(self, rows):
        if self.s is None:
            return rows
        if isinstance(rows, list):
            return self.s._track_rows(rows)
        return self.s._track(rows)

    def count(self):
        return self.qs.count()

    def exists(self):
        return self.qs.exists()

    def delete(self, synchronize_session=False):
        return self.qs.delete()

    def scalar(self):
        if len(self.aggs) == 1:
            a = self.aggs[0]
            fld = a.col.name if isinstance(a.col, _Col) else _pk(self.model)
            from django.db.models import Count, Sum, Avg
            fmap = {"count": Count, "sum": Sum, "avg": Avg, "max": _max, "min": _min}
            if a.kind == "count":
                return self.qs.count()
            return self.qs.aggregate(_v=fmap[a.kind](fld))["_v"]
        if self.cols:
            r = self.first()
            return r[0] if isinstance(r, tuple) else r
        obj = self.qs.first()
        return obj


def _max(f):
    from django.db.models import Max
    return Max(f)


def _min(f):
    from django.db.models import Min
    return Min(f)


class Session:
    """业务侧 db 对象。autocommit + 变更追踪。

    关键语义（与 SQLAlchemy Session 对齐，否则 handlers 静默丢写）：
    db.get()/query().all()/first() 返回的既有对象被记录快照，
    commit()/flush() 时逐字段 diff，只对真正改过的字段 save(update_fields)。
    """

    def __init__(self):
        self._pending = []
        self._managed = {}      # id(obj) -> (obj, snapshot dict)

    def _track(self, obj):
        if obj is None or not isinstance(obj, _m.Model):
            return obj
        if id(obj) not in self._managed:
            self._managed[id(obj)] = (obj, _snapshot(obj))
        return obj

    def _track_rows(self, rows):
        for r in rows:
            self._track(r)
        return rows

    def query(self, *entities):
        models, cols, aggs, order = [], [], [], []
        for e in entities:
            if isinstance(e, _Col):
                cols.append(e)
                order.append(("col", e))
            elif isinstance(e, _Agg):
                aggs.append(e)
                order.append(("agg", e))
            elif isinstance(e, _Coalesce):
                aggs.append(e.a)
                order.append(("agg", e.a))
            else:
                models.append(_real_model(e))
                order.append(("col", _Col(_real_model(e),
                                          _pk(_real_model(e)))))
        if len(order) == 1 and order[0][0] == "col" and not aggs and len(models) == 1:
            return Query(models[0], session=self)   # 单模型常规查询
        base = (cols[0].model if cols else
                aggs[0].col.model if aggs and isinstance(aggs[0].col, _Col) else
                (models[0] if models else None))
        q = Query(base, session=self)
        q.cols = [c for c in cols]
        q.aggs = aggs
        return q

    def get(self, model, pk):
        if isinstance(pk, (_m.Model, _ModelProxy)):
            pk = _pk_val_of(pk)
        return self._track(_real_model(model)._default_manager.filter(pk=pk).first())

    def add(self, obj):
        # SQLA 语义：add 不立即 INSERT（否则撞 NOT NULL —— 业务里大量
        # "obj=Model(部分字段); db.add(obj); obj.其余字段=…; db.flush()"
        # 的写法）。真正落库在 flush/commit，届时全部属性已就位。
        # _save_tree 这类需要"add→flush 拿主键递归"的调用本就显式 flush，兼容。
        self._pending.append(obj)

    def add_all(self, objs):
        self._pending.extend(objs)

    def delete(self, obj):
        obj.delete()
        self._managed.pop(id(obj), None)

    def flush(self):
        self._flush_pending()

    def commit(self):
        self._flush_pending()

    def rollback(self):
        self._pending = []

    def refresh(self, obj):
        fresh = type(obj)._default_manager.filter(pk=obj.pk).first()
        if fresh:
            for f in type(obj)._meta.concrete_fields:
                setattr(obj, f.attname, getattr(fresh, f.attname))
            self._managed[id(obj)] = (obj, _snapshot(obj))
        return obj

    def expunge(self, obj):
        pass

    def _flush_pending(self):
        for o in self._pending:
            if o.pk is None:
                o.save()
            else:
                o.save()          # 已带主键的 add（少见），整体落库
            self._managed[id(o)] = (o, _snapshot(o))  # 纳入脏追踪：
            # 业务有 "add+commit → 改字段 → 再commit" 用法（如 ppt 渲染后补
            # file_path），不登记会丢第二次写。
        self._pending = []
        # 变更集 diff：只写真正被改过的对象（SQLA 脏检测等价）
        for key in list(self._managed):
            obj, snap = self._managed[key]
            if obj.pk is None:
                continue
            cur = _snapshot(obj)
            if cur != snap:
                changed = [k for k in cur if cur[k] != snap[k]]
                try:
                    obj.save(update_fields=changed)
                except Exception:
                    obj.save()
                self._managed[key] = (obj, _snapshot(obj))

    def close(self):
        self._pending = []
        self._managed = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class _ModelProxy:
    """Django 模型类的列引用代理。

    为什么需要：业务代码 `db.query(M).filter(M.col == v)` 里的 M.col 若是 Django
    原生 DeferredAttribute，== 会构造出 Django Expression，无法与我们的
    _Expr 翻译层协作。代理类拦截字段访问 → _Col；其余属性（objects/构造/
    类方法/元信息）全部透传真实模型。实例化 cls(**kw) 返回真实模型实例，
    isinstance(obj, 代理) 亦成立。
    """
    __slots__ = ("_real",)

    def __init__(self, real):
        object.__setattr__(self, "_real", real)

    # -- 字段访问 → _Col；其它（objects/_meta/…）透传 --
    def __getattr__(self, name):
        real = object.__getattribute__(self, "_real")
        field = getattr(real, name, None)
        # 类属性形态多样：DeferredAttribute / ForwardManyToOneDescriptor /
        # ReverseManyToOneDescriptor… 统一取其 .field 判断
        djf = getattr(field, "field", field)
        from django.db.models.fields.related import ForeignObjectRel
        if isinstance(djf, (_m.Field, ForeignObjectRel)):
            attname = getattr(djf, "attname", None) or name
            return _Col(real, attname)
        return field

    def __call__(self, *a, **kw):
        return object.__getattribute__(self, "_real")(*a, **kw)

    def __instancecheck__(self, obj):
        return isinstance(obj, object.__getattribute__(self, "_real"))

    def __repr__(self):
        return f"<orm.ModelProxy {self._real.__name__}>"


def model_proxy(real):
    return _ModelProxy(real)


_db_session_local = Session


def db_session():
    return Session()
