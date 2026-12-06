import atexit
import logging
import re
from asyncio import SelectorEventLoop, run_coroutine_threadsafe
from threading import Lock, Thread

from langchain_core.documents import Document
from langchain_postgres import PGEngine, PGVectorStore
from langchain_postgres.v2.indexes import DistanceStrategy
from rank_bm25 import BM25Okapi
from sqlalchemy import bindparam, text
from sqlalchemy.engine import RowMapping, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from config import settings
from services.chatbot.llm_gateway import build_embeddings


logger = logging.getLogger(__name__)

# Dense candidates fetched for hybrid ranking before the result limit applies.
HYBRID_CANDIDATES = 20
DENSE_WEIGHT = 0.7
SPARSE_WEIGHT = 0.3
RRF_CONSTANT = 60
WORD = re.compile(r"\w+")

SOURCE_QUERY = text(
    """
    SELECT c.chunk_id, d.title AS source_title, d.publisher, d.source_url, d.file_name
    FROM rag.chunk AS c
    JOIN rag.document AS d ON d.document_id = c.document_id
    WHERE c.chunk_id IN :chunk_ids
    """
).bindparams(bindparam("chunk_ids", expanding=True))


def _hybrid_order(query: str, contents: list[str]) -> list[int]:
    """Order dense-ranked candidates by weighted reciprocal rank fusion with BM25.

    Candidates without a keyword match keep their dense position, so a query in
    another language than the documents falls back to the dense ranking.
    """
    fused = [DENSE_WEIGHT / (RRF_CONSTANT + rank) for rank in range(1, len(contents) + 1)]
    query_tokens = WORD.findall(query.casefold())
    corpus = [WORD.findall(content.casefold()) for content in contents]
    if query_tokens and any(corpus):
        scores = BM25Okapi(corpus).get_scores(query_tokens)
        keyword_matches = sorted(
            (index for index, score in enumerate(scores) if score > 0),
            key=lambda index: -scores[index],
        )
        for rank, index in enumerate(keyword_matches, start=1):
            fused[index] += SPARSE_WEIGHT / (RRF_CONSTANT + rank)
    return sorted(range(len(contents)), key=lambda index: -fused[index])


class Retriever:
    def __init__(self) -> None:
        self._lock = Lock()
        self._vectorstore: PGVectorStore | None = None

    def _get_vectorstore(self) -> PGVectorStore:
        with self._lock:
            if self._vectorstore is not None:
                return self._vectorstore

            embeddings = build_embeddings(
                "QUESTION_ANSWERING", dimensions=settings.rag_embedding_dimensions
            )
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
                    embedding_service=embeddings,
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

            self._embeddings = embeddings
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
    ) -> list[Document]:
        """Return the best matching chunks.

        Each document's metadata holds page_number, source_title, publisher,
        source_url, file_name and similarity.
        """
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

        embedding = self._embeddings.embed_query(query)
        hits = vectorstore.similarity_search_with_score_by_vector(
            embedding, k=max(limit, HYBRID_CANDIDATES)
        )
        max_distance = 1.0 - min_similarity
        matches = [
            (doc, float(distance))
            for doc, distance in hits
            if doc.id is not None and float(distance) <= max_distance
        ]
        if not matches:
            logger.info("RAG search completed: result_count=0")
            return []

        order = _hybrid_order(query, [doc.page_content for doc, _ in matches])
        matches = [matches[index] for index in order[:limit]]

        sources = run_coroutine_threadsafe(
            self._load_sources([int(doc.id) for doc, _ in matches]), self._loop
        ).result()
        results = []
        for doc, distance in matches:
            source = sources.get(int(doc.id))
            if source is None:
                # An ingest can replace the chunk between vector search and source lookup.
                continue
            doc.metadata.update(source, similarity=round(1.0 - distance, 4))
            results.append(doc)

        logger.info("RAG search completed: result_count=%d", len(results))
        return results


search_screening_knowledge = Retriever().search_screening_knowledge
