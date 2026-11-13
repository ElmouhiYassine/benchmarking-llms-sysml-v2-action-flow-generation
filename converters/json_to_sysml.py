import re


def sanitize_identifier(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"[^a-zA-Z0-9_]", "_", name)
    name = re.sub(r"_+", "_", name)
    name = name.strip("_")

    if not name:
        name = "unnamed"

    if name[0].isdigit():
        name = f"n_{name}"

    return name


def json_to_sysml(workflow: dict) -> str:
    package_name = sanitize_identifier(workflow["package"])

    lines = []
    lines.append(f"package {package_name} {{")

    for node in workflow["nodes"]:
        node_id = sanitize_identifier(node["id"])
        node_type = node["type"]

        if node_type == "action":
            lines.append(f"    action {node_id};")
        elif node_type == "decision":
            lines.append(f"    decision {node_id};")
        elif node_type == "fork":
            lines.append(f"    fork {node_id};")
        elif node_type == "join":
            lines.append(f"    join {node_id};")

    lines.append("")

    for edge in workflow["edges"]:
        source = sanitize_identifier(edge["from"])
        target = sanitize_identifier(edge["to"])

        if source == "start":
            source = "start"

        if target == "end":
            target = "done"

        lines.append(f"    first {source} then {target};")

    lines.append("}")

    return "\n".join(lines)