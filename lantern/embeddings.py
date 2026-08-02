
import sys
import numpy as np
from pathlib import Path
from dataclasses import dataclass

# Lazy import so the module loads even if sentence-transformers isn't installed.
_model = None
_MODEL_NAME = "all-MiniLM-L6-v2"


def _get_model():
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(_MODEL_NAME)
        except ImportError:
            return None
    return _model


@dataclass
class Chunk:
    file_path: str     # relative to desk
    chunk_index: int
    text: str
    embedding: np.ndarray


class EmbeddingIndex:
    """In-memory embedding index over a workspace."""

    def __init__(self):
        self.chunks: list[Chunk] = []
        self._matrix: np.ndarray | None = None  # (N, D) normalized

    @property
    def is_empty(self) -> bool:
        return len(self.chunks) == 0

    # Minimum cosine similarity to consider a semantic result relevant.
    # Results below this threshold are silently dropped before entering RRF.
    SEMANTIC_THRESHOLD = 0.3

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """
        Pure semantic search (used internally by hybrid_search).
        Returns top_k results above SEMANTIC_THRESHOLD.
        Each result: {"file": str, "score": float, "snippet": str}
        """
        model = _get_model()
        if model is None or self._matrix is None or len(self.chunks) == 0:
            return []

        q_emb = model.encode([query], normalize_embeddings=True)
        raw = (self._matrix @ q_emb.T).squeeze()
        scores = raw.reshape(-1)  # always 1-D, even when matrix has 1 row

        top_indices = np.argsort(scores)[::-1][:top_k * 3]  # over-fetch for dedup
        results = []
        seen_files: dict[str, int] = {}
        for idx in top_indices:
            chunk = self.chunks[int(idx)]
            score = float(scores[int(idx)])
            if score < self.SEMANTIC_THRESHOLD:
                continue
            count = seen_files.get(chunk.file_path, 0)
            if count >= 2:
                continue
            seen_files[chunk.file_path] = count + 1
            results.append({
                "file": chunk.file_path,
                "score": round(score, 3),
                "snippet": chunk.text[:200].replace("\n", " ").strip(),
            })
            if len(results) >= top_k:
                break
        return results

    def hybrid_search(
        self,
        query: str,
        keyword_results: list[dict],
        top_k: int = 5,
        rrf_k: int = 60,
    ) -> list[dict]:
        """
        Reciprocal Rank Fusion of keyword + semantic results.

        RRF score for each file: Σ  1 / (rrf_k + rank_i)
        where rank_i is the 1-based position of the file in list i.

        Why RRF instead of score normalisation:
          - Keyword scores (match count) and cosine similarities live on
            completely different scales. Normalising requires knowing each
            list's range in advance, which varies per query.
          - RRF only uses rank positions, so it's scale-invariant and
            consistently outperforms naive score merging in practice.

        Returns up to top_k results with their fused RRF score plus which
        source(s) contributed ("keyword", "semantic", or "both").
        """
        semantic_results = self.search(query, top_k=top_k * 2)

        kw_rank:  dict[str, int] = {r["file"]: i + 1 for i, r in enumerate(keyword_results)}
        sem_rank: dict[str, int] = {r["file"]: i + 1 for i, r in enumerate(semantic_results)}

        all_files = set(kw_rank) | set(sem_rank)
        if not all_files:
            return []

        sem_snippets = {r["file"]: r["snippet"] for r in semantic_results}
        kw_snippets  = {r["file"]: (r.get("matches") or [""])[0][:200] for r in keyword_results}

        fused = []
        for f in all_files:
            rrf_score = 0.0
            sources = []
            if f in kw_rank:
                rrf_score += 1.0 / (rrf_k + kw_rank[f])
                sources.append("keyword")
            if f in sem_rank:
                rrf_score += 1.0 / (rrf_k + sem_rank[f])
                sources.append("semantic")
            snippet = sem_snippets.get(f) or kw_snippets.get(f, "")
            fused.append({
                "file": f,
                "rrf_score": round(rrf_score, 5),
                "sources": sources,
                "snippet": snippet,
            })

        fused.sort(key=lambda x: x["rrf_score"], reverse=True)
        return fused[:top_k]


def build_index(base_dir: Path, read_file_fn) -> EmbeddingIndex:
    """
    Scan the workspace and build an embedding index of all supported
    text files. read_file_fn is tools.read_file (injected to avoid
    circular imports and to stay sandbox-compliant).

    Skips .lantern/ metadata, output/ folders' generated content is
    included (editors may want to search their own generated docs).
    """
    from lantern.sandbox import safe_path, SandboxViolation
    from lantern.tools import SUPPORTED_READ_EXTS

    model = _get_model()
    index = EmbeddingIndex()

    if model is None:
        return index  # graceful degradation

    base_dir = Path(base_dir).resolve()
    all_chunks = []

    for item in sorted(base_dir.rglob("*")):
        if not item.is_file():
            continue
        if ".lantern" in item.parts:
            continue
        if item.suffix.lower() not in SUPPORTED_READ_EXTS:
            continue

        rel = str(item.relative_to(base_dir))
        try:
            text = read_file_fn(base_dir, rel)
        except Exception as e:
            # Skipping keeps index-building resilient, but do it loudly: a file
            # silently missing from the index would vanish from semantic search
            # with no trace of why.
            print(f"[lantern] skipping '{rel}' during index build: {e}", file=sys.stderr)
            continue

        paragraphs = _split_paragraphs(text)
        for i, para in enumerate(paragraphs):
            if len(para.strip()) < 30:
                continue  # skip tiny fragments
            all_chunks.append(Chunk(
                file_path=rel,
                chunk_index=i,
                text=para.strip(),
                embedding=np.array([]),  # filled below in batch
            ))

    if not all_chunks:
        return index

    texts = [c.text for c in all_chunks]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    for chunk, emb in zip(all_chunks, embeddings):
        chunk.embedding = emb

    index.chunks = all_chunks
    index._matrix = np.array(embeddings)  # (N, D)
    return index


def _split_paragraphs(text: str) -> list[str]:
    """Split text on double-newlines (natural paragraph boundaries)."""
    parts = text.split("\n\n")
    merged = []
    buffer = ""
    for part in parts:
        if len(buffer) + len(part) < 100 and buffer:
            buffer += "\n\n" + part
        else:
            if buffer:
                merged.append(buffer)
            buffer = part
    if buffer:
        merged.append(buffer)
    return merged
