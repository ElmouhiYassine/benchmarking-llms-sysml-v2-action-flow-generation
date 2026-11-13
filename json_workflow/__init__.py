"""Standalone JSON workflow representation and deterministic SysML v2 converter.

Public API (contract :data:`VERSION`, see :mod:`json_workflow.schema` for the document shape
and :mod:`json_workflow.validator` / :mod:`json_workflow.converter` for the rules):

* :func:`parse_workflow(text) -> dict` - strict JSON parsing (:class:`WorkflowJSONParseError`).
* :func:`validate_workflow(data) -> dict` - contract validation (:class:`WorkflowValidationError`).
* :func:`workflow_to_sysml(data) -> str` - validates, then converts (:class:`WorkflowConversionError`).

All errors derive from :class:`WorkflowError`. The package has no third-party dependencies.
"""
from .converter import WorkflowConversionError, workflow_to_sysml
from .schema import JSON_SCHEMA, VERSION
from .validator import (
    RESERVED_NAMES, NameMap, WorkflowError, WorkflowJSONParseError, WorkflowValidationError,
    assign_names, normalize_name, parse_workflow, validate_workflow,
)

__all__ = [
    "JSON_SCHEMA", "VERSION", "RESERVED_NAMES", "NameMap", "WorkflowError", "WorkflowJSONParseError",
    "WorkflowValidationError", "WorkflowConversionError", "assign_names", "normalize_name",
    "parse_workflow", "validate_workflow", "workflow_to_sysml",
]
