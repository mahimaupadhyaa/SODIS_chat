import requests
from typing import List, Optional
from app.config import settings
import logging

logger = logging.getLogger(__name__)


class AnswerMode:
    DESCRIPTIVE = "descriptive"
    NUMERIC = "numeric"        # Reserved (LLM should NOT be used here)
    EXPLANATORY = "explanatory"
    EXTRACTIVE_STRICT = "extractive_strict"


class OllamaService:
    def __init__(self):
        self.base_url = settings.OLLAMA_URL
        self.model = settings.OLLAMA_MODEL
        self.conversation_history = []


    def extract_graph_triples(self, text: str) -> str:
        prompt = f"""
    You are a knowledge graph extraction engine.

    Extract subject–predicate–object triples from the text.

    RULES:
    - Subjects and objects must be real-world entities or concepts.
    - Predicates MUST be meaningful verbs.
    - DO NOT use generic predicates like:
    RELATIONSHIP, RELATED_TO, ASSOCIATED_WITH.
    - Prefer predicates from this set:
    REPORTS_TO, PART_OF, LOCATED_IN, HAS_TOPIC,
    DESCRIBES, AFFECTS, OCCURRED_IN, PRODUCED_BY

    - Normalize entities:
    "1. Secretariat" → "Secretariat"
    "4. 2008" → "2008"

    Return ONLY valid JSON array:
    [
    {{"subject": "...", "predicate": "...", "object": "..."}}
    ]

    TEXT:
    {text}
    """
        response = requests.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.0,
                    "num_predict": 800
                }
            },
            timeout=120
        )

        return response.json().get("response", "")

    # ---------------------------------------------------------
    # Backward compatibility (graph ingestion, utilities)
    # ---------------------------------------------------------
    def generate(self, prompt: str) -> str:
        return self.generate_conversational_answer(
            contexts=[prompt],
            question="",
            conversation_history=None,
            answer_mode=AnswerMode.EXPLANATORY
        )

    def generate_answer(
        self,
        contexts: List[str],
        question: str,
        conversation_history: Optional[list] = None
    ) -> str:
        return self.generate_conversational_answer(
            contexts=contexts,
            question=question,
            conversation_history=conversation_history,
            answer_mode=AnswerMode.EXPLANATORY
        )

    # ---------------------------------------------------------
    # 🔹 MAIN ANSWER GENERATOR
    # ---------------------------------------------------------
    def generate_conversational_answer(
        self,
        contexts: List[str],
        question: str,
        conversation_history: Optional[list] = None,
        answer_mode: str = AnswerMode.EXPLANATORY
    ) -> str:

        # -------------------------------
        # Build document context
        # -------------------------------
        context_str = ""
        if contexts:
            context_parts = []
            for i, ctx in enumerate(contexts[:8]):
                ctx_clean = ctx.strip()
                if len(ctx_clean) > 1000:
                    ctx_clean = ctx_clean[:1000] + "..."
                context_parts.append(f"[Extract {i + 1}]:\n{ctx_clean}")
            context_str = "\n---\n".join(context_parts)

        # -------------------------------
        # Conversation memory (FIXED)
        # -------------------------------
        conv_context = ""
        history_source = conversation_history or self.conversation_history

        if history_source:
            history_text = "\n".join(
                f"User: {h['user']}\nAssistant: {h['assistant']}"
                for h in history_source[-5:]
                if h.get("user") and h.get("assistant")
            )
            if history_text:
                conv_context = f"\nPrevious conversation:\n{history_text}\n"

        # =====================================================
        # 🔒 ANSWER MODE: EXTRACTIVE_STRICT
        # =====================================================
        if answer_mode == AnswerMode.EXTRACTIVE_STRICT:
            prompt = f"""
You are MANTRA, a strict document extraction engine.

ABSOLUTE RULES (VIOLATION = FAILURE):
- ONLY use information explicitly present in the document excerpts
- DO NOT infer, assume, summarize, normalize, or explain
- DO NOT fill missing or empty values
- DO NOT reorganize data
- If a value is missing, explicitly state: "Not reported"
- Preserve original wording and structure
- NO trends, NO conclusions, NO observations
- If the question cannot be answered exactly, say so

DOCUMENT EXCERPTS:
{context_str}

QUESTION:
{question}

ANSWER (verbatim extraction only):
"""
            temperature = 0.0
            num_predict = 800

        # =====================================================
        # 🔒 ANSWER MODE: DESCRIPTIVE
        # =====================================================
        elif answer_mode == AnswerMode.DESCRIPTIVE:
            prompt = f"""
You are MANTRA, a factual extraction assistant.

STRICT RULES (DO NOT VIOLATE):
- DO NOT include numbers
- DO NOT calculate totals or frequencies
- DO NOT infer statistics
- DO NOT create tables
- DO NOT add regional or analytical breakdowns
- ONLY list categories or items explicitly stated
- If uncertain, list items verbatim from the document
- Keep the answer concise and factual

DOCUMENT EXCERPTS:
{context_str}

QUESTION:
{question}

ANSWER (categories only, no numbers):
"""
            temperature = 0.1
            num_predict = 500

        # =====================================================
        # 🔹 ANSWER MODE: EXPLANATORY (DEFAULT)
        # =====================================================
        else:
            prompt = f"""
You are MANTRA, an advanced AI assistant.

INSTRUCTIONS:
- Answer using the provided document excerpts when relevant
- If documents are insufficient, say so explicitly
- Be clear, structured, and factual
- Avoid unnecessary speculation

{conv_context}
DOCUMENT EXCERPTS:
{context_str}

USER QUESTION:
{question}

ANSWER:
"""
            temperature = 0.3
            num_predict = 2000

        # -------------------------------
        # Call Ollama
        # -------------------------------
        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": temperature,
                        "top_p": 0.8,
                        "num_predict": num_predict,
                        "repeat_penalty": 1.1,
                        # FIXED: do not stop on structural tokens
                        "stop": ["\nUser:", "\nHuman:"]
                    }
                },
                timeout=120
            )

            if response.status_code == 200:
                answer = response.json().get("response", "").strip()

                logger.info(f"Ollama answer length: {len(answer)}")

                # Store conversation only if valid question
                if question:
                    self.conversation_history.append(
                        {"user": question, "assistant": answer}
                    )

                # Prevent unbounded memory growth
                self.conversation_history = self.conversation_history[-20:]

                return answer

            logger.error(f"Ollama error {response.status_code}: {response.text}")
            return self._fallback_response(question, contexts)

        except Exception as e:
            logger.error(f"Ollama exception: {e}")
            return self._fallback_response(question, contexts)

    # ---------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------
    def clear_conversation(self):
        self.conversation_history = []
        return True

    def _fallback_response(self, question: str, contexts: List[str]) -> str:
        if contexts:
            return (
                f"I couldn't reliably generate an answer for:\n\n{question}\n\n"
                "Please review the document excerpts or rephrase the question."
            )
        return (
            f"I couldn't generate an answer for:\n\n{question}\n\n"
            "Please try rephrasing or asking a simpler question."
        )

    def health_check(self) -> bool:
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            if response.status_code != 200:
                return False
            models = [m["name"].split(":")[0] for m in response.json().get("models", [])]
            return self.model.split(":")[0] in models
        except Exception:
            return False


# ---------------------------------------------------------
# Singleton
# ---------------------------------------------------------
ollama_service = OllamaService()
