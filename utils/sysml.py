"""SysML kernel lifecycle, output collection, and validation helpers."""

import re
import time
from queue import Empty
from pathlib import Path

from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager


def load_mosaico_library(kc, mosaico_path):
    mosaico_path = Path(mosaico_path)

    with open(mosaico_path, "r", encoding="utf-8") as f:
        mosaico_code = f.read()

    outputs, jupyter_errors = execute_and_collect(
        kc,
        mosaico_code
    )

    parser_output = "\n".join(
        outputs + jupyter_errors
    ).strip()

    error_lines = [
        line.strip()
        for line in parser_output.splitlines()
        if line.strip().startswith("ERROR:")
    ]

    if error_lines or jupyter_errors:
        print("❌ Error while loading MOSAICO library")

        for error in error_lines:
            print(error)

        for error in jupyter_errors:
            print(error)

        raise RuntimeError(
            "MOSAICO.sysml could not be loaded."
        )

    print("✅ MOSAICO library loaded successfully")


def check_sysml(kc, sysml_model, *, timeout=60):
    outputs, jupyter_errors = execute_and_collect(
        kc,
        sysml_model,
        timeout=timeout,
    )

    parser_output = "\n".join(
        outputs + jupyter_errors
    ).strip()

    error_lines = [
        line.strip()
        for line in parser_output.splitlines()
        if line.strip().startswith("ERROR:")
    ]

    warning_lines = [
        line.strip()
        for line in parser_output.splitlines()
        if line.strip().startswith("WARNING:")
    ]

    valid = (
        len(error_lines) == 0
        and len(jupyter_errors) == 0
    )

    return {
        "valid": valid,
        "errors": error_lines,
        "warnings": warning_lines,
        "output": parser_output,
    }


def start_sysml_kernel():
    ksm = KernelSpecManager(
        kernel_dirs=[
            "/Users/y25elmou/miniconda3/share/jupyter/kernels"
        ]
    )

    km = KernelManager(
        kernel_name="sysml",
        kernel_spec_manager=ksm
    )

    km.start_kernel()

    kc = km.client()
    kc.start_channels()
    kc.wait_for_ready(timeout=60)

    return km, kc


def clean_sysml_output(output: str) -> str:
    output = output.strip()

    if output.startswith("```sysml"):
        output = output[len("```sysml"):].strip()
    elif output.startswith("```"):
        output = output[len("```"):].strip()

    if output.endswith("```"):
        output = output[:-3].strip()

    return output


REQUIRED_IMPORTS = [
    "private import MOSAICO::*;",
    "private import ScalarValues::*;",
]


def ensure_required_imports(sysml_code: str) -> str:
    code = sysml_code.strip()

    missing_imports = []

    if not re.search(
        r"(?m)^\s*private\s+import\s+MOSAICO::\*;\s*$",
        code
    ):
        missing_imports.append("private import MOSAICO::*;")

    if not re.search(
        r"(?m)^\s*private\s+import\s+ScalarValues::\*;\s*$",
        code
    ):
        missing_imports.append("private import ScalarValues::*;")

    if missing_imports:
        code = "\n".join(missing_imports) + "\n\n" + code

    return code


def execute_and_collect(kc, code, *, timeout=60):
    msg_id = kc.execute(code)
    deadline = time.monotonic() + timeout

    outputs = []
    jupyter_errors = []

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"SysML validation exceeded {timeout:g} seconds")
        try:
            msg = kc.get_iopub_msg(timeout=remaining)
        except Empty as exc:
            raise TimeoutError(f"SysML validation exceeded {timeout:g} seconds") from exc

        if msg["parent_header"].get("msg_id") != msg_id:
            continue

        msg_type = msg["msg_type"]
        content = msg["content"]

        if msg_type == "stream":
            text = content.get("text", "")
            if text:
                outputs.append(text)

        elif msg_type in ("display_data", "execute_result"):
            data = content.get("data", {})

            if "text/plain" in data:
                outputs.append(data["text/plain"])

        elif msg_type == "error":
            text = (
                f"{content.get('ename', '')}: "
                f"{content.get('evalue', '')}"
            )

            traceback = content.get("traceback", [])

            if traceback:
                text += "\n" + "\n".join(traceback)

            jupyter_errors.append(text)

        elif (
            msg_type == "status"
            and content.get("execution_state") == "idle"
        ):
            break

    return outputs, jupyter_errors
