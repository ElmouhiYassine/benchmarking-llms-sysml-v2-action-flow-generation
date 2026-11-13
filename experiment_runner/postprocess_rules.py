"""Conservative token edits and reference diagnostics for direct SysML generation."""
from collections import Counter

from .postprocess import RepairResult, _action_body, _classify, _tokenize


def _apply(text, edits):
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def _normal(name):
    # Digits are significant: task1 and task2 must never become interchangeable.
    return name.replace("_", "").lower()


def _flow_references(tokens):
    return [
        i for i, token in enumerate(tokens)
        if i and token[0] == "ident" and tokens[i - 1][1] in {"first", "then", "else"}
    ]


def _declarations(tokens):
    roles = _classify(tokens)
    return {i: role for i, role in roles.items()
            if role in {"node_decl", "inst_decl", "partdef", "out_decl", "actiondef", "package"}}


_STATEMENT_BOUNDARY = {None, ";", "{", "}"}
_SCALAR_ALIASES = {"Float": "Real", "float": "Real"}


def _in_guard(tokens, i):
    for j in range(i - 1, -1, -1):
        if tokens[j][1] in {";", "{", "}", "then"}:
            return False
        if tokens[j][1] == "if":
            return True
    return False


def _repair_token_forms(tokens, i, declared, edits, changes):
    """Single-token or adjacent-token forms with exactly one valid SysML equivalent."""
    value = tokens[i][1]
    before = tokens[i - 1][1] if i else None
    after = tokens[i + 1] if i + 1 < len(tokens) else None
    if value == "else" and after and after[1] == "if":
        edits.append((tokens[i][2], after[2], ""))
        changes.append(("guard", "else if", "if", "'else if' replaced by 'if'"))
    elif (value == "else" and after and after[0] == "ident" and i + 4 < len(tokens)
          and tokens[i + 2][1] == "." and tokens[i + 3][0] == "ident" and tokens[i + 4][1] == "then"):
        edits.append((after[2], after[2], "if "))
        changes.append(("guard", "else " + after[1], "if " + after[1], "guarded 'else' branch missing 'if'"))
    elif value in _SCALAR_ALIASES and before == ":" and value not in declared:
        edits.append((tokens[i][2], tokens[i][3], _SCALAR_ALIASES[value]))
        changes.append(("scalar type", value, _SCALAR_ALIASES[value], "SysML v2 has no Float; Real is the scalar type"))
    elif value == "agent" and before in _STATEMENT_BOUNDARY and after and after[0] == "ident" and i + 2 < len(tokens):
        following = tokens[i + 2][1]
        if following == ":":
            edits.append((tokens[i][2], after[2], ""))
            changes.append(("agent declaration", "agent " + after[1], after[1], "stray 'agent' keyword before instance declaration"))
        elif following in {";", "}"}:
            edits.append((tokens[i][3], tokens[i][3], " ="))
            changes.append(("agent assignment", "agent " + after[1], "agent = " + after[1], "missing '=' in agent assignment"))
    elif value == "!" and after and after[0] == "ident" and _in_guard(tokens, i):
        edits.append((tokens[i][2], after[2], "not "))
        changes.append(("guard", "!", "not", "'!' is not SysML v2 negation"))


def repair_declaration_syntax(text):
    result = RepairResult(text)
    for _ in range(len(_tokenize(text)) + 1):
        step = _repair_declaration_syntax_once(result.text)
        result.changes.extend(step.changes)
        result.issues.extend(i for i in step.issues if i not in result.issues)
        if step.text == result.text:
            return result
        result.text = step.text
    return RepairResult(text, issues=[{
        "type": "repair_rollback", "message": "Declaration repair did not converge; original retained.",
    }])


def _repair_declaration_syntax_once(text):
    tokens = _tokenize(text)
    changes, issues, edits = [], [], []
    references = {tokens[i][1] for i in _flow_references(tokens)}
    declared = {tokens[i][1] for i in _declarations(tokens)}
    for i, token in enumerate(tokens):
        _repair_token_forms(tokens, i, declared, edits, changes)
        values = [t[1] for t in tokens[i:i + 5]]
        if len(values) >= 5 and values[:2] == ["part", "def"] and (
            tokens[i + 2][0] == "ident" and values[3:] == ["SolutionAgent", "{"]
        ):
            edits.append((tokens[i + 3][2], tokens[i + 3][2], "specializes "))
            changes.append(("specializes", values[2], values[2], "missing specializes before SolutionAgent"))
        if len(values) >= 4 and values[0] == "action" and tokens[i + 1][0] == "ident" and (
            values[1] != "def" and values[2:4] == ["Step", "{"]
        ):
            edits.append((tokens[i + 2][2], tokens[i + 2][2], ": "))
            changes.append(("action typing", values[1], values[1], "missing ':' before Step"))
        if token[1] != "action" or i + 1 >= len(tokens) or tokens[i + 1][1] == "def":
            continue
        end = i + 1
        while end < len(tokens) and tokens[end][0] == "ident":
            end += 1
        if end - i <= 2 or end >= len(tokens) or tokens[end][1] != ":":
            continue
        words = [t[1] for t in tokens[i + 1:end]]
        candidates = sorted(ref for ref in references if _normal(ref) == _normal("".join(words)))
        candidates = [ref for ref in candidates if ref not in declared]
        old = text[tokens[i + 1][2]:tokens[end - 1][3]]
        if any(t[0] != "ident" for t in tokens[i + 1:end]) or "/" in old:
            issues.append({"type": "ambiguous_identifier", "identifier": old, "candidates": candidates})
            continue
        if len(candidates) != 1:
            issues.append({"type": "ambiguous_identifier", "identifier": old, "candidates": candidates})
            continue
        new = candidates[0]
        edits.append((tokens[i + 1][2], tokens[end - 1][3], new))
        changes.append(("spaced identifier", old, new, "unique matching control-flow reference"))
    text = _apply(text, edits)

    # Delimiters are inferred only at a complete statement followed by a line break or closing brace.
    tokens = _tokenize(text)
    edits = []
    terminated = set()
    roles = _classify(tokens)
    for i, token in enumerate(tokens):
        value = token[1]
        end = None
        if value in {"decide", "fork", "join"} and i + 1 < len(tokens) and tokens[i + 1][0] == "ident":
            if roles.get(i + 1) == "node_decl":
                end = i + 1
        elif roles.get(i) == "inst_decl" and i + 2 < len(tokens) and tokens[i + 1][1] == ":":
            end = i + 2
        elif value in {"out", "in", "inout"} and i + 3 < len(tokens) and tokens[i + 2][1] == ":":
            end = i + 3
        elif value == "agent" and i + 2 < len(tokens) and tokens[i + 1][1] == "=":
            end = i + 2
        elif value == "description":
            if i + 1 < len(tokens) and tokens[i + 1][0] == "string":
                prefix = "" if i and tokens[i - 1][1] == "::>" else "::> "
                edits.append((token[2], token[2], prefix))
                edits.append((token[3], token[3], " ="))
                changes.append(("description", "description", "description", "missing assignment operator"))
                end = i + 1
            elif i + 2 < len(tokens) and tokens[i + 1][1] == "=" and tokens[i + 2][0] == "string":
                end = i + 2
        elif value == "first" and i + 1 < len(tokens) and tokens[i + 1][0] == "ident":
            if i + 3 < len(tokens) and tokens[i + 2][1] == "then" and tokens[i + 3][0] == "ident":
                end = i + 3
            elif i + 2 < len(tokens) and tokens[i + 2][1] in {"if", "else"}:
                end = i + 1
        elif value == "then" and i + 1 < len(tokens) and tokens[i + 1][0] == "ident":
            end = i + 1
        elif value == "else" and i + 1 < len(tokens) and tokens[i + 1][0] == "ident":
            end = i + 1
        if end is None or end + 1 >= len(tokens):
            continue
        nxt = tokens[end + 1]
        gap = text[tokens[end][3]:nxt[2]]
        if nxt[1] == ";" or (nxt[1] != "}" and "\n" not in gap):
            continue
        # A qualified name or other continuation is not a missing terminator.
        following_instance = (
            nxt[0] == "ident" and end + 3 < len(tokens)
            and tokens[end + 2][1] == ":" and tokens[end + 3][0] == "ident"
        )
        if not following_instance and nxt[1] not in {
            "}", "action", "part", "decide", "fork", "join", "first", "if",
            "else", "agent", "out", "in", "inout", "::>", "description",
        }:
            continue
        if tokens[end][3] in terminated:
            continue
        terminated.add(tokens[end][3])
        edits.append((tokens[end][3], tokens[end][3], ";"))
        changes.append(("semicolon", value, value, "complete statement missing terminator"))
    return RepairResult(_apply(text, list(set(edits))), changes, issues)


def repair_action_references(text):
    tokens = _tokenize(text)
    declarations = _declarations(tokens)
    actions = {tokens[i][1] for i, role in declarations.items()
               if role == "node_decl" and tokens[i - 1][1] == "action"}
    nodes = {tokens[i][1] for i, role in declarations.items() if role == "node_decl"}
    edits, changes, issues = [], [], []
    flow = _flow_references(tokens)
    references = set(flow)
    for i, token in enumerate(tokens):
        if token[1] != "if":
            continue
        end = next((j for j in range(i + 1, len(tokens)) if tokens[j][1] in {"then", ";"}), len(tokens))
        references.update(
            j for j in range(i + 1, end - 2)
            if tokens[j][0] == "ident" and tokens[j + 1][1] == "."
            and (j == i + 1 or tokens[j - 1][1] != ".")
        )
    for i in sorted(references):
        value = tokens[i][1]
        if value in nodes or value in {"start", "done"}:
            continue
        # Include control nodes when detecting ambiguity, but never select one as an action.
        candidates = sorted(n for n in nodes if _normal(n) == _normal(value))
        if len(candidates) == 1 and candidates[0] in actions:
            edits.append((tokens[i][2], tokens[i][3], candidates[0]))
            changes.append(("reference", value, candidates[0], "unique action after case/underscore normalization"))
        elif i in flow:
            issues.append({"type": "unresolved_control_reference", "identifier": value, "candidates": candidates})
    return RepairResult(_apply(text, edits), changes, issues)


def structure_preserved(before, after, changes):
    """Check node multiplicity and ordered flow endpoints, allowing only logged identifier edits."""
    renames = {}
    output_renames = {}
    for kind, old, new, _ in changes:
        if kind in {"action/control node", "reference"}:
            for key, value in list(renames.items()):
                if value == old:
                    renames[key] = new
            renames[old] = new
        elif kind == "output" and "." not in old:
            output_renames[old] = new

    def signature(text, translate, members):
        tokens = _tokenize(text)
        declarations = _declarations(tokens)
        nodes = [(tokens[i - 1][1], translate.get(tokens[i][1], tokens[i][1]))
                 for i, role in declarations.items() if role == "node_decl"]
        actions = {tokens[i][1] for i, role in declarations.items()
                   if role == "node_decl" and tokens[i - 1][1] == "action"}
        references = [(tokens[i - 1][1], translate.get(tokens[i][1], tokens[i][1]))
                      for i in _flow_references(tokens)]
        guards = []
        for i, token in enumerate(tokens):
            if token[1] != "if":
                continue
            end = next((j for j in range(i + 1, len(tokens)) if tokens[j][1] in {"then", ";"}), len(tokens))
            guards.append(tuple(
                members.get(t[1], t[1]) if j >= i + 3 and tokens[j - 1][1] == "." and tokens[j - 2][1] in actions
                else translate.get(t[1], t[1]) if j + 1 < end and tokens[j + 1][1] == "."
                else t[1]
                for j, t in enumerate(tokens[i + 1:end], i + 1)
            ))
        return nodes, references, guards

    return signature(before, renames, output_renames) == signature(after, {}, {})


def inspect_references(text):
    tokens = _tokenize(text)
    declarations = _declarations(tokens)
    nodes = {tokens[i][1] for i, role in declarations.items() if role == "node_decl"}
    agents = {tokens[i][1] for i, role in declarations.items() if role == "inst_decl"}
    issues = []
    names = [tokens[i][1] for i, role in declarations.items()
             if role in {"node_decl", "inst_decl", "partdef"}]
    for name, count in Counter(names).items():
        if count > 1:
            issues.append({"type": "duplicate_identifier", "identifier": name, "count": count})
    for name in sorted(nodes & {"start", "done"}):
        issues.append({"type": "builtin_node_collision", "identifier": name,
                       "message": "Cannot distinguish an explicit node from the built-in endpoint; left unchanged."})
    for i in _flow_references(tokens):
        if tokens[i][1] not in nodes | {"start", "done"}:
            issues.append({"type": "unresolved_control_reference", "identifier": tokens[i][1]})
    roles = _classify(tokens)
    for i, role in roles.items():
        if role == "agent_ref" and tokens[i][1] not in agents:
            issues.append({"type": "unresolved_agent_reference", "identifier": tokens[i][1]})
    actions = {}
    for i, role in declarations.items():
        if role != "node_decl" or tokens[i - 1][1] != "action":
            continue
        body = _action_body(tokens, i)
        if body is None:
            continue
        opening, closing = body
        output_names = [
            tokens[j + 1][1] for j in range(opening + 1, closing - 2)
            if tokens[j][1] == "out" and tokens[j + 2][1] == ":"
        ]
        for output, count in Counter(output_names).items():
            if count > 1:
                issues.append({"type": "duplicate_action_output", "action": tokens[i][1],
                               "output": output, "count": count})
        actions[tokens[i][1]] = set(output_names)
    for i, token in enumerate(tokens):
        if token[1] != "if":
            continue
        end = next((j for j in range(i + 1, len(tokens)) if tokens[j][1] in {"then", ";"}), len(tokens))
        for j in range(i + 1, end - 2):
            if tokens[j][0] == "ident" and tokens[j + 1][1] == "." and tokens[j + 2][0] == "ident":
                owner, output = tokens[j][1], tokens[j + 2][1]
                if owner not in actions:
                    issues.append({"type": "invalid_guard_producer", "identifier": owner, "output": output})
                elif output not in actions[owner]:
                    issues.append({"type": "undeclared_guard_output", "action": owner, "output": output})
    from eval.workflow_parser import parse_sysml_workflow

    try:
        parse_sysml_workflow(text)
    except ValueError as exc:
        issues.append({"type": "workflow_ir_parse_error", "message": str(exc)})
    # The IR extractor is deliberately permissive; only kernel evaluation establishes SysML validity.
    if sum(t[1] == "{" for t in tokens) != sum(t[1] == "}" for t in tokens):
        issues.append({"type": "unbalanced_braces", "message": "Brace delimiters remain unbalanced."})
    if any(t[0] == "punct" and t[1] == '"' for t in tokens):
        issues.append({"type": "malformed_string_literal", "message": "Unbalanced quoting left unchanged."})
    return issues
