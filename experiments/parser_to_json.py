import re
from typing import Dict, Any


# ============================================================
# Helpers
# ============================================================

def _mask_strings_and_comments(code: str) -> str:
    """
    Replace strings and comments with spaces while preserving character
    positions. This prevents keywords inside descriptions from being parsed.
    """
    chars = list(code)
    i = 0

    while i < len(chars):

        # // line comment
        if i + 1 < len(chars) and chars[i] == "/" and chars[i + 1] == "/":
            while i < len(chars) and chars[i] != "\n":
                chars[i] = " "
                i += 1
            continue

        # /* block comment */
        if i + 1 < len(chars) and chars[i] == "/" and chars[i + 1] == "*":
            chars[i] = " "
            chars[i + 1] = " "
            i += 2

            while i + 1 < len(chars):
                if chars[i] == "*" and chars[i + 1] == "/":
                    chars[i] = " "
                    chars[i + 1] = " "
                    i += 2
                    break

                if chars[i] != "\n":
                    chars[i] = " "

                i += 1

            continue

        # String literal
        if chars[i] == '"':
            chars[i] = " "
            i += 1

            while i < len(chars):

                if chars[i] == "\\" and i + 1 < len(chars):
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


def _find_matching_brace(masked_code: str, opening_brace: int) -> int:
    depth = 0

    for i in range(opening_brace, len(masked_code)):

        if masked_code[i] == "{":
            depth += 1

        elif masked_code[i] == "}":
            depth -= 1

            if depth == 0:
                return i

    raise ValueError("Unmatched '{' in SysML code.")


# ============================================================
# Condition parser
# ============================================================

def parse_condition(condition: str) -> Dict[str, Any]:
    """
    Convert simple workflow guards into a normalized representation.

    Supported examples:
        check.result
        check.result == true
        check.result == false
        router.type == "audio"
        router.type != "audio"
    """

    condition = condition.strip()

    # producer.output == value
    match = re.fullmatch(
        r"([A-Za-z_]\w*)\.([A-Za-z_]\w*)"
        r"\s*(==|!=)\s*(.+)",
        condition,
        re.DOTALL,
    )

    if match:
        producer, output, operator, raw_value = match.groups()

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

    # Bare Boolean output:
    # condition1.result
    match = re.fullmatch(
        r"([A-Za-z_]\w*)\.([A-Za-z_]\w*)",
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

    # Keep unsupported expressions rather than losing them
    return {
        "raw": condition,
        "producer": None,
        "output": None,
        "operator": None,
        "value": None,
        "value_type": "Unknown",
    }


# ============================================================
# Main workflow extractor
# ============================================================

def parse_sysml_workflow(sysml_code: str) -> Dict[str, Any]:

    masked = _mask_strings_and_comments(sysml_code)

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
        r"\bpackage\s+([A-Za-z_]\w*)\s*\{",
        masked,
    )

    if match:
        workflow["package"] = match.group(1)

    # ========================================================
    # Main action definition
    # ========================================================

    match = re.search(
        r"\baction\s+def\s+([A-Za-z_]\w*)\s*\{",
        masked,
    )

    if match:
        workflow["action_def"] = match.group(1)

    # ========================================================
    # Agent definitions
    # ========================================================

    for match in re.finditer(
        r"\bpart\s+def\s+([A-Za-z_]\w*)"
        r"\s+specializes\s+([A-Za-z_]\w*)\s*\{",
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

    # Supports both:
    #
    # part projectManager : ProjectManager;
    #
    # and SAP-SAM:
    #
    # projectManager : ProjectManager;

    for match in re.finditer(
        r"(?m)^\s*(?:part\s+)?"
        r"([A-Za-z_]\w*)\s*:\s*"
        r"([A-Za-z_]\w*)\s*;",
        masked,
    ):

        instance_name, agent_type = match.groups()

        if agent_type in agent_types:

            for agent in workflow["agents"]:

                if (
                    agent["type"] == agent_type
                    and agent["instance"] is None
                ):
                    agent["instance"] = instance_name
                    break

    # ========================================================
    # Actions
    # ========================================================

    # Supports:
    #
    # action myAction : Step {
    #
    # action condition1 : decisionStep {
    #
    # action SomeSAPAction {

    action_pattern = re.compile(
        r"\baction\s+"
        r"(?!def\b)"
        r"([A-Za-z_]\w*)"
        r"\s*(?::\s*([A-Za-z_]\w*))?"
        r"\s*\{"
    )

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

        opening_brace = masked.find(
            "{",
            match.start(),
            match.end(),
        )

        closing_brace = _find_matching_brace(
            masked,
            opening_brace,
        )

        body = sysml_code[
            opening_brace + 1:
            closing_brace
        ]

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

        description = ""

        if description_match:
            description = description_match.group(1)

        # ----------------------------------------------------
        # Agent
        # ----------------------------------------------------

        agent_match = re.search(
            r"(?:(?:::>|:>>)\s*)?"
            r"agent\s*=\s*"
            r"([A-Za-z_]\w*)\s*;",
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

        workflow["actions"][action_name] = {
            "name": action_name,
            "type": action_type or "action",
            "description": description,
            "agent": agent,
            "outputs": outputs,
        }

        search_position = closing_brace + 1

    # ========================================================
    # Decisions
    # ========================================================

    for match in re.finditer(
        r"\bdecide\s+([A-Za-z_]\w*)\s*;",
        masked,
    ):

        decision_name = match.group(1)

        workflow["decisions"][decision_name] = {
            "name": decision_name,
            "branches": [],
        }

    # ========================================================
    # Forks
    # ========================================================

    workflow["forks"] = [
        match.group(1)
        for match in re.finditer(
            r"\bfork\s+([A-Za-z_]\w*)\s*;",
            masked,
        )
    ]

    # ========================================================
    # Joins
    # ========================================================

    workflow["joins"] = [
        match.group(1)
        for match in re.finditer(
            r"\bjoin\s+([A-Za-z_]\w*)\s*;",
            masked,
        )
    ]

    # ========================================================
    # Normal control-flow edges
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

        workflow["edges"].append({
            "source": source,
            "target": target,
            "type": "control",
        })

        if target == "done":

            workflow["terminations"].append({
                "source": source,
                "target": "done",
            })

    # ========================================================
    # Decision branches
    # ========================================================

    for decision_name in workflow["decisions"]:

        # Locate:
        #
        # first decisionName;

        header_pattern = re.compile(
            rf"\bfirst\s+{re.escape(decision_name)}\s*;"
        )

        header = header_pattern.search(masked)

        if not header:
            continue

        position = header.end()

        # Read statements immediately following the decision
        while position < len(masked):

            # Skip whitespace
            whitespace = re.match(
                r"\s*",
                masked[position:],
            )

            position += whitespace.end()

            # ----------------------------------------------
            # IF branch
            # ----------------------------------------------

            if masked.startswith("if", position):

                semicolon = masked.find(";", position)

                if semicolon == -1:
                    break

                statement = sysml_code[
                    position:semicolon + 1
                ]

                match = re.match(
                    r"\s*if\s+(.+?)\s+then\s+"
                    r"([A-Za-z_]\w*)\s*;",
                    statement,
                    re.DOTALL,
                )

                if not match:
                    break

                condition_text = match.group(1).strip()
                target = match.group(2)

                branch = {
                    "kind": "if",
                    "condition": parse_condition(
                        condition_text
                    ),
                    "target": target,
                }

                workflow["decisions"][
                    decision_name
                ]["branches"].append(branch)

                workflow["edges"].append({
                    "source": decision_name,
                    "target": target,
                    "type": "decision",
                    "condition": condition_text,
                })

                position = semicolon + 1
                continue

            # ----------------------------------------------
            # ELSE branch
            # ----------------------------------------------

            if masked.startswith("else", position):

                semicolon = masked.find(";", position)

                if semicolon == -1:
                    break

                statement = sysml_code[
                    position:semicolon + 1
                ]

                match = re.match(
                    r"\s*else\s+"
                    r"([A-Za-z_]\w*)\s*;",
                    statement,
                )

                if not match:
                    break

                target = match.group(1)

                branch = {
                    "kind": "else",
                    "condition": None,
                    "target": target,
                }

                workflow["decisions"][
                    decision_name
                ]["branches"].append(branch)

                workflow["edges"].append({
                    "source": decision_name,
                    "target": target,
                    "type": "decision",
                    "condition": "else",
                })

                position = semicolon + 1
                continue

            # No more branches for this decision
            break

    return workflow


import json
sysml_code ="""
private import MOSAICO::*;
private import ScalarValues::*;

package DocumentPublicationWorkflow {

    action def ProcessDocumentPublication {

        action receiveDocumentRequest : Step {
            ::> description = "Receive a request to process and publish a document.";
        }

        action validateDocument : Step {
            ::> description = "Validate whether the received document is suitable for processing.";
            out documentValid : Boolean;
        }

        action prepareValidationFailure : Step {
            ::> description = "Prepare a response indicating that the document could not be processed.";
        }

        action extractDocumentText : Step {
            ::> description = "Extract the textual content from the document.";
        }

        action extractDocumentMetadata : Step {
            ::> description = "Extract metadata such as title and author information from the document.";
        }

        action analyzeDocumentStructure : Step {
            ::> description = "Analyze the structural organization of the document.";
        }

        action generateContent : Step {
            ::> description = "Generate structured content using the extracted document information.";
        }

        action determinePublicationType : Step {
            ::> description = "Determine the requested publication destination.";
            out publicationType : String;
        }

        action prepareWebContent : Step {
            ::> description = "Prepare the generated content for publication on the website.";
        }

        action reviewWebContent : Step {
            ::> description = "Review the prepared web content before publication.";
            out approved : Boolean;
        }

        action publishToWebsite : Step {
            ::> description = "Publish the approved content to the website.";
        }

        action prepareRejectionMessage : Step {
            ::> description = "Prepare a response indicating that the web content was rejected.";
        }

        action prepareEmailContent : Step {
            ::> description = "Prepare the generated content for email delivery.";
        }

        action sendEmailToRequester : Step {
            ::> description = "Send the generated content to the requester by email.";
        }

        action archiveEmailContent : Step {
            ::> description = "Archive the generated email content.";
        }

        action prepareUnsupportedPublicationMessage : Step {
            ::> description = "Prepare a response indicating that the requested publication type is not supported.";
        }


        decide documentValidationDecision;
        decide publicationTypeDecision;
        decide webApprovalDecision;

        fork extractionFork;
        fork emailDeliveryFork;

        join extractionJoin;
        join emailDeliveryJoin;
        join joinEnd;


        first start then receiveDocumentRequest;
        first receiveDocumentRequest then validateDocument;
        first validateDocument then documentValidationDecision;

        first documentValidationDecision;
            if validateDocument.documentValid == true then extractionFork;
            else prepareValidationFailure;

        first prepareValidationFailure then joinEnd;


        first extractionFork then extractDocumentText;
        first extractionFork then extractDocumentMetadata;
        first extractionFork then analyzeDocumentStructure;

        first extractDocumentText then extractionJoin;
        first extractDocumentMetadata then extractionJoin;
        first analyzeDocumentStructure then extractionJoin;

        first extractionJoin then generateContent;
        first generateContent then determinePublicationType;
        first determinePublicationType then publicationTypeDecision;

        first publicationTypeDecision;
            if determinePublicationType.publicationType == "web" then prepareWebContent;
            if determinePublicationType.publicationType == "email" then prepareEmailContent;
            else prepareUnsupportedPublicationMessage;


        first prepareWebContent then reviewWebContent;
        first reviewWebContent then webApprovalDecision;

        first webApprovalDecision;
            if reviewWebContent.approved == true then publishToWebsite;
            else prepareRejectionMessage;

        first publishToWebsite then joinEnd;
        first prepareRejectionMessage then joinEnd;


        first prepareEmailContent then emailDeliveryFork;

        first emailDeliveryFork then sendEmailToRequester;
        first emailDeliveryFork then archiveEmailContent;

        first sendEmailToRequester then emailDeliveryJoin;
        first archiveEmailContent then emailDeliveryJoin;

        first emailDeliveryJoin then joinEnd;


        first prepareUnsupportedPublicationMessage then joinEnd;

        first joinEnd then done;
    }
}
"""

parsed = parse_sysml_workflow(sysml_code)

print(
    json.dumps(
        parsed,
        indent=2,
        ensure_ascii=False,
    )
)