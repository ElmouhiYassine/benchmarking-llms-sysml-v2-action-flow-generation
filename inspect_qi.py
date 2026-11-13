import json
from pathlib import Path

from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager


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



def check_sysml(sysml_code):
    msg_id = kc.execute(sysml_code)

    outputs = []
    jupyter_errors = []

    while True:
        msg = kc.get_iopub_msg(timeout=60)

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

    parser_output = "\n".join(outputs + jupyter_errors).strip()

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

    valid = len(error_lines) == 0 and len(jupyter_errors) == 0

    return {
        "valid": valid,
        "errors": error_lines,
        "warnings": warning_lines,
        "output": parser_output
    }

MOSAICO_PATH = Path("library/MOSAICO.sysml")

with open(MOSAICO_PATH, "r", encoding="utf-8") as f:
    mosaico_code = f.read()

msg_id = kc.execute(mosaico_code)

while True:
    msg = kc.get_iopub_msg(timeout=60)

    if msg["parent_header"].get("msg_id") != msg_id:
        continue

    if msg["msg_type"] == "stream":
        print(msg["content"].get("text", ""))

    elif msg["msg_type"] in ("display_data", "execute_result"):
        data = msg["content"].get("data", {})
        if "text/plain" in data:
            print(data["text/plain"])

    elif msg["msg_type"] == "error":
        print(msg["content"])

    elif (
        msg["msg_type"] == "status"
        and msg["content"].get("execution_state") == "idle"
    ):
        break
folder = Path("quality instances")

try:
    for json_file in sorted(folder.glob("*.json")):

        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        print("=" * 100)
        print(f"FILE: {json_file.name}")
        print(f"ID: {data.get('id')}")
        print()

        print("USER PROMPT:")
        print(data.get("user_prompt", ""))
        print()

        print("SYSML v2:")
        sysml_code = data.get("sysml_code", "")
        print(sysml_code)
        print()

        result = check_sysml(sysml_code)

        if result["valid"]:
            print("✅ SYSML VALID")
        else:
            print("❌ SYSML INVALID")

        if result["errors"]:
            print("\nERRORS:")
            for error in result["errors"]:
                print(error)

        if result["warnings"]:
            print("\nWARNINGS:")
            for warning in result["warnings"]:
                print(warning)

        if result["output"]:
            print("\nFULL PARSER OUTPUT:")
            print(result["output"])

finally:
    kc.stop_channels()
    km.shutdown_kernel(now=True)