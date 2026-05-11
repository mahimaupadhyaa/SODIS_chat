from neo4j import GraphDatabase
from app.config import settings
import logging

logger = logging.getLogger(__name__)

class GraphService:
    def __init__(self, uri, user, password):
        self.driver = GraphDatabase.driver(
            "bolt://mantra_neo4j:7687",
            auth=("neo4j", "test12345"),
            database="neo4j"
        )

    def close(self):
        self.driver.close()

    def create_document_node(self, doc_id, filename):
        query = """
        MERGE (d:Document {id: $doc_id})
        SET d.filename = $filename, d.ingested_at = timestamp()
        RETURN d
        """
        result = self._run(query, {"doc_id": doc_id, "filename": filename})
        logger.info(f"Created/merged Document node: {result}")



    def add_entity_relation(self, doc_id: str, head: str, relation: str, tail: str):
        query = """
        MERGE (h:Entity {name: $head})
        MERGE (t:Entity {name: $tail})
        MERGE (h)-[r:RELATIONSHIP {type: $relation}]->(t)
        MERGE (d:Document {id: $doc_id})
        MERGE (h)-[:MENTIONED_IN]->(d)
        MERGE (t)-[:MENTIONED_IN]->(d)
        RETURN h, r, t, d
        """
        params = {
            "head": head,
            "tail": tail,
            "relation": relation,
            "doc_id": doc_id
        }
        return self._run(query, params)

    def delete_document_subgraph(self, doc_id):
        query = """
        MATCH (d:Document {id: $doc_id})-[:CONTAINS]->(n)
        DETACH DELETE d, n
        """
        self._run(query, {"doc_id": doc_id})
        logger.info(f"Deleted Document subgraph: {doc_id}")

    def _run(self, query, params=None):
        with self.driver.session() as session:
            result = session.run(query, params or {})
            # Collect results into a list of dicts for logging or inspection
            return [record.data() for record in result]

# Singleton instance
graph_service = GraphService(
    uri=settings.NEO4J_URI,
    user=settings.NEO4J_USER,
    password=settings.NEO4J_PASSWORD
)
