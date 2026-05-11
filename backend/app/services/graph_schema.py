import logging
from app.services.graph_service import graph_service

logger = logging.getLogger(__name__)


class GraphSchema:

    @staticmethod
    def setup():
        queries = [

            # Document uniqueness
            """
            CREATE CONSTRAINT document_id_unique IF NOT EXISTS
            FOR (d:Document)
            REQUIRE d.id IS UNIQUE
            """,

            # Entity uniqueness PER document
            """
            CREATE CONSTRAINT entity_unique_per_doc IF NOT EXISTS
            FOR (e:Entity)
            REQUIRE (e.name, e.document_id) IS UNIQUE
            """,

            # Helpful index
            """
            CREATE INDEX entity_name_index IF NOT EXISTS
            FOR (e:Entity)
            ON (e.name)
            """
        ]

        for q in queries:
            try:
                graph_service._run(q)
            except Exception as e:
                logger.warning(f"Graph schema warning: {e}")

        logger.info("✅ Neo4j graph schema initialized")
