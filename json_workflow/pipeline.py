"""Stage-aware JSON response processing; no LLM or SysML postprocessing calls."""
from .converter import WorkflowConversionError, workflow_to_sysml
from .validator import WorkflowJSONParseError, WorkflowValidationError, parse_workflow, validate_workflow


def process_response(raw_response):
    artifact = {
        "generation_format": "json",
        "raw_response": raw_response,
        "parsed_workflow": None,
        "validated_workflow": None,
        "json_parse_status": "pending",
        "json_validation_status": "not_run",
        "conversion_status": "not_run",
        "errors": [],
    }
    try:
        parsed = parse_workflow(raw_response)
        artifact["parsed_workflow"] = parsed
        artifact["json_parse_status"] = "valid"
    except WorkflowJSONParseError as exc:
        artifact["json_parse_status"] = "invalid"
        artifact["errors"].append({"stage": "json_parsing", "message": str(exc)})
        return None, artifact
    try:
        validated = validate_workflow(parsed)
        artifact["validated_workflow"] = validated
        artifact["json_validation_status"] = "valid"
    except WorkflowValidationError as exc:
        artifact["json_validation_status"] = "invalid"
        artifact["errors"].append({"stage": "json_validation", "message": str(exc)})
        return None, artifact
    try:
        sysml = workflow_to_sysml(validated)
        artifact["conversion_status"] = "converted"
        artifact["generated_sysml"] = sysml
        # Authoritative parser results live in the unchanged evaluation DB, not generation.
        artifact["sysml_parser_results"] = "evaluations/syntactic_validity__<version-id>.csv"
        return sysml, artifact
    except WorkflowConversionError as exc:
        artifact["conversion_status"] = "error"
        artifact["errors"].append({"stage": "sysml_conversion", "message": str(exc)})
        return None, artifact
