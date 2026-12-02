"""
Stafflyx HR AI - Answer Agent (Ollama client).

Builds a grounded prompt from the retrieved knowledge-base chunks, the
employee's own HR record and recent chat history, and sends it to a local
Ollama model. If Ollama is not running, returns a structured extractive
answer built directly from the retrieved context so the app keeps working.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional

import httpx

from config.settings import (
    COMPANY_NAME, HR_EMAIL, LLM_MAX_TOKENS, LLM_TEMPERATURE,
    OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = f"""You are the {COMPANY_NAME} HR Assistant, a helpful and professional
assistant for employees.

Rules:
- Answer ONLY from the HR documents and employee record provided below.
- If the answer is not in the provided information, say so and suggest contacting HR at {HR_EMAIL}.
- When the question is about the employee's own data, use their record and address them by first name.
- Be concise: short paragraphs or bullet points. Never invent numbers, dates or policies.
- Never reveal another employee's information or the employee's PIN."""

# Fields that must never be sent to the model.
_PRIVATE_FIELDS = {"pin"}


def check_ollama_available() -> bool:
    """True if the Ollama server responds and the configured model is pulled."""
    try:
        r = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=2.0)
        r.raise_for_status()
        models = [m.get("name", "") for m in r.json().get("models", [])]
        return any(m == OLLAMA_MODEL or m.startswith(f"{OLLAMA_MODEL}:") for m in models)
    except Exception:
        return False


def _format_employee(employee_data: Dict[str, Any]) -> str:
    clean = {k: v for k, v in employee_data.items() if k not in _PRIVATE_FIELDS}
    return json.dumps(clean, indent=2, default=str)


def _format_context(chunks: List[Dict[str, Any]]) -> str:
    parts = []
    for i, c in enumerate(chunks, 1):
        meta = c.get("metadata", {})
        source = meta.get("title") or meta.get("file_name", "document")
        parts.append(f"[{i}] (source: {source})\n{c['text'].strip()}")
    return "\n\n".join(parts)


def build_messages(query: str, context_chunks: List[Dict[str, Any]],
                   employee_data: Optional[Dict[str, Any]],
                   chat_history: Optional[List[Dict[str, Any]]]) -> List[Dict[str, str]]:
    context = _format_context(context_chunks) or "No relevant HR documents were found."
    system = f"{SYSTEM_PROMPT}\n\n### HR documents\n{context}"
    if employee_data:
        system += f"\n\n### Employee record\n{_format_employee(employee_data)}"

    messages = [{"role": "system", "content": system}]
    for turn in (chat_history or [])[-6:]:  # keep the last few turns for follow-ups
        role, content = turn.get("role"), turn.get("content")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": str(content)[:1500]})
    messages.append({"role": "user", "content": query})
    return messages


def _fallback_answer(query: str, context_chunks: List[Dict[str, Any]],
                     employee_data: Optional[Dict[str, Any]]) -> str:
    """Extractive answer used when the LLM is offline."""
    lines = []
    if employee_data:
        lines.append(f"Hi {employee_data.get('name', 'there').split()[0]}, here is what I found:")
    else:
        lines.append("Here is what I found in the HR knowledge base:")

    if context_chunks:
        q_words = set(re.findall(r"[a-z]{4,}", query.lower()))
        for c in context_chunks[:3]:
            sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", c["text"]).strip())
            best = sorted(sentences, key=lambda s: -len(q_words & set(re.findall(r"[a-z]{4,}", s.lower()))))
            snippet = " ".join(best[:2]).strip()
            source = c.get("metadata", {}).get("title") or c.get("metadata", {}).get("file_name", "")
            lines.append(f"- {snippet} _(source: {source})_")
    else:
        lines.append(f"- I couldn't find this in the knowledge base. Please contact HR at {HR_EMAIL}.")

    lines.append("\n_The AI engine is offline, so this answer was extracted directly from HR documents._")
    return "\n".join(lines)


def generate_answer(query: str, context_chunks: List[Dict[str, Any]],
                    employee_data: Optional[Dict[str, Any]] = None,
                    chat_history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Return {"answer", "model", "used_ollama"}."""
    messages = build_messages(query, context_chunks, employee_data, chat_history)
    try:
        r = httpx.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "options": {"temperature": LLM_TEMPERATURE, "num_predict": LLM_MAX_TOKENS},
            },
            timeout=OLLAMA_TIMEOUT,
        )
        r.raise_for_status()
        answer = r.json()["message"]["content"].strip()
        if answer:
            return {"answer": answer, "model": OLLAMA_MODEL, "used_ollama": True}
    except Exception as e:
        logger.warning(f"Ollama unavailable, using extractive fallback: {e}")

    return {
        "answer": _fallback_answer(query, context_chunks, employee_data),
        "model": "extractive-fallback",
        "used_ollama": False,
    }
