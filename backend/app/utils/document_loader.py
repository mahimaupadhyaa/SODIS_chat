from typing import Dict, List
import pypdf
import docx
from pathlib import Path
import re


class DocumentLoader:

    @staticmethod
    def _is_table_like(text: str) -> bool:
        """
        Heuristic to detect table-like text.
        Works well for numeric tables.
        """
        if not text:
            return False

        lines = [l for l in text.splitlines() if l.strip()]
        if len(lines) < 3:
            return False

        numeric_ratio = sum(
            1 for l in lines if re.search(r'\d', l)
        ) / len(lines)

        # Multiple spaces / alignment is a strong signal
        alignment_score = sum(
            1 for l in lines if re.search(r'\s{2,}', l)
        ) / len(lines)

        return numeric_ratio > 0.4 and alignment_score > 0.3

    @staticmethod
    def load_pdf(file_path: str) -> List[Dict]:
        """Extract blocks from PDF (page-aware)"""
        blocks = []

        with open(file_path, 'rb') as file:
            reader = pypdf.PdfReader(file)

            for page_num, page in enumerate(reader.pages, start=1):
                text = page.extract_text() or ""

                if DocumentLoader._is_table_like(text):
                    blocks.append({
                        "type": "table",
                        "content": text,
                        "page": page_num
                    })
                else:
                    blocks.append({
                        "type": "text",
                        "content": text,
                        "page": page_num
                    })

        return blocks

    @staticmethod
    def load_docx(file_path: str) -> List[Dict]:
        """Extract blocks from DOCX"""
        blocks = []
        doc = docx.Document(file_path)

        buffer = []

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue

            buffer.append(text)

        combined = "\n".join(buffer)

        if DocumentLoader._is_table_like(combined):
            blocks.append({
                "type": "table",
                "content": combined,
                "page": 1
            })
        else:
            blocks.append({
                "type": "text",
                "content": combined,
                "page": 1
            })

        return blocks

    @staticmethod
    def load_txt(file_path: str) -> List[Dict]:
        """Extract blocks from TXT"""
        with open(file_path, 'r', encoding='utf-8') as file:
            content = file.read()

        return [{
            "type": "text",
            "content": content,
            "page": 1
        }]

    @classmethod
    def load_document(cls, file_path: str) -> Dict:
        """Load document and return structured blocks"""
        path = Path(file_path)
        extension = path.suffix.lower()

        loaders = {
            '.pdf': cls.load_pdf,
            '.docx': cls.load_docx,
            '.txt': cls.load_txt
        }

        if extension not in loaders:
            raise ValueError(f"Unsupported file type: {extension}")

        blocks = loaders[extension](file_path)

        return {
            "blocks": blocks,
            "filename": path.name,
            "extension": extension,
            "size": path.stat().st_size
        }


document_loader = DocumentLoader()
