import re
from typing import Any, Dict


def _mask_strings_and_comments(code: str) -> str:
    """
    Replace strings and comments with spaces while preserving
    character positions.

    This allows regex-based structural parsing without accidentally
    recognizing SysML keywords inside descriptions.
    """

    chars = list(code)
    i = 0
    n = len(chars)

    while i < n:

        # ----------------------------------------------------
        # // line comment
        # ----------------------------------------------------

        if (
            i + 1 < n
            and chars[i] == "/"
            and chars[i + 1] == "/"
        ):
            while i < n and chars[i] != "\n":
                chars[i] = " "
                i += 1

            continue

        # ----------------------------------------------------
        # /* block comment */
        # ----------------------------------------------------

        if (
            i + 1 < n
            and chars[i] == "/"
            and chars[i + 1] == "*"
        ):
            chars[i] = " "
            chars[i + 1] = " "
            i += 2

            while i + 1 < n:

                if (
                    chars[i] == "*"
                    and chars[i + 1] == "/"
                ):
                    chars[i] = " "
                    chars[i + 1] = " "
                    i += 2
                    break

                if chars[i] != "\n":
                    chars[i] = " "

                i += 1

            continue

        # ----------------------------------------------------
        # String literal
        # ----------------------------------------------------

        if chars[i] == '"':
            chars[i] = " "
            i += 1

            while i < n:

                # escaped character
                if (
                    chars[i] == "\\"
                    and i + 1 < n
                ):
                    chars[i] = " "
                    chars[i + 1] = " "
                    i += 2
                    continue

                if chars[i] == '"':
                    chars[i] = " "
                    i += 1
                    break

                if chars[i] != "\n":
                    chars[i] = " "

                i += 1

            continue

        i += 1

    return "".join(chars)


def _find_matching_brace(
    masked_code: str,
    opening_brace: int
) -> int:

    depth = 0

    for i in range(
        opening_brace,
        len(masked_code)
    ):

        if masked_code[i] == "{":
            depth += 1

        elif masked_code[i] == "}":
            depth -= 1

            if depth == 0:
                return i

    raise ValueError(
        "Unmatched '{' in SysML code."
    )


# ============================================================
# Edge helper
# ============================================================

def add_edge(
    workflow,
    source,
    target,
    edge_type="control",
    condition=None
):
    """
    Add an edge while avoiding duplicates.
    """

    edge = {
        "source": source,
        "target": target,
        "type": edge_type,
    }

    if condition is not None:
        edge["condition"] = condition

    if edge not in workflow["edges"]:
        workflow["edges"].append(edge)

    if target == "done":

        termination = {
            "source": source,
            "target": "done",
        }

        if termination not in workflow["terminations"]:
            workflow["terminations"].append(
                termination
            )


def _leading_anonymous_fork(text):
    """
    Parse an anonymous fork at the start of ``text``:

        then fork; then A; then B;

    Returns the branch names, or None when ``text`` does not start with
    an anonymous fork.
    """

    prefix = re.match(r"\s*then\s+fork\s*;", text)

    if not prefix:
        return None

    branches = []
    position = prefix.end()

    while True:
        branch = re.match(
            r"\s*then\s+([A-Za-z_]\w*)\s*;",
            text[position:],
        )

        if not branch:
            return branches

        branches.append(branch.group(1))
        position += branch.end()


# ============================================================
# Decision condition parser
# ============================================================

def parse_condition(
    condition: str
) -> Dict[str, Any]:

    condition = condition.strip()

    # --------------------------------------------------------
    # action.output == value
    # action.output != value
    # --------------------------------------------------------

    match = re.fullmatch(
        r"([A-Za-z_]\w*)"
        r"\."
        r"([A-Za-z_]\w*)"
        r"\s*(==|!=)\s*"
        r"(.+)",
        condition,
        re.DOTALL,
    )

    if match:

        producer, output, operator, raw_value = (
            match.groups()
        )

        raw_value = raw_value.strip()

        if raw_value.lower() == "true":

            value = True
            value_type = "Boolean"

        elif raw_value.lower() == "false":

            value = False
            value_type = "Boolean"

        elif (
            len(raw_value) >= 2
            and raw_value.startswith('"')
            and raw_value.endswith('"')
        ):

            value = raw_value[1:-1]
            value_type = "String"

        else:

            try:
                value = int(raw_value)
                value_type = "Integer"

            except ValueError:

                try:
                    value = float(raw_value)
                    value_type = "Real"

                except ValueError:
                    value = raw_value
                    value_type = "Expression"

        return {
            "raw": condition,
            "producer": producer,
            "output": output,
            "operator": operator,
            "value": value,
            "value_type": value_type,
        }

    # --------------------------------------------------------
    # SAP-SAM form:
    #
    # condition1.result
    # --------------------------------------------------------

    match = re.fullmatch(
        r"([A-Za-z_]\w*)"
        r"\."
        r"([A-Za-z_]\w*)",
        condition,
    )

    if match:

        producer, output = match.groups()

        return {
            "raw": condition,
            "producer": producer,
            "output": output,
            "operator": "truthy",
            "value": True,
            "value_type": "Boolean",
        }

    # --------------------------------------------------------
    # Unknown / more complex expression
    # --------------------------------------------------------

    return {
        "raw": condition,
        "producer": None,
        "output": None,
        "operator": None,
        "value": None,
        "value_type": "Unknown",
    }


# ============================================================
# SysML workflow extractor
# ============================================================

def parse_sysml_workflow(
    sysml_code: str,
    preserve_explicit_done: bool = True,
) -> Dict[str, Any]:

    masked = _mask_strings_and_comments(
        sysml_code
    )

    workflow = {
        "package": None,
        "action_def": None,

        "agents": [],

        "actions": {},
        "decisions": {},
        "forks": [],
        "joins": [],

        "edges": [],
        "terminations": [],
    }

    # ========================================================
    # Package
    # ========================================================

    match = re.search(
        r"\bpackage\s+"
        r"([A-Za-z_]\w*)"
        r"\s*\{",
        masked,
    )

    if match:
        workflow["package"] = match.group(1)

    # ========================================================
    # Main action definition
    # ========================================================

    match = re.search(
        r"\baction\s+def\s+"
        r"([A-Za-z_]\w*)"
        r"\s*\{",
        masked,
    )

    if match:
        workflow["action_def"] = match.group(1)

    # ========================================================
    # Agent type definitions
    # ========================================================

    for match in re.finditer(
        r"\bpart\s+def\s+"
        r"([A-Za-z_]\w*)"
        r"\s+specializes\s+"
        r"([A-Za-z_]\w*)"
        r"\s*\{",
        masked,
    ):

        workflow["agents"].append({
            "type": match.group(1),
            "specializes": match.group(2),
            "instance": None,
        })

    agent_types = {
        agent["type"]
        for agent in workflow["agents"]
    }

    # ========================================================
    # Agent instances
    #
    # Supports:
    #
    # part x : Agent;
    #
    # and SAP-SAM:
    #
    # x : Agent;
    # ========================================================

    for match in re.finditer(
        r"(?m)^\s*"
        r"(?:part\s+)?"
        r"([A-Za-z_]\w*)"
        r"\s*:\s*"
        r"([A-Za-z_]\w*)"
        r"\s*;",
        masked,
    ):

        instance_name, agent_type = (
            match.groups()
        )

        if agent_type not in agent_types:
            continue

        for agent in workflow["agents"]:

            if (
                agent["type"] == agent_type
                and agent["instance"] is None
            ):
                agent["instance"] = (
                    instance_name
                )
                break

    # ========================================================
    # Actions
    # ========================================================

    action_pattern = re.compile(
        r"\baction\s+"
        r"(?!def\b)"
        r"([A-Za-z_]\w*)"
        r"\s*"
        r"(?::\s*([A-Za-z_]\w*))?"
        r"\s*([;{])"
    )

    action_spans = []
    anonymous_fork_index = 0

    search_position = 0

    while True:

        match = action_pattern.search(
            masked,
            search_position,
        )

        if not match:
            break

        action_name = match.group(1)
        action_type = match.group(2)

        if match.group(3) == "{":
            opening_brace = match.end() - 1
            closing_brace = _find_matching_brace(masked, opening_brace)
            body = sysml_code[opening_brace + 1:closing_brace]
            declaration_end = closing_brace + 1
        else:
            body = ""
            declaration_end = match.end()

        # ----------------------------------------------------
        # Description
        # ----------------------------------------------------

        description_match = re.search(
            r"(?:(?:::>|:>>)\s*)?"
            r"description\s*=\s*"
            r'"((?:\\.|[^"\\])*)"\s*;',
            body,
            re.DOTALL,
        )

        description = (
            description_match.group(1)
            if description_match
            else ""
        )

        # ----------------------------------------------------
        # Agent
        # ----------------------------------------------------

        agent_match = re.search(
            r"(?:(?:::>|:>>)\s*)?"
            r"agent\s*=\s*"
            r"([A-Za-z_]\w*)"
            r"\s*;",
            body,
        )

        agent = (
            agent_match.group(1)
            if agent_match
            else None
        )

        # ----------------------------------------------------
        # Outputs
        # ----------------------------------------------------

        outputs = []

        for output_match in re.finditer(
            r"\bout\s+"
            r"([A-Za-z_]\w*)"
            r"\s*:\s*"
            r"([A-Za-z_][\w:]*)"
            r"\s*;",
            body,
        ):

            outputs.append({
                "name": output_match.group(1),
                "type": output_match.group(2),
            })

        # decisionStep inherits Boolean result
        # from your MOSAICO model.
        if (
            (action_type or "").lower()
            == "decisionstep"
            and not any(
                output["name"] == "result"
                for output in outputs
            )
        ):

            outputs.append({
                "name": "result",
                "type": "Boolean",
                "inherited": True,
            })

        workflow["actions"][
            action_name
        ] = {
            "name": action_name,
            "type": action_type or "action",
            "description": description,
            "agent": agent,
            "outputs": outputs,
        }

        # Needed to reconstruct old chained syntax.
        action_spans.append({
            "name": action_name,
            "start": match.start(),
            "end": declaration_end,
        })

        branches = _leading_anonymous_fork(
            masked[declaration_end:declaration_end + 1599]
        )
        if branches is not None:
            fork_name = f"__FORK_{anonymous_fork_index}__"
            anonymous_fork_index += 1
            workflow["forks"].append(fork_name)
            add_edge(workflow, action_name, fork_name)
            for branch in branches:
                add_edge(workflow, fork_name, branch)

        # Continue from the declaration so nested action declarations are
        # discovered as well as their containing action.
        search_position = match.end()

    # ========================================================
    # Anonymous fork after an initial succession
    #
    # first start;
    # then fork; then A; then B;
    #
    # -> start -> fork, fork -> A, fork -> B
    # ========================================================

    for match in re.finditer(
        r"\bfirst\s+"
        r"([A-Za-z_]\w*)"
        r"\s*;"
        r"(?=\s*then\s+fork\s*;)",
        masked,
    ):

        branches = _leading_anonymous_fork(masked[match.end():])

        fork_name = f"__FORK_{anonymous_fork_index}__"
        anonymous_fork_index += 1
        workflow["forks"].append(fork_name)
        add_edge(workflow, match.group(1), fork_name)

        for branch in branches:
            add_edge(workflow, fork_name, branch)

    # ========================================================
    # Decisions
    # ========================================================

    for match in re.finditer(
        r"\bdecide\s+"
        r"([A-Za-z_]\w*)"
        r"\s*;",
        masked,
    ):

        decision_name = match.group(1)

        workflow["decisions"][
            decision_name
        ] = {
            "name": decision_name,
            "branches": [],
        }

    # ========================================================
    # Forks
    # ========================================================

    named_forks = [
        match.group(1)
        for match in re.finditer(
            r"\bfork\s+"
            r"([A-Za-z_]\w*)"
            r"\s*;",
            masked,
        )
    ]
    workflow["forks"] = list(dict.fromkeys(
        workflow["forks"] + named_forks
    ))

    # ========================================================
    # Joins
    # ========================================================

    workflow["joins"] = list(
        dict.fromkeys(
            match.group(1)
            for match in re.finditer(
                r"\bjoin\s+"
                r"([A-Za-z_]\w*)"
                r"\s*;",
                masked,
            )
        )
    )

    # ========================================================
    # Explicit control-flow syntax
    #
    # first A then B;
    # ========================================================

    for match in re.finditer(
        r"\bfirst\s+"
        r"([A-Za-z_]\w*)"
        r"\s+then\s+"
        r"([A-Za-z_]\w*)"
        r"\s*;",
        masked,
    ):

        source, target = match.groups()

        if target in {"action", "fork", "join"} or (
            target == "done" and not preserve_explicit_done
        ):
            continue

        add_edge(
            workflow,
            source,
            target,
        )

    # ========================================================
    # Legacy initial succession
    #
    # first start;
    # then action A ...
    #
    # -> start -> A
    # ========================================================

    for match in re.finditer(
        r"\bfirst\s+"
        r"([A-Za-z_]\w*)"
        r"\s*;"
        r"\s*then\s+action\s+"
        r"([A-Za-z_]\w*)"
        r"\b",
        masked,
    ):

        source, target = match.groups()

        add_edge(
            workflow,
            source,
            target,
        )

    # ========================================================
    # Legacy action chaining
    #
    # action A { ... } then action B { ... }
    #
    # action A { ... } then joinEnd;
    #
    # action A { ... } then fork F;
    #
    # action A { ... } then join J;
    #
    # action A { ... } then done;
    # ========================================================

    for action_span in action_spans:

        source = action_span["name"]

        # Only inspect the immediate text following
        # the action body.
        tail = masked[
            action_span["end"]:
            action_span["end"] + 800
        ]

        # ----------------------------------------------------
        # then action B
        # ----------------------------------------------------

        match = re.match(
            r"\s*(?:until\b.*?;\s*)?"
            r"then\s+(?:loop\s+)?action\s+"
            r"([A-Za-z_]\w*)"
            r"\b",
            tail,
            re.DOTALL,
        )

        if match:

            add_edge(
                workflow,
                source,
                match.group(1),
            )

            continue

        # ----------------------------------------------------
        # then fork F;
        # ----------------------------------------------------

        match = re.match(
            r"\s*then\s+fork\s+"
            r"([A-Za-z_]\w*)"
            r"\s*;",
            tail,
        )

        if match:

            add_edge(
                workflow,
                source,
                match.group(1),
            )

            continue

        # ----------------------------------------------------
        # then join J;
        # ----------------------------------------------------

        match = re.match(
            r"\s*then\s+join\s+"
            r"([A-Za-z_]\w*)"
            r"\s*;",
            tail,
        )

        if match:

            add_edge(
                workflow,
                source,
                match.group(1),
            )

            continue

        # ----------------------------------------------------
        # then done;
        # ----------------------------------------------------

        match = re.match(
            r"\s*then\s+done\s*;",
            tail,
        )

        if match:

            add_edge(
                workflow,
                source,
                "done",
            )

            continue

        # ----------------------------------------------------
        # then someNode;
        #
        # Example:
        #
        # action A { ... } then joinEnd;
        # ----------------------------------------------------

        if re.match(r"\s*then\s+fork\s*;", tail):
            continue

        match = re.match(
            r"\s*then\s+"
            r"([A-Za-z_]\w*)"
            r"\s*;",
            tail,
        )

        if match:

            add_edge(
                workflow,
                source,
                match.group(1),
            )

    # ========================================================
    # Legacy fork/join chaining
    #
    # join J;
    # then done;
    #
    # or:
    #
    # then join J;
    # then done;
    #
    # Also supports:
    #
    # join J;
    # then action A ...
    # ========================================================

    for node_kind, node_names in [
        ("fork", workflow["forks"]),
        ("join", workflow["joins"]),
    ]:

        for node_name in node_names:

            declaration_pattern = re.compile(
                rf"\b(?:then\s+)?"
                rf"{node_kind}\s+"
                rf"{re.escape(node_name)}"
                rf"\s*;"
            )

            declarations = list(
                declaration_pattern.finditer(
                    masked
                )
            )

            for declaration in declarations:

                tail = masked[
                    declaration.end():
                    declaration.end() + 800
                ]

                # --------------------------------------------
                # then action A
                # --------------------------------------------

                match = re.match(
                    r"\s*then\s+action\s+"
                    r"([A-Za-z_]\w*)"
                    r"\b",
                    tail,
                )

                if match:

                    add_edge(
                        workflow,
                        node_name,
                        match.group(1),
                    )

                    break

                # --------------------------------------------
                # then fork F / then join J
                # --------------------------------------------

                match = re.match(
                    r"\s*then\s+"
                    r"(?:fork|join)\s+"
                    r"([A-Za-z_]\w*)"
                    r"\s*;",
                    tail,
                )

                if match:

                    add_edge(
                        workflow,
                        node_name,
                        match.group(1),
                    )

                    break

                # --------------------------------------------
                # then done;
                # --------------------------------------------

                match = re.match(
                    r"\s*then\s+done\s*;",
                    tail,
                )

                if match:

                    add_edge(
                        workflow,
                        node_name,
                        "done",
                    )

                    break

                # --------------------------------------------
                # then X;
                # --------------------------------------------

                match = re.match(
                    r"\s*then\s+"
                    r"([A-Za-z_]\w*)"
                    r"\s*;",
                    tail,
                )

                if match:

                    add_edge(
                        workflow,
                        node_name,
                        match.group(1),
                    )

                    break

    # ========================================================
    # Decision branches
    # ========================================================

    for decision_name in workflow["decisions"]:

        header = re.search(
            rf"\bfirst\s+"
            rf"{re.escape(decision_name)}"
            rf"\s*;",
            masked,
        )

        if not header:
            continue

        position = header.end()

        while position < len(masked):

            whitespace = re.match(
                r"\s*",
                masked[position:]
            )

            position += whitespace.end()

            # ------------------------------------------------
            # IF
            # ------------------------------------------------

            if re.match(
                r"\bif\b",
                masked[position:]
            ):

                semicolon = masked.find(
                    ";",
                    position
                )

                if semicolon == -1:
                    break

                statement = sysml_code[
                    position:
                    semicolon + 1
                ]

                branch_match = re.match(
                    r"\s*if\s+"
                    r"(.+?)"
                    r"\s+then\s+"
                    r"([A-Za-z_]\w*)"
                    r"\s*;",
                    statement,
                    re.DOTALL,
                )

                if not branch_match:
                    break

                condition_text = (
                    branch_match
                    .group(1)
                    .strip()
                )

                target = (
                    branch_match
                    .group(2)
                )

                condition_object = (
                    parse_condition(
                        condition_text
                    )
                )

                workflow[
                    "decisions"
                ][
                    decision_name
                ][
                    "branches"
                ].append({
                    "kind": "if",
                    "condition": condition_object,
                    "target": target,
                })

                add_edge(
                    workflow,
                    decision_name,
                    target,
                    edge_type="decision",
                    condition=condition_text,
                )

                position = semicolon + 1
                continue

            # ------------------------------------------------
            # ELSE
            # ------------------------------------------------

            if re.match(
                r"\belse\b",
                masked[position:]
            ):

                semicolon = masked.find(
                    ";",
                    position
                )

                if semicolon == -1:
                    break

                statement = sysml_code[
                    position:
                    semicolon + 1
                ]

                branch_match = re.match(
                    r"\s*else\s+"
                    r"([A-Za-z_]\w*)"
                    r"\s*;",
                    statement,
                    re.DOTALL,
                )

                if not branch_match:
                    break

                target = (
                    branch_match
                    .group(1)
                )

                workflow[
                    "decisions"
                ][
                    decision_name
                ][
                    "branches"
                ].append({
                    "kind": "else",
                    "condition": None,
                    "target": target,
                })

                add_edge(
                    workflow,
                    decision_name,
                    target,
                    edge_type="decision",
                    condition="else",
                )

                position = semicolon + 1
                continue

            break

    return workflow
