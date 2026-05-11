from neo4j import GraphDatabase
from app.config import settings


class GraphService:
    def __init__(self, uri, user, password):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    def create_document_node(self, doc_id, filename):
        query = """
        MERGE (d:Document {id: $doc_id})
        SET d.filename = $filename, d.ingested_at = timestamp()
        """
        self._run(query, {"doc_id": doc_id, "filename": filename})

    def add_entity_relation(self, doc_id, head, relation, tail):
        query = """
        MERGE (h:Entity {name:$head})
        MERGE (t:Entity {name:$tail})
        MERGE (h)-[r:RELATION {type:$rel}]->(t)
        WITH h,t
        MATCH (d:Document {id:$doc_id})
        MERGE (d)-[:CONTAINS]->(h)
        MERGE (d)-[:CONTAINS]->(t)
        """
        self._run(query, {"doc_id": doc_id, "head": head, "tail": tail, "rel": relation})

    def delete_document_subgraph(self, doc_id):
        query = """
        MATCH (d:Document {id:$doc_id})-[:CONTAINS]->(n)
        DETACH DELETE d, n
        """
        self._run(query, {"doc_id": doc_id})

    def _run(self, query, params=None):
        with self.driver.session() as session:
            session.run(query, params or {})

graph_service = GraphService(
    uri=settings.NEO4J_URI,
    user=settings.NEO4J_USER,
    password=settings.NEO4J_PASSWORD
)


