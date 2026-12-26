"""本地混合检索：确定性哈希向量 + 关键词重叠，可平滑替换为 Qdrant / 外部 Embedding。"""
import math
import re
from typing import Dict, Iterable, List, Tuple

TOKEN_RE = re.compile(r'[A-Za-z0-9_]+|[\u4e00-\u9fff]')


def tokenize(text: str) -> List[str]:
    tokens = TOKEN_RE.findall((text or '').lower())
    # 中文补充相邻双字，改善短查询召回
    bigrams = [tokens[i] + tokens[i + 1] for i in range(len(tokens) - 1)
               if len(tokens[i]) == 1 and len(tokens[i + 1]) == 1]
    return tokens + bigrams


def chunk_text(text: str, chunk_size: int = 800) -> List[str]:
    content = (text or '').strip()
    if not content:
        return []
    chunks: List[str] = []
    buffer = ''
    for paragraph in re.split(r'\n\s*\n', content):
        piece = paragraph.strip()
        if not piece:
            continue
        if len(buffer) + len(piece) + 1 <= chunk_size:
            buffer = f'{buffer}\n{piece}'.strip()
        else:
            if buffer:
                chunks.append(buffer)
            while len(piece) > chunk_size:
                chunks.append(piece[:chunk_size])
                piece = piece[chunk_size:]
            buffer = piece
    if buffer:
        chunks.append(buffer)
    return chunks


def hash_embedding(text: str, dim: int = 64) -> List[float]:
    """确定性字符级哈希向量（零外部依赖的本地兜底实现）。"""
    vec = [0.0] * dim
    for token in tokenize(text):
        h = 0
        for char in token:
            h = (h * 31 + ord(char)) & 0xFFFFFFFF
        vec[h % dim] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec


def cosine_similarity(a: Iterable[float], b: Iterable[float]) -> float:
    left, right = list(a), list(b)
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(x * y for x, y in zip(left, right))
    na = math.sqrt(sum(x * x for x in left))
    nb = math.sqrt(sum(y * y for y in right))
    return dot / (na * nb) if na and nb else 0.0


def keyword_score(query_tokens: Iterable[str], text_tokens: Iterable[str]) -> float:
    q = set(query_tokens)
    t = set(text_tokens)
    return len(q & t) / len(q) if q else 0.0


class HybridRetriever:
    """向量相似度 + 关键词覆盖率混合排序。"""

    def __init__(self, dim: int = 64, vector_weight: float = 0.6):
        self.dim = dim
        self.vector_weight = vector_weight

    def rank(self, query: str, documents: List[Dict], top_k: int = 5) -> List[Tuple[Dict, float]]:
        q_vec = hash_embedding(query, self.dim)
        q_tokens = tokenize(query)
        scored = []
        for doc in documents:
            text = doc.get('text') or ''
            embedding = doc.get('embedding') or hash_embedding(text, self.dim)
            semantic = cosine_similarity(q_vec, embedding)
            lexical = keyword_score(q_tokens, tokenize(text))
            score = self.vector_weight * semantic + (1 - self.vector_weight) * lexical
            scored.append((doc, round(score, 6)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return [item for item in scored[:top_k] if item[1] > 0]
