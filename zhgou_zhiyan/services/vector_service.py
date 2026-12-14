# -*- coding: utf-8 -*-
"""模块9：知识点标签与向量检索服务（Chroma 本地运行，无API）

用途：
1. 知识点/PPT内容/大纲节点 入库为向量（上链接=知识图谱与检索基础）；
2. 解析视频大纲时自动检索配套教学资料，富化PPT内容；
3. 语义检索接口（管理端/备课端搜索框）。

Embedding 三档（保证任何模式可跑通）：
- siliconflow：在线 API（BGE 系列，质量最好）
- ollama    ：本地模型（离线模式）
- hash      ：确定性哈希伪向量（零依赖降级，保证Demo流程不中断）
"""
import hashlib
import math
import os

from zhgou_zhiyan.core.config import settings

_client = None
collection_cache = None
COLLECTION = "teaching_materials"


def _get_collection():
    global _client, collection_cache
    if _client is None:
        import chromadb                                # 延迟导入
        from chromadb.config import Settings as ChromaSettings
        os.makedirs(settings.CHROMA_DIR, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=settings.CHROMA_DIR,
            settings=ChromaSettings(anonymized_telemetry=False))
    if collection_cache is None:
        collection_cache = _client.get_or_create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine"})
    return collection_cache


# ---------------- Embedding ----------------

def embed(texts: list) -> list:
    mode = settings.EMBED_MODE
    if mode == "siliconflow" and settings.SILICONFLOW_API_KEY:
        try:
            return _embed_siliconflow(texts)
        except Exception as e:
            print(f"[vector] 在线embedding失败，降级hash: {e}")
    if mode == "ollama":
        try:
            return _embed_ollama(texts)
        except Exception as e:
            print(f"[vector] ollama embedding失败，降级hash: {e}")
    return [_embed_hash(t) for t in texts]


def _embed_siliconflow(texts):
    import httpx
    r = httpx.post("https://api.siliconflow.cn/v1/embeddings",
                   headers={"Authorization": f"Bearer {settings.SILICONFLOW_API_KEY}"},
                   json={"model": "BAAI/bge-m3", "input": texts}, timeout=60)
    r.raise_for_status()
    return [d["embedding"] for d in r.json()["data"]]


def _embed_ollama(texts):
    import httpx
    out = []
    for t in texts:
        r = httpx.post(settings.OLLAMA_BASE_URL + "/api/embeddings",
                       json={"model": os.environ.get("OLLAMA_EMBED_MODEL", "mxbai-embed-large"),
                             "prompt": t}, timeout=120)
        r.raise_for_status()
        out.append(r.json()["embedding"])
    return out


def _embed_hash(text: str, dim: int = 512) -> list:
    """词哈希伪向量：同文本稳定、相近文本有重叠维度，够支撑Demo级语义排序"""
    v = [0.0] * dim
    tokens = list(text) + text.split()
    for tk in tokens:
        h = int(hashlib.md5(tk.encode()).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h // dim) % 2 == 0 else -1.0
        w = 1.0 + math.log(1 + len(tk))
        v[idx] += sign * w
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


# ---------------- 增 / 检 ----------------

def upsert(doc_id: str, text: str, meta: dict):
    """写入/更新一条教学素材向量。doc_id 建议形如 tag:12 / ppt_page:3-5"""
    col = _get_collection()
    emb = embed([text])[0]
    meta = {k: str(v) for k, v in (meta or {}).items() if v is not None}
    col.upsert(ids=[doc_id], embeddings=[emb], documents=[text[:6000]],
               metadatas=[meta])


def search(query: str, top_k: int = 5, where: dict = None) -> list:
    """语义检索，返回 [{id, text, meta, score}]"""
    col = _get_collection()
    if col.count() == 0:
        return []
    r = col.query(query_embeddings=[embed([query])[0]],
                  n_results=min(top_k, col.count()),
                  where=where or None)
    out = []
    for i, d in enumerate(r["ids"][0]):
        out.append({
            "id": d,
            "text": r["documents"][0][i],
            "meta": r["metadatas"][0][i],
            "score": round(1 - r["distances"][0][i], 4),  # cosine相似度
        })
    return out


def delete(doc_id: str):
    try:
        _get_collection().delete(ids=[doc_id])
    except Exception:
        pass


def register_tag(tag_id: int, name: str, subject: str, desc: str = "") -> str:
    """知识点标签入库（PPT生成后自动打标存知识库）"""
    doc_id = f"tag:{tag_id}"
    upsert(doc_id, f"{name}（{subject}）{desc}",
           {"kind": "tag", "tag_id": tag_id, "subject": subject, "name": name})
    return doc_id


def register_material(kind: str, ref: str, title: str, content: str,
                      subject: str = "", tag: str = ""):
    """教学素材入库（参考资料/例题/大纲节点），供检索富化"""
    doc_id = f"{kind}:{ref}"
    upsert(doc_id, f"{title}\n{content}"[:6000],
           {"kind": kind, "ref": ref, "title": title,
            "subject": subject, "tag": tag})
    return doc_id


def stats() -> dict:
    col = _get_collection()
    return {"count": col.count()}
