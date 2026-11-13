"""Strict parsing, validation, and deterministic name assignment for JSON workflows."""
from __future__ import annotations

import copy
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field

from .schema import DONE, ELSE_GUARD, MERGE_MODES, NODE_TYPES, OUTPUT_TYPES, START


class WorkflowError(Exception):
    """Base class of every json_workflow error."""


class WorkflowJSONParseError(WorkflowError):
    """The response text is not exactly one strict JSON object."""


class WorkflowValidationError(WorkflowError):
    """The JSON object violates the workflow contract; ``errors`` lists every problem."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


SYSML_KEYWORDS = frozenset({
    "about", "abstract", "accept", "action", "actor", "after", "alias", "all", "allocate",
    "allocation", "analysis", "and", "as", "assert", "assign", "assoc", "assume", "at",
    "attribute", "behavior", "bind", "binding", "block", "bool", "by", "calc", "case",
    "chains", "class", "classifier", "comment", "composite", "concern", "conjugate",
    "conjugates", "conjugation", "connect", "connection", "connector", "const", "constraint",
    "crosses", "datatype", "decide", "def", "default", "defined", "dependency", "derived",
    "differences", "disjoining", "disjoint", "do", "doc", "else", "end", "entry", "enum",
    "event", "exhibit", "exit", "expose", "expr", "false", "feature", "featured", "featuring",
    "filter", "first", "flow", "for", "fork", "frame", "from", "function", "hastype", "if",
    "implies", "import", "in", "include", "individual", "inout", "interaction", "interface",
    "intersects", "inv", "inverse", "inverting", "istype", "item", "join", "language",
    "library", "locale", "loop", "member", "merge", "message", "meta", "metaclass", "metadata",
    "multiplicity", "namespace", "new", "nonunique", "not", "null", "objective", "occurrence",
    "of", "or", "ordered", "out", "package", "parallel", "part", "perform", "port", "portion",
    "predicate", "private", "protected", "public", "readonly", "redefines", "redefinition",
    "ref", "references", "render", "rendering", "rep", "require", "requirement", "return",
    "satisfy", "send", "snapshot", "specialization", "specializes", "stakeholder", "standard",
    "state", "step", "struct", "subclassifier", "subject", "subset", "subsets", "subsetting",
    "subtype", "succession", "terminate", "then", "timeslice", "to", "transition", "true",
    "type", "typed", "typing", "unions", "until", "use", "var", "variant", "variation",
    "verification", "verify", "via", "view", "viewpoint", "when", "while", "xor",
})
LIBRARY_NAMES = frozenset({
    START, DONE, "self", "this", "that", "agent", "description",
    "MOSAICO", "ScalarValues", "Collections", "Agent", "ReferenceAgent", "ConsensusAgent",
    "SolutionAgent", "SupervisionAgent", "Step", "ReferenceStep", "ConsensusStep",
    "SupervisionStep", "DecisionAction", "Boolean", "String", "Integer", "Real", "Natural",
    "Positive", "Rational", "Number", "Complex", "ScalarValue", "NumericalValue",
})
RESERVED_NAMES = SYSML_KEYWORDS | LIBRARY_NAMES

_BASIC_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CONDITION = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)")
_BAD_CONTROL = re.compile(r"[\x00-\x07\x0b\x0e-\x1f]")


def parse_workflow(text):
    """Parse ``text`` as exactly one strict JSON object and return it as a dict."""
    if not isinstance(text, str):
        raise WorkflowJSONParseError(f"response must be a string, got {type(text).__name__}")
    if not text.strip():
        raise WorkflowJSONParseError("empty response")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise WorkflowJSONParseError(f"duplicate key {key!r}")
            result[key] = value
        return result

    def constant(name):
        raise WorkflowJSONParseError(f"non-finite number {name} is not allowed")

    def real(token):
        value = float(token)
        if not math.isfinite(value):
            raise WorkflowJSONParseError(f"number {token} is not finite")
        return value

    try:
        data = json.loads(text, object_pairs_hook=pairs, parse_constant=constant, parse_float=real)
    except WorkflowJSONParseError:
        raise
    except (ValueError, RecursionError) as exc:
        raise WorkflowJSONParseError(f"invalid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise WorkflowJSONParseError(
            f"top-level JSON value must be an object, got {type(data).__name__}"
        )
    return data


def normalize_name(raw, reserved=RESERVED_NAMES):
    """Convert a descriptive label into a legal, non-reserved SysML basic name."""
    if _BASIC_NAME.fullmatch(raw):
        name = raw
    else:
        name = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
        name = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_") or "unnamed"
        if name[0].isdigit():
            name = "n_" + name
    if name in reserved:
        name += "_"
    return name


def _claim(raw, taken, reserved=RESERVED_NAMES):
    base = normalize_name(raw, reserved)
    name, counter = base, 2
    while name in taken or name in reserved:
        name, counter = f"{base}_{counter}", counter + 1
    taken.add(name)
    return name


@dataclass
class NameMap:
    """Deterministic SysML names; node and agent dictionaries are keyed by JSON ids."""
    package: str = ""
    action_def: str = ""
    nodes: dict = field(default_factory=dict)
    agents: dict = field(default_factory=dict)
    agent_types: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)

    def global_names(self):
        names = [self.package, self.action_def]
        names.extend(name for name in self.nodes.values() if name not in (START, DONE))
        names.extend(self.agents.values())
        names.extend(name for name in self.agent_types.values() if name != "SolutionAgent")
        return names


def assign_names(data):
    """Assign safe, collision-free names while preserving document order."""
    names, taken = NameMap(), set()
    names.package = _claim(data["package"], taken)
    names.action_def = _claim(f"{data['package']}Workflow", taken)
    for node in data["nodes"]:
        if node["type"] == "start":
            names.nodes[node["id"]] = START
        elif node["type"] == "end":
            names.nodes[node["id"]] = DONE
        else:
            names.nodes[node["id"]] = _claim(node["id"], taken)
    for agent in data["agents"]:
        names.agents[agent["id"]] = _claim(agent["id"], taken)
    for agent in data["agents"]:
        raw_type = agent["type"]
        if raw_type == "SolutionAgent":
            names.agent_types[raw_type] = "SolutionAgent"
        elif raw_type not in names.agent_types:
            names.agent_types[raw_type] = _claim(raw_type, taken)
    reserved_outputs = RESERVED_NAMES | set(names.agents.values())
    for node in data["nodes"]:
        if node["type"] != "action":
            continue
        local = set()
        for output in node.get("outputs", []):
            names.outputs[(node["id"], output["name"])] = _claim(
                output["name"], local, reserved_outputs
            )
    return names


def _kind(value):
    return {dict: "object", list: "array", str: "string", bool: "boolean", int: "integer",
            float: "number", type(None): "null"}.get(type(value), type(value).__name__)


class _Checker:
    def __init__(self):
        self.errors = []

    def error(self, message):
        self.errors.append(message)

    def obj(self, value, path, required, optional=()):
        if type(value) is not dict:
            self.error(f"{path}: expected object, got {_kind(value)}")
            return False
        valid = True
        for key in required:
            if key not in value:
                self.error(f"{path}: missing required key {key!r}")
                valid = False
        allowed = set(required) | set(optional)
        for key in value:
            if key not in allowed:
                self.error(f"{path}: unknown key {key!r}")
                valid = False
        return valid

    def array(self, value, path):
        if type(value) is not list:
            self.error(f"{path}: expected array, got {_kind(value)}")
            return False
        return True

    def text(self, value, path, blank_ok=False):
        if type(value) is not str:
            self.error(f"{path}: expected string, got {_kind(value)}")
            return False
        if not blank_ok and not value.strip():
            self.error(f"{path}: must not be blank")
            return False
        if _BAD_CONTROL.search(value):
            self.error(f"{path}: contains unsupported control characters")
            return False
        return True


def _check_shape(c, data):
    if not c.obj(data, "workflow", ("package", "agents", "nodes", "edges")):
        return
    c.text(data["package"], "package")
    for key in ("agents", "nodes", "edges"):
        c.array(data[key], key)
    if c.errors:
        return

    for i, agent in enumerate(data["agents"]):
        path = f"agents[{i}]"
        if c.obj(agent, path, ("id", "type")):
            c.text(agent["id"], f"{path}.id")
            c.text(agent["type"], f"{path}.type")

    for i, node in enumerate(data["nodes"]):
        path = f"nodes[{i}]"
        if type(node) is not dict:
            c.error(f"{path}: expected object, got {_kind(node)}")
            continue
        node_type = node.get("type")
        allowed_by_type = {
            "start": (("id", "type", "name"), ("split",)),
            "end": (("id", "type", "name"), ("merge",)),
            "action": (("id", "type", "name", "description", "agent"),
                       ("outputs", "split", "merge")),
            "decision": (("id", "type", "name"), ("merge",)),
        }
        if node_type not in NODE_TYPES:
            c.error(f"{path}.type: must be one of {', '.join(NODE_TYPES)}, got {node_type!r}")
            required, optional = ("id", "type", "name"), ()
        else:
            required, optional = allowed_by_type[node_type]
        if not c.obj(node, path, required, optional):
            continue
        c.text(node["id"], f"{path}.id")
        c.text(node["name"], f"{path}.name")
        if node_type == "action":
            c.text(node["description"], f"{path}.description")
            c.text(node["agent"], f"{path}.agent")
            if "outputs" in node and c.array(node["outputs"], f"{path}.outputs"):
                for j, output in enumerate(node["outputs"]):
                    out_path = f"{path}.outputs[{j}]"
                    if c.obj(output, out_path, ("name", "type")):
                        c.text(output["name"], f"{out_path}.name")
                        if type(output["type"]) is not str or output["type"] not in OUTPUT_TYPES:
                            c.error(f"{out_path}.type: must be one of {', '.join(OUTPUT_TYPES)}")
        if "split" in node and node["split"] != "parallel":
            c.error(f"{path}.split: must be 'parallel', got {node['split']!r}")
        if "merge" in node and node["merge"] not in MERGE_MODES:
            c.error(f"{path}.merge: must be one of {', '.join(MERGE_MODES)}, got {node['merge']!r}")

    for i, edge in enumerate(data["edges"]):
        path = f"edges[{i}]"
        if c.obj(edge, path, ("from", "to"), ("condition",)):
            c.text(edge["from"], f"{path}.from")
            c.text(edge["to"], f"{path}.to")
            if "condition" in edge:
                c.text(edge["condition"], f"{path}.condition")


def _reach(origins, adjacency):
    seen = set(origins)
    stack = list(origins)
    while stack:
        for nxt in adjacency.get(stack.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def _check_semantics(c, data):
    nodes = {node["id"]: node for node in data["nodes"]}
    agents = {agent["id"] for agent in data["agents"]}
    if len(nodes) != len(data["nodes"]):
        seen = set()
        for i, node in enumerate(data["nodes"]):
            ident = node["id"]
            if ident in seen:
                c.error(f"nodes[{i}].id: duplicate id {ident!r}")
            seen.add(ident)
    seen_ids = set(nodes)
    for i, agent in enumerate(data["agents"]):
        if agent["id"] in seen_ids:
            c.error(f"agents[{i}].id: duplicate id {agent['id']!r}")
        seen_ids.add(agent["id"])

    starts = {ident for ident, node in nodes.items() if node["type"] == "start"}
    ends = {ident for ident, node in nodes.items() if node["type"] == "end"}
    if not starts:
        c.error("nodes: at least one start node is required")
    if not ends:
        c.error("nodes: at least one end node is required")

    outputs = {}
    for node in data["nodes"]:
        if node["type"] != "action":
            continue
        node_outputs = {}
        for i, output in enumerate(node.get("outputs", [])):
            if output["name"] in node_outputs:
                c.error(f"action {node['id']!r}: duplicate output {output['name']!r}")
            else:
                node_outputs[output["name"]] = output["type"]
        outputs[node["id"]] = node_outputs
        if node["agent"] not in agents:
            c.error(f"action {node['id']!r}: undeclared agent {node['agent']!r}")

    incoming, outgoing = {}, {}
    raw_edges = set()
    guards = {}
    for i, edge in enumerate(data["edges"]):
        source, target = edge["from"], edge["to"]
        path = f"edges[{i}]"
        if source not in nodes:
            c.error(f"{path}.from: undeclared node {source!r}")
        if target not in nodes:
            c.error(f"{path}.to: undeclared node {target!r}")
        if source not in nodes or target not in nodes:
            continue
        if nodes[source]["type"] == "end":
            c.error(f"{path}.from: end node {source!r} cannot have outgoing edges")
        if nodes[target]["type"] == "start":
            c.error(f"{path}.to: start node {target!r} cannot have incoming edges")
        pair = (source, target)
        if pair in raw_edges:
            c.error(f"{path}: duplicate edge {source!r} -> {target!r}")
        raw_edges.add(pair)

        source_is_decision = nodes[source]["type"] == "decision"
        condition = edge.get("condition")
        if source_is_decision and condition is None:
            c.error(f"{path}.condition: decision edges require a Boolean output or 'else'")
        if not source_is_decision and condition is not None:
            c.error(f"{path}.condition: conditions are only allowed on decision edges")
        if source_is_decision and condition is not None:
            if condition != ELSE_GUARD:
                match = _CONDITION.fullmatch(condition)
                if not match:
                    c.error(f"{path}.condition: must be 'else' or an exact actionId.output reference")
                else:
                    action_id, output_name = match.groups()
                    output_type = outputs.get(action_id, {}).get(output_name)
                    if output_type is None:
                        c.error(f"{path}.condition: undeclared Boolean output {condition!r}")
                    elif output_type != "Boolean":
                        c.error(f"{path}.condition: {condition!r} must reference a Boolean output")
            previous = guards.setdefault(source, set())
            if condition in previous:
                c.error(f"{path}.condition: duplicate or contradictory guard {condition!r} at {source!r}")
            previous.add(condition)
        outgoing.setdefault(source, []).append(edge)
        incoming.setdefault(target, []).append(edge)

    for ident, node in nodes.items():
        kind = node["type"]
        n_in, n_out = len(incoming.get(ident, ())), len(outgoing.get(ident, ()))
        if kind == "start":
            if n_in:
                c.error(f"start node {ident!r}: must not have incoming edges")
            if not n_out:
                c.error(f"start node {ident!r}: needs at least one outgoing edge")
        elif kind == "end":
            if not n_in:
                c.error(f"end node {ident!r}: needs at least one incoming edge")
        elif kind == "action":
            if not n_in:
                c.error(f"action {ident!r}: needs at least one incoming edge")
            if not n_out:
                c.error(f"action {ident!r}: needs at least one outgoing edge")
        elif kind == "decision":
            if not n_in:
                c.error(f"decision {ident!r}: needs at least one incoming edge")
            if n_out < 2:
                c.error(f"decision {ident!r}: needs at least two outgoing edges")
            else_count = sum(edge.get("condition") == ELSE_GUARD for edge in outgoing.get(ident, ()))
            if else_count > 1:
                c.error(f"decision {ident!r}: at most one 'else' edge is allowed")

        if kind in ("start", "action"):
            split = node.get("split")
            if n_out > 1 and split != "parallel":
                c.error(f"{kind} {ident!r}: multiple outgoing edges require split='parallel'")
            if split == "parallel" and n_out < 2:
                c.error(f"{kind} {ident!r}: split='parallel' requires at least two outgoing edges")
        if kind == "decision" and "split" in node:
            c.error(f"decision {ident!r}: split is not allowed")
        if kind == "end" and "split" in node:
            c.error(f"end {ident!r}: split is not allowed")

        merge = node.get("merge")
        if kind == "start" and merge is not None:
            c.error(f"start {ident!r}: merge is not allowed")
        if kind not in ("action", "decision", "end") and merge is not None:
            c.error(f"{kind} {ident!r}: merge is not allowed")
        if n_in > 1 and kind != "end" and merge is None:
            c.error(f"{kind} {ident!r}: multiple incoming edges require an explicit merge")
        if merge is not None and n_in < 2:
            c.error(f"{kind} {ident!r}: merge={merge!r} requires at least two incoming edges")

    # Multiple explicit endpoints collapse onto the SysML built-ins. Reject edges that
    # would become duplicates after that mapping or after generated split/merge nodes.
    projected = set()
    for edge in data["edges"]:
        source, target = edge["from"], edge["to"]
        if source not in nodes or target not in nodes:
            continue
        source_key = f"fork:{source}" if nodes[source].get("split") == "parallel" else (
            "start" if nodes[source]["type"] == "start" else source
        )
        target_key = f"merge:{target}" if nodes[target].get("merge") else (
            "done" if nodes[target]["type"] == "end" else target
        )
        key = (source_key, target_key)
        if key in projected:
            c.error(f"edge {source!r} -> {target!r}: duplicate after endpoint/control mapping")
        projected.add(key)
    for ident, node in nodes.items():
        if node.get("split") == "parallel":
            source_key = "start" if node["type"] == "start" else ident
            key = (source_key, f"fork:{ident}")
            if key in projected:
                c.error(f"split at {ident!r}: duplicate generated fork flow")
            projected.add(key)
        if node.get("merge"):
            target_key = "done" if node["type"] == "end" else ident
            key = (f"merge:{ident}", target_key)
            if key in projected:
                c.error(f"merge at {ident!r}: duplicate generated merge flow")
            projected.add(key)

    forward, backward = {}, {}
    for edge in data["edges"]:
        source, target = edge["from"], edge["to"]
        if source in nodes and target in nodes:
            forward.setdefault(source, set()).add(target)
            backward.setdefault(target, set()).add(source)
    reached = _reach(starts, forward)
    finishing = _reach(ends, backward)
    for ident, node in nodes.items():
        if ident not in reached:
            c.error(f"{ident!r}: not reachable from any start node")
        if ident not in finishing:
            c.error(f"{ident!r}: cannot reach any end node")


def validate_workflow(data):
    """Validate a workflow and return a deep copy with omitted action outputs defaulted to []."""
    checker = _Checker()
    _check_shape(checker, data)
    if checker.errors:
        raise WorkflowValidationError(checker.errors)
    _check_semantics(checker, data)
    if checker.errors:
        raise WorkflowValidationError(checker.errors)
    names = assign_names(data)
    all_names = names.global_names() + list(names.outputs.values())
    invalid = sorted({name for name in all_names
                      if not _BASIC_NAME.fullmatch(name) or name in RESERVED_NAMES})
    if invalid:
        raise WorkflowValidationError([f"invalid normalized name: {name!r}" for name in invalid])
    result = copy.deepcopy(data)
    for node in result["nodes"]:
        if node["type"] == "action":
            node.setdefault("outputs", [])
    return result
