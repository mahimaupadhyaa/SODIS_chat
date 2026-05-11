from typing import Dict, List
import re

class TableService:
    def __init__(self):
        # In-memory store (can later move to DB)
        self.tables = {}

    def store_table(
        self,
        document_id: str,
        table_id: str,
        rows: List[str],
        columns: List[str],
        page: int
    ):
        self.tables.setdefault(document_id, {})
        self.tables[document_id][table_id] = {
            "rows": rows,
            "columns": columns,
            "values": values,
            "page": page
        }

    def answer(self, question: str, document_id: str) -> Dict:
        """
        VERY simple numeric answering (safe, no hallucination)
        """
        if document_id not in self.tables:
            return {"answer": "No structured tables found in this document."}

        # Example: "How many store room raids in West Africa?"
        q = question.lower()

        for table in self.tables[document_id].values():
            for key, value in table["values"].items():
                row, col = key.lower().split("|")
                if row in q and col in q:
                    return {
                        "answer": f"The number is {value}.",
                        "source": "table"
                    }

        return {
            "answer": "The exact number is not reported in the table.",
            "source": "table"
        }


table_service = TableService()
