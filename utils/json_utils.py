import json
import re
from jsonschema import validate


def extract_json(text: str) -> dict:
    text = text.strip()

    if text.startswith("```"):
        text = re.sub(r"^```json", "", text)
        text = re.sub(r"^```", "", text)
        text = re.sub(r"```$", "", text)
        text = text.strip()

    return json.loads(text)


def validate_workflow_json(data: dict, schema: dict) -> None:
    validate(instance=data, schema=schema)

    node_ids = {node["id"] for node in data["nodes"]}

    for edge in data["edges"]:
        if edge["from"] not in node_ids:
            raise ValueError(f"Unknown edge source: {edge['from']}")
        if edge["to"] not in node_ids:
            raise ValueError(f"Unknown edge target: {edge['to']}")