"""知识层服务：文档入库、分块向量化与混合检索。"""
from typing import Dict, List

from django.conf import settings

from .document_parser import parse_document
from .models import KnowledgeChunk, KnowledgeDocument
from .retrieval import HybridRetriever, chunk_text, hash_embedding, tokenize


class KnowledgeService:
    @staticmethod
    def ingest(project, title: str, content: str, source_type: str = 'manual',
               metadata: Dict = None) -> KnowledgeDocument:
        dim = settings.AIQA['KNOWLEDGE']['EMBEDDING_DIM']
        chunk_size = settings.AIQA['KNOWLEDGE']['CHUNK_SIZE']
        doc = KnowledgeDocument.objects.create(
            project=project, title=title, content=content,
            source_type=source_type, metadata=metadata or {},
        )
        for seq, piece in enumerate(chunk_text(content, chunk_size)):
            KnowledgeChunk.objects.create(
                document=doc, seq=seq, text=piece,
                embedding=hash_embedding(piece, dim),
                keywords=tokenize(piece)[:100],
            )
        return doc

    @staticmethod
    def ingest_file(project, filename: str, raw, source_type: str = 'manual') -> KnowledgeDocument:
        return KnowledgeService.ingest(project, filename, parse_document(filename, raw), source_type)

    @staticmethod
    def retrieve(project, query: str, top_k: int = None) -> List[Dict]:
        cfg = settings.AIQA['KNOWLEDGE']
        top_k = top_k or cfg['TOP_K']
        documents = [
            {'document_id': c.document_id, 'title': c.document.title,
             'text': c.text, 'embedding': c.embedding}
            for c in KnowledgeChunk.objects.filter(document__project=project)
            .select_related('document')
        ]
        if not documents:
            return []
        ranked = HybridRetriever(dim=cfg['EMBEDDING_DIM']).rank(query, documents, top_k)
        return [{'document_id': d['document_id'], 'title': d['title'],
                 'text': d['text'], 'score': score} for d, score in ranked]
