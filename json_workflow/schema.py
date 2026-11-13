"""Simplified JSON workflow contract (``json_workflow_v2``).

The graph is expressed through identified nodes and edges. ``id`` values identify
references; each node's descriptive ``name`` is normalized into its SysML name.
"""

VERSION = "json_workflow_v2"

OUTPUT_TYPES = ("Boolean", "String", "Integer", "Real")
ELSE_GUARD = "else"
START = "start"
DONE = "done"
NODE_TYPES = ("start", "end", "action", "decision")
NODE_KINDS = NODE_TYPES
SPLIT_MODES = ("parallel",)
MERGE_MODES = ("synchronize", "alternative")

_ID = {"type": "string", "minLength": 1, "pattern": r"\S"}
_OUTPUT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "type"],
    "properties": {"name": _ID, "type": {"enum": list(OUTPUT_TYPES)}},
}
_BASE_NODE = {"id": _ID, "name": _ID}
_ACTION_NODE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["id", "type", "name", "description", "agent"],
    "properties": {
        **_BASE_NODE,
        "type": {"const": "action"},
        "description": _ID,
        "agent": _ID,
        "outputs": {"type": "array", "items": _OUTPUT},
        "split": {"enum": list(SPLIT_MODES)},
        "merge": {"enum": list(MERGE_MODES)},
    },
}
_DECISION_NODE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["id", "type", "name"],
    "properties": {**_BASE_NODE, "type": {"const": "decision"},
                   "merge": {"enum": list(MERGE_MODES)}},
}
_START_NODE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["id", "type", "name"],
    "properties": {**_BASE_NODE, "type": {"const": "start"},
                   "split": {"enum": list(SPLIT_MODES)}},
}
_END_NODE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["id", "type", "name"],
    "properties": {**_BASE_NODE, "type": {"const": "end"},
                   "merge": {"enum": list(MERGE_MODES)}},
}

JSON_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": VERSION,
    "title": "Simplified workflow",
    "type": "object",
    "additionalProperties": False,
    "required": ["package", "agents", "nodes", "edges"],
    "properties": {
        "package": _ID,
        "agents": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "type"],
                "properties": {"id": _ID, "type": _ID},
            },
        },
        "nodes": {
            "type": "array",
            "minItems": 2,
            "items": {
                "oneOf": [_START_NODE, _END_NODE, _ACTION_NODE, _DECISION_NODE],
            },
        },
        "edges": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["from", "to"],
                "properties": {
                    "from": _ID,
                    "to": _ID,
                    "condition": _ID,
                },
            },
        },
    },
}
