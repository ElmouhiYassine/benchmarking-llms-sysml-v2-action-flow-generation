"""Extract the SysML text from a raw LLM response (raw response is always stored separately)."""
from __future__ import annotations


def extract_sysml(raw_response: str) -> str:
    # Mirrors utils.sysml.clean_sysml_output without importing the Jupyter-dependent module.
    text = (raw_response or "").strip()
    if text.startswith("```sysml"):
        text = text[len("```sysml"):].strip()
    elif text.startswith("```"):
        text = text[3:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()
    return text
