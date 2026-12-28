"""统一记忆引擎：工作/情景/语义/程序四层。"""
from __future__ import annotations
import math, os, re, sys, time
from dataclasses import dataclass
from typing import Dict, List, Optional
from ..types import MemoryItem, MemoryLayer
from ..util import read_json, write_json
from .embedder import Embedder, build_embedder
from .skill_library import SkillLibrary
from .temporal_graph import TemporalGraph
from .vector_index import VectorIndex

# recall 相关度阈值：低于此余弦相似度视为无关，不返回凑数结果。
DEFAULT_RECALL_MIN_SCORE = 0.15

# 写入校验：密钥样式一律拒绝落盘（与 assistant 钩子同口径）
_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|"
    r"(password|api[_-]?key|secret|token)\s*=\s*\S+)", re.I)
_KIND_RE = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff]{1,32}$")


def validate_memory_record(text, kind, source, ts=None):
    """结构化校验：文本/类型/来源/时间必填，密钥样式拒绝。返回规范化 (text,kind,source,ts)。"""
    text = str(text or "").strip()
    if not text:
        raise ValueError("记忆文本不能为空")
    kind = str(kind or "").strip()
    if not _KIND_RE.match(kind):
        raise ValueError(f"记忆类型 kind 不合法: {kind!r}（1-32 字，字母/数字/下划线/中文）")
    source = str(source or "").strip()
    if not source:
        raise ValueError("记忆来源 source 必填（如 user/tool:memory_remember/文件路径）")
    try:
        ts = float(time.time() if ts is None else ts)
    except (TypeError, ValueError):
        raise ValueError(f"记忆时间 ts 不合法: {ts!r}")
    if not math.isfinite(ts) or ts <= 0:
        raise ValueError(f"记忆时间 ts 不合法: {ts!r}")
    if _SECRET_RE.search(text):
        raise ValueError("记忆含密钥样式，拒绝写入")
    return text, kind, source, ts


@dataclass
class Recalled:
    item: MemoryItem
    score: float


class MemoryEngine:
    def __init__(self, root: str = "data/memory", embedder: Optional[Embedder] = None,
                 embedder_kind: str = "hashing", working_capacity: int = 20,
                 embedder_kwargs: Optional[Dict] = None):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.embedder = embedder or build_embedder(
            embedder_kind, **(embedder_kwargs or {}))
        self.dim = self.embedder.dim
        self.working: List[MemoryItem] = []
        try:
            self.working_capacity = max(0, int(working_capacity))
        except (TypeError, ValueError):
            self.working_capacity = 20
        self.items: Dict[str, MemoryItem] = {}
        self.episodic = VectorIndex(self.dim, os.path.join(root, "episodic.npz"))
        self.semantic = VectorIndex(self.dim, os.path.join(root, "semantic.npz"))
        self.graph = TemporalGraph(os.path.join(root, "facts.json"))
        self.skills = SkillLibrary(os.path.join(root, "skills"), embedder=self.embedder)
        records = read_json(os.path.join(root, "items.json"), [])
        if not isinstance(records, list):
            records = []
        for d in records:
            try:
                it = MemoryItem.from_dict(d)
            except Exception as e:  # 坏记录逐条跳过
                print(f"[memory] 跳过坏 MemoryItem 记录: {e}", file=sys.stderr)
                continue
            self.items[it.id] = it

    def remember(self, text: str, layer: MemoryLayer = MemoryLayer.SEMANTIC,
                 kind: str = "note", salience: float = 0.5,
                 meta: Optional[Dict] = None, source: str = "assistant",
                 ts: Optional[float] = None,
                 supersedes: Optional[str] = None) -> MemoryItem:
        """写入记忆（结构化校验后落盘）。

        冲突标记：meta 带 conflict_key 时，同 kind+conflict_key 的旧 current
        条目标 superseded 并互链 supersedes/superseded_by；也可显式传
        supersedes=<旧条目 id>。recall 默认只返回 current。
        """
        if not isinstance(layer, MemoryLayer):
            layer = MemoryLayer(str(layer).strip().lower())
        meta = dict(meta) if isinstance(meta, dict) else {}
        if not str(source or "").strip():
            source = meta.get("source", "")
        text, kind, source, ts = validate_memory_record(text, kind, source, ts)
        meta.setdefault("source", source)
        try:
            salience = float(salience)
        except (TypeError, ValueError):
            salience = 0.5
        if not math.isfinite(salience):
            salience = 0.5
        it = MemoryItem(layer=layer, kind=kind, text=text,
                        salience=min(1.0, max(0.0, salience)),
                        meta=meta, ts=ts, status="current", source=source)
        if layer == MemoryLayer.WORKING:
            self.working.append(it)
            while len(self.working) > self.working_capacity:
                self.working.pop(0)
            return it
        # 找要被取代的旧条目
        replaced = []
        if supersedes and supersedes in self.items:
            replaced.append(self.items[supersedes])
        ckey = meta.get("conflict_key")
        if ckey:
            replaced += [o for o in self.items.values()
                         if o.status == "current" and o.kind == kind
                         and o.meta.get("conflict_key") == ckey and o not in replaced]
        index = {MemoryLayer.EPISODIC: self.episodic,
                 MemoryLayer.SEMANTIC: self.semantic}.get(layer)
        if index is not None:
            vec = self.embedder.encode_one(it.text)  # 先编码，失败不留孤儿条目
            index.add(vec, it.id)
        self.items[it.id] = it
        for old in replaced:
            old.status = "superseded"; old.superseded_by = it.id
        if replaced:
            it.supersedes = replaced[-1].id
        try:
            self._save()
        except Exception:
            # 落盘失败回滚内存状态，避免 items 与索引不一致。
            self.items.pop(it.id, None)
            for old in replaced:
                old.status = "current"; old.superseded_by = None
            if index is not None:
                index.remove(it.id)
            raise
        return it

    def recall(self, query: str, top_k: int = 5,
               min_score: float = DEFAULT_RECALL_MIN_SCORE,
               include_superseded: bool = False) -> List[Recalled]:
        """合并 episodic + semantic 两层检索，去重后按相关度排序。

        低于 min_score 阈值的无关结果不返回；top_k 钳制到 >= 0。
        """
        try:
            k = int(top_k)
        except (TypeError, ValueError):
            k = 0
        if k <= 0 or not str(query or "").strip():
            return []
        try:
            threshold = float(min_score)
        except (TypeError, ValueError):
            threshold = DEFAULT_RECALL_MIN_SCORE
        qv = self.embedder.encode_one(str(query))
        best: Dict[str, float] = {}
        for index in (self.episodic, self.semantic):
            for score, idx in index.search(qv, k if include_superseded else k * 4):
                if score >= threshold and score > best.get(idx, float("-inf")):
                    best[idx] = score
        out = [Recalled(self.items[idx], score)
               for idx, score in best.items() if idx in self.items
               and (include_superseded
                    or getattr(self.items[idx], "status", "current") == "current")]
        out.sort(key=lambda r: (-r.score, -r.item.salience, -r.item.ts))
        return out[:k]

    def build_context(self, query: str, k: int = 4) -> str:
        hits = self.recall(query, top_k=k)
        if not hits:
            return ""
        return "\n".join(f"- [{h.item.kind}] {h.item.text[:150]}" for h in hits)

    def _save(self) -> None:
        write_json(os.path.join(self.root, "items.json"),
                   [it.to_dict() for it in self.items.values()])
        self.episodic.save()
        self.semantic.save()
        self.graph.save()
