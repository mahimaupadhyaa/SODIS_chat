import pdfplumber
import logging

logger = logging.getLogger(__name__)

class PDFTableExtractor:
    @staticmethod
    def extract_tables(file_path: str):
        """
        Returns:
        [
            {
                "type": "table",
                "page": 3,
                "rows": [...],
                "columns": [...]
            }
        ]
        """
        tables = []

        with pdfplumber.open(file_path) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                extracted_tables = page.extract_tables()

                for table in extracted_tables:
                    if not table or len(table) < 2:
                        continue

                    headers = table[0]
                    rows = table[1:]

                    tables.append({
                        "type": "table",
                        "page": page_num,
                        "columns": headers,
                        "rows": rows
                    })

        logger.info(f"📊 Extracted {len(tables)} tables from PDF")
        return tables
