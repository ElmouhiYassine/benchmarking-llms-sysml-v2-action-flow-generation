"""Deterministic token-based repair; the raw LLM response is never overwritten.

Repairs declaration syntax, role-specific name collisions and unambiguous action
references, and infers missing scalar outputs from decision guards. Never repairs
workflow topology. Authoritative raw/repaired validity is measured during evaluation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

POSTPROCESS_VERSION = "deterministic_repair_v5"
REQUIRED_IMPORTS = ("MOSAICO", "ScalarValues")

SYSML_RESERVED_NAMES = {
    "actor", "all", "default", "end", "entry", "event", "flow", "individual", "library", "new",
    "standard", "verification", "agent",
    "analysis", "decide", "transition", "verify", "rendering", "join", "accept", "exit", "terminate",
    "send",
    "locale",
    "about", "assoc", "behavior", "bool", "chains", "class", "classifier", "composite", "conjugate",
    "conjugates", "conjugation", "connector", "const", "crosses", "datatype", "disjoining", "disjoint",
    "feature", "featured", "featuring", "function", "inv", "inverse", "inverting", "multiplicity",
    "namespace", "portion", "predicate", "redefinition", "specialization", "step", "struct",
    "subclassifier", "subsetting", "subtype", "typed", "typing", "var", "abstract", "expr", "member",
    "intersects", "differences", "unions", "textual", "dependency", "language", "rep",
    "accept", "action", "alias", "allocate", "allocation", "and", "as", "assert",
    "assign", "assume", "attribute", "bind", "binding", "block", "by", "calc", "case", "comment",
    "concern", "connect", "connection", "constraint", "def", "defined", "derived", "do", "doc",
    "else", "enum", "exhibit", "expose", "false", "filter", "first", "for", "fork", "frame", "from",
    "hastype", "if", "implies", "import", "in", "include", "inout", "interface", "istype", "item",
    "loop", "merge", "message", "meta", "metadata", "nonunique", "not", "null", "objective",
    "occurrence", "of", "or", "ordered", "out", "package", "parallel", "part", "perform", "port",
    "private", "protected", "public", "readonly", "redefines", "ref", "references", "render",
    "require", "requirement", "return", "satisfy", "snapshot", "specializes",
    "stakeholder", "state", "subject", "subsets", "succession", "then", "timeslice", "to", "true",
    "type", "until", "use", "variant", "variation", "verify", "via", "view", "viewpoint", "when",
    "while", "xor",
}

_TOKEN = re.compile(
    r"""(?P<comment>/\*.*?\*/|//[^\n]*)
      | (?P<string>"(?:\\.|[^"\\])*")
      | (?P<quoted>'(?:\\.|[^'\\])*')
      | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<number>\d+(?:\.\d+)?)
      | (?P<punct>::>|::|==|!=|<=|>=|&&|\|\||\S)""",
    re.DOTALL | re.VERBOSE,
)
_STATEMENT_START = {None, ";", "{", "}"}
_NODE_KEYWORDS = {"action", "decide", "fork", "join"}


@dataclass
class RepairResult:
    text: str
    changes: list = field(default_factory=list)  # (kind, old_name, new_name, reason)
    issues: list = field(default_factory=list)

    def as_dict(self):
        repairs = []
        types = {
            "import": "missing_import", "output": "missing_guard_output",
            "specializes": "missing_specializes_keyword",
            "action typing": "missing_action_typing_colon",
            "semicolon": "missing_semicolon", "description": "description_assignment",
            "spaced identifier": "identifier_spacing", "reference": "identifier_reference",
            "guard": "guard_syntax", "scalar type": "scalar_type_alias",
            "agent declaration": "agent_declaration_keyword", "agent assignment": "agent_assignment_operator",
        }
        for kind, old, new, reason in self.changes:
            repair = {
                "type": types.get(kind, "identifier_rename"),
                "old_identifier": old, "new_identifier": new, "reason": reason,
            }
            if kind == "agent part def" and "same name" in reason:
                repair["type"] = "agent_type_collision"
            elif kind == "agent instance" and "same name" in reason:
                repair["type"] = "agent_node_collision"
            elif kind == "output" and "." in old:
                action, output = old.rsplit(".", 1)
                inferred = new.rsplit(" : ", 1)[1]
                repair.update(action=action, output=output, inferred_type=inferred)
                if inferred == "Boolean":
                    repair["type"] = "missing_boolean_output"
            elif kind == "output":
                repair["type"] = "identifier_rename"
            repairs.append(repair)
        references_changed = any(
            kind in {"reference", "spaced identifier", "action/control node"} or (kind == "output" and "." not in old)
            for kind, old, *_ in self.changes
        )
        return {
            "repair_version": POSTPROCESS_VERSION,
            "repair_applied": bool(repairs),
            "repair_count": len(repairs),
            "repairs": repairs,
            "remaining_errors": self.issues,
            "reference_changes": references_changed,
            "change_scope": "structural_references" if references_changed else "syntax_declarations",
        }


def _tokenize(text):
    return [
        (m.lastgroup, m.group(), m.start(), m.end())
        for m in _TOKEN.finditer(text)
        if m.lastgroup != "comment"
    ]


def _classify(tokens):
    """Role of every identifier token, decided from its neighbours (None for keywords/other)."""
    roles = {}
    for i, (kind, value, _, _) in enumerate(tokens):
        if kind != "ident":
            continue
        prev = tokens[i - 1][1] if i > 0 else None
        prev2 = tokens[i - 2][1] if i > 1 else None
        prev3 = tokens[i - 3][1] if i > 2 else None
        nxt = tokens[i + 1][1] if i + 1 < len(tokens) else None
        prev_at_start = prev2 in _STATEMENT_START
        role = None
        if prev == "package":
            role = "package"
        elif prev == "def" and prev2 == "action" and prev3 in _STATEMENT_START:
            role = "actiondef"
        elif prev == "def" and prev2 == "part" and prev3 in _STATEMENT_START:
            role = "partdef"
        elif prev in _NODE_KEYWORDS and prev_at_start and value != "def":
            role = "node_decl"
        elif prev == "part" and prev_at_start and value != "def":
            role = "inst_decl"
        elif prev in {"out", "in", "inout"} and prev_at_start:
            role = "out_decl"
        elif prev in _STATEMENT_START and nxt == ":":
            role = "inst_decl"
        elif prev == "." :
            role = "member_ref"
        elif prev in {"first", "then", "else"} or nxt == ".":
            role = "node_ref"
        elif prev == "=" and prev2 == "agent":
            role = "agent_ref"
        elif prev == ":":
            role = "type_ref"
        roles[i] = role
    return roles


def _unique(base, taken):
    candidate = base
    counter = 2
    while candidate in taken:
        candidate = f"{base}{counter}"
        counter += 1
    return candidate


def add_missing_imports(text: str) -> RepairResult:
    """Insert absent `private import X::*;` lines right before the first package."""
    tokens = _tokenize(text)
    imported = {tokens[i + 2][1] for i in range(len(tokens) - 2)
                if tokens[i][1] == "import" and tokens[i + 1][0] == "ident"}
    imported |= {tokens[i + 1][1] for i in range(len(tokens) - 1) if tokens[i][1] == "import"}
    missing = [lib for lib in REQUIRED_IMPORTS if lib not in imported]
    package = next((t for t in tokens if t[1] == "package"), None)
    if not missing or package is None:
        return RepairResult(text)
    lines = "".join(f"private import {lib}::*;\n" for lib in missing)
    start = package[2]
    return RepairResult(text[:start] + lines + text[start:],
                        [("import", "", lib, "missing import") for lib in missing])


def repair_identifiers(text: str, reserved=SYSML_RESERVED_NAMES) -> RepairResult:
    if not text or not text.strip():
        return RepairResult(text or "")
    from .postprocess_rules import (
        repair_declaration_syntax, repair_action_references, inspect_references,
        structure_preserved,
    )

    original = text
    tokens = _tokenize(text)
    workflow_count = sum(
        tokens[i][1] == "action" and tokens[i + 1][1] == "def"
        for i in range(len(tokens) - 1)
    )
    if workflow_count > 1:
        return RepairResult(text, issues=[{
            "type": "unsupported_repair_scope",
            "message": "Multiple action definitions require scoped resolution; automatic repair skipped.",
        }])
    syntax = repair_declaration_syntax(text)
    if any(issue["type"] == "ambiguous_identifier" for issue in syntax.issues):
        return syntax
    imports = add_missing_imports(syntax.text)
    result = _rename(imports.text, reserved)
    references = repair_action_references(result.text)
    outputs = add_missing_guard_outputs(references.text)
    result.text = outputs.text
    result.changes = syntax.changes + imports.changes + result.changes + references.changes + outputs.changes
    result.issues = syntax.issues + references.issues + outputs.issues
    if not structure_preserved(syntax.text, result.text, result.changes):
        return RepairResult(original, issues=[{
            "type": "repair_rollback",
            "message": "Repair changed workflow declarations or control-flow relationships; original retained.",
        }])
    diagnostics = inspect_references(result.text)
    from collections import Counter
    previous = Counter(issue["type"] for issue in inspect_references(syntax.text))
    current = Counter(issue["type"] for issue in diagnostics)
    if any(count > previous[kind] for kind, count in current.items()):
        return RepairResult(original, issues=[{
            "type": "repair_rollback",
            "message": "Repair introduced new reference or structural diagnostics; original retained.",
            "diagnostics": diagnostics,
        }])
    result.issues.extend(diagnostics)
    result.issues = [issue for i, issue in enumerate(result.issues) if issue not in result.issues[:i]]
    return result


def _matching_brace(tokens, open_index):
    depth = 0
    for i in range(open_index, len(tokens)):
        if tokens[i][1] == "{":
            depth += 1
        elif tokens[i][1] == "}":
            depth -= 1
            if depth == 0:
                return i
    return None


def _action_body(tokens, name_index):
    """Recognize a typed action body without scanning into a neighbouring declaration."""
    cursor = name_index + 1
    if cursor + 1 >= len(tokens) or tokens[cursor][1] != ":" or tokens[cursor + 1][0] != "ident":
        return None
    cursor += 2
    while cursor + 1 < len(tokens) and tokens[cursor][1] == "::" and tokens[cursor + 1][0] == "ident":
        cursor += 2
    if cursor >= len(tokens) or tokens[cursor][1] != "{":
        return None
    closing = _matching_brace(tokens, cursor)
    return None if closing is None else (cursor, closing)


def _guard_output_type(tokens):
    """Infer from a scalar literal, or Boolean for a bare guard; never guess comparison types."""
    comparison = False
    for i, (_, value, _, _) in enumerate(tokens):
        if value not in {"==", "!=", "<", ">", "<=", ">="}:
            continue
        comparison = True
        if i == 0 or i + 1 >= len(tokens):
            continue
        for kind, literal, _, _ in (tokens[i - 1], tokens[i + 1]):
            if kind == "string" or kind == "quoted":
                return "String"
            if kind == "number":
                return "Real" if "." in literal else "Integer"
            if kind == "ident" and literal in {"true", "false"}:
                return "Boolean"
    return None if comparison else "Boolean"


def add_missing_guard_outputs(text: str) -> RepairResult:
    """Declare missing action outputs referenced by decision guards."""
    tokens = _tokenize(text)
    if sum(t[1] == "{" for t in tokens) != sum(t[1] == "}" for t in tokens):
        return RepairResult(text, issues=[{
            "type": "unbalanced_braces",
            "message": "Output inference skipped because action boundaries are uncertain.",
        }])
    actions = {}
    for i, (kind, value, _, _) in enumerate(tokens):
        if kind != "ident" or value != "action" or i + 3 >= len(tokens):
            continue
        name_token = tokens[i + 1]
        if name_token[0] != "ident" or tokens[i + 2][1] != ":":
            continue
        body = _action_body(tokens, i + 1)
        if body is None:
            continue
        open_index, close_index = body
        outputs = {}
        for j in range(open_index + 1, close_index - 2):
            if tokens[j][1] == "out" and tokens[j + 1][0] == "ident" and tokens[j + 2][1] == ":":
                type_end = j + 3
                while type_end + 2 < close_index and tokens[type_end + 1][1] == "::":
                    type_end += 2
                outputs[tokens[j + 1][1]] = tokens[type_end][1]
        if name_token[1] in actions:
            # Duplicate declarations cannot safely identify an output's owner.
            actions[name_token[1]] = None
            continue
        actions[name_token[1]] = {
            "open": open_index,
            "close": close_index,
            "outputs": outputs,
            "missing": {},
        }

    issues = []
    for i, token in enumerate(tokens):
        if token[1] != "if":
            continue
        end = i + 1
        while end < len(tokens) and tokens[end][1] not in {"then", ";", "{", "}", "if", "else"}:
            end += 1
        if end >= len(tokens) or tokens[end][1] != "then" or end == i + 1:
            issues.append({"type": "malformed_guard", "message": "Incomplete guard/branch left unchanged."})
            continue
        guard = tokens[i + 1:end]
        for j in range(len(guard) - 2):
            if guard[j][0] != "ident" or guard[j + 1][1] != "." or guard[j + 2][0] != "ident":
                continue
            if (j and guard[j - 1][1] == ".") or (j + 3 < len(guard) and guard[j + 3][1] == "."):
                issues.append({"type": "unsupported_guard_reference", "message": "Nested feature reference left unchanged."})
                continue
            action = actions.get(guard[j][1])
            output_name = guard[j + 2][1]
            context = guard[j:j + 5]
            if j >= 2 and guard[j - 1][1] in {"==", "!=", "<", ">", "<=", ">="}:
                context = guard[j - 2:j + 3]
            output_type = _guard_output_type(context)
            arithmetic = {"+", "-", "*", "/", "%", "^"}
            if (j and guard[j - 1][1] in arithmetic) or (
                j + 3 < len(guard) and guard[j + 3][1] in arithmetic | {"("}
            ):
                output_type = None
            if action is not None:
                existing = action["outputs"].get(output_name) or action["missing"].get(output_name)
                if output_type is None:
                    if not existing:
                        issues.append({
                            "type": "ambiguous_guard_output_type", "action": guard[j][1],
                            "output": output_name, "message": "Guard context does not establish a safe scalar type.",
                        })
                    continue
                compatible_numeric = {existing, output_type} <= {"Integer", "Real"}
                if existing and existing != output_type and not compatible_numeric:
                    issues.append({
                        "type": "guard_output_type_conflict", "action": guard[j][1],
                        "output": output_name, "declared_type": existing, "expected_type": output_type,
                    })
                    action["missing"].pop(output_name, None)
                    action.setdefault("conflicts", set()).add(output_name)
                elif not existing and output_name not in action.get("conflicts", set()):
                    if output_name in SYSML_RESERVED_NAMES:
                        issues.append({
                            "type": "reserved_guard_output", "action": guard[j][1], "output": output_name,
                            "message": "Cannot infer this declaration while preserving the guard identifier.",
                        })
                    else:
                        action["missing"][output_name] = output_type

    insertions = []
    changes = []
    for action_name, action in actions.items():
        if action is None or not action["missing"]:
            continue
        open_token = tokens[action["open"]]
        close_token = tokens[action["close"]]
        line_start = text.rfind("\n", 0, open_token[2]) + 1
        action_indent = len(text[line_start:open_token[2]]) - len(text[line_start:open_token[2]].lstrip())
        member_indent = " " * (action_indent + 4)
        newline = "\r\n" if "\r\n" in text else "\n"
        declarations = "".join(
            f"{newline}{member_indent}out {name} : {scalar_type};"
            for name, scalar_type in sorted(action["missing"].items())
        )
        insertions.append((close_token[2], declarations))
        changes.extend(
            ("output", f"{action_name}.{name}", f"{name} : {scalar_type}", "missing output used in decision guard")
            for name, scalar_type in sorted(action["missing"].items())
        )

    for offset, addition in sorted(insertions, reverse=True):
        text = text[:offset] + addition + text[offset:]
    return RepairResult(text, changes, issues)


def _rename(text: str, reserved) -> RepairResult:
    tokens = _tokenize(text)
    roles = _classify(tokens)

    declared = {k: set() for k in ("package", "actiondef", "partdef", "node_decl", "inst_decl", "out_decl")}
    for i, role in roles.items():
        if role in declared:
            declared[role].add(tokens[i][1])
    taken = set().union(*declared.values())
    action_nodes = {tokens[i][1] for i, role in roles.items()
                    if role == "node_decl" and tokens[i - 1][1] == "action"}

    maps = {"package": {}, "actiondef": {}, "partdef": {}, "node": {}, "inst": {}, "out": {}}
    kind_of = {"package": "package", "actiondef": "action def", "partdef": "agent part def",
               "node_decl": "action/control node", "inst_decl": "agent instance", "out_decl": "output"}
    map_of = {"package": "package", "actiondef": "actiondef", "partdef": "partdef",
              "node_decl": "node", "inst_decl": "inst", "out_decl": "out"}
    changes = []

    for role in ("package", "actiondef", "partdef", "node_decl", "inst_decl", "out_decl"):
        for name in sorted(declared[role]):
            if name in reserved:
                new = name + "_"
                while new in taken:
                    new += "_"
                taken.add(new)
                maps[map_of[role]][name] = new
                changes.append((kind_of[role], name, new, "reserved keyword"))

    def current(role, name):
        return maps[map_of[role]].get(name, name)

    nodes = {current("node_decl", n) for n in declared["node_decl"]} | {"start", "done"}
    partdefs = {current("partdef", n) for n in declared["partdef"]}
    used = taken | nodes | partdefs | {current("inst_decl", n) for n in declared["inst_decl"]}
    instances = {current("inst_decl", n) for n in declared["inst_decl"]}

    for name in sorted(declared["partdef"]):
        now = current("partdef", name)
        if now in nodes or now in instances or now in {"Step", "SolutionAgent"}:
            new = _unique(now + "Type", used)
            used.add(new)
            maps["partdef"][name] = new
            reason = ("same name as an action/control node" if now in nodes else
                      "same name as an agent instance" if now in instances else "same name as an imported workflow type")
            changes.append(("agent part def", now, new, reason))
    partdefs = {current("partdef", n) for n in declared["partdef"]}

    for name in sorted(declared["inst_decl"]):
        now = current("inst_decl", name)
        reason = "same name as its agent part def" if now in partdefs else (
            "same name as an action/control node" if now in nodes else None)
        if reason:
            new = _unique(now + "Agent", used)
            used.add(new)
            maps["inst"][name] = new
            changes.append(("agent instance", now, new, reason))

    if not changes:
        return RepairResult(text)

    replacements = []
    for i, role in roles.items():
        value = tokens[i][1]
        new = None
        if role in map_of:
            new = maps[map_of[role]].get(value)
        elif role == "node_ref":
            new = maps["node"].get(value)
        elif role == "agent_ref":
            new = maps["inst"].get(value)
        elif role == "member_ref":
            if i >= 2 and tokens[i - 2][1] in action_nodes:
                new = maps["out"].get(value)
        elif role == "type_ref" and value in maps["partdef"]:
            action_typing = i >= 3 and tokens[i - 3][1] == "action"
            if not (action_typing and value == "Step"):
                new = maps["partdef"][value]
        if new:
            replacements.append((tokens[i][2], tokens[i][3], new))
    for start, end, new in sorted(replacements, reverse=True):
        text = text[:start] + new + text[end:]
    return RepairResult(text, changes)
