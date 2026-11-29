import atexit
import logging
from asyncio import SelectorEventLoop, run_coroutine_threadsafe
from dataclasses import dataclass
from threading import Lock, Thread

from langchain_postgres import PGEngine, PGVectorStore
from langchain_postgres.v2.indexes import DistanceStrategy
from sqlalchemy import bindparam, text
from sqlalchemy.engine import RowMapping, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from config import settings
from services.chatbot.rag_embedding import GeminiEmbeddingService


logger = logging.getLogger(__name__)

SOURCE_QUERY = text(
    """
    SELECT c.chunk_id, d.title AS source_title, d.publisher, d.source_url, d.file_name
    FROM rag.chunk AS c
    JOIN rag.document AS d ON d.document_id = c.document_id
    WHERE c.chunk_id IN :chunk_ids
    """
).bindparams(bindparam("chunk_ids", expanding=True))


@dataclass(frozen=True)
class KnowledgeEntry:
    chunk_id: int
    content: str
    source_title: str
    publisher: str
    source_url: str | None
    page_number: int
    similarity: float
    file_name: str | None = None


class Retriever:
    def __init__(self) -> None:
        self._lock = Lock()
        self._vectorstore: PGVectorStore | None = None

    def _get_vectorstore(self) -> PGVectorStore:
        with self._lock:
            if self._vectorstore is not None:
                return self._vectorstore

            embedder = GeminiEmbeddingService()
            database_url = make_url(settings.database_url.get_secret_value()).set(
                drivername="postgresql+psycopg"
            )
            pool = create_async_engine(database_url, pool_pre_ping=True)
            # Psycopg on Windows needs a selector loop for async connections.
            loop = SelectorEventLoop()
            thread = Thread(target=loop.run_forever, name="rag-pgvector", daemon=True)
            thread.start()

            def close_engine() -> None:
                try:
                    run_coroutine_threadsafe(pool.dispose(), loop).result()
                except Exception:
                    logger.exception("RAG connection pool could not be closed")
                finally:
                    loop.call_soon_threadsafe(loop.stop)
                    thread.join()
                    loop.close()

            try:
                vectorstore = PGVectorStore.create_sync(
                    engine=PGEngine.from_engine(pool, loop=loop),
                    schema_name="rag",
                    table_name="chunk",
                    embedding_service=embedder.embeddings,
                    id_column="chunk_id",
                    content_column="content",
                    embedding_column="embedding",
                    metadata_columns=["page_number"],
                    metadata_json_column=None,
                    distance_strategy=DistanceStrategy.COSINE_DISTANCE,
                )
            except BaseException:
                close_engine()
                raise

            self._embedder = embedder
            self._pool = pool
            self._loop = loop
            self._vectorstore = vectorstore
            atexit.register(close_engine)
            return vectorstore

    async def _load_sources(self, chunk_ids: list[int]) -> dict[int, RowMapping]:
        async with self._pool.connect() as connection:
            result = await connection.execute(SOURCE_QUERY, {"chunk_ids": chunk_ids})
            return {row["chunk_id"]: row for row in result.mappings()}

    def search_screening_knowledge(
        self,
        query: str,
        limit: int = 3,
        min_similarity: float = 0.60,
    ) -> list[KnowledgeEntry]:
        query = query.strip()
        if len(query) < 2:
            logger.info("RAG search skipped: query_too_short=true")
            return []
        if not 1 <= limit <= 20:
            raise ValueError("Search limit must be between 1 and 20.")
        if not 0 <= min_similarity <= 1:
            raise ValueError("Minimum similarity must be between 0 and 1.")

        logger.info(
            "RAG search started: query_chars=%d, limit=%d",
            len(query),
            limit,
        )
        vectorstore = self._get_vectorstore()
        embedding = self._embedder.embed_query(query)
        hits = vectorstore.similarity_search_with_score_by_vector(embedding, k=limit)
        max_distance = 1.0 - min_similarity
        matches = [
            (int(doc.id), doc, float(distance))
            for doc, distance in hits
            if doc.id is not None and float(distance) <= max_distance
        ]
        if not matches:
            logger.info("RAG search completed: result_count=0")
            return []

        chunk_ids = [chunk_id for chunk_id, _, _ in matches]
        sources = run_coroutine_threadsafe(
            self._load_sources(chunk_ids), self._loop
        ).result()
        results = []
        for chunk_id, doc, distance in matches:
            source = sources.get(chunk_id)
            if source is None:
                # An ingest can replace the chunk between vector search and source lookup.
                continue
            results.append(
                KnowledgeEntry(
                    chunk_id=chunk_id,
                    content=doc.page_content,
                    source_title=source["source_title"],
                    publisher=source["publisher"],
                    source_url=source["source_url"],
                    page_number=doc.metadata["page_number"],
                    similarity=round(1.0 - distance, 4),
                    file_name=source["file_name"],
                )
            )

        logger.info("RAG search completed: result_count=%d", len(results))
        return results


search_screening_knowledge = Retriever().search_screening_knowledge
