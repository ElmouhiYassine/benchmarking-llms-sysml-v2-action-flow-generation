from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager

sysml_code = """
package Test {
    action def Process {
        first start;
        then done;
    }
}
"""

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
kc.wait_for_ready(timeout=30)

msg_id = kc.execute(sysml_code)

while True:
    msg = kc.get_iopub_msg(timeout=30)

    if msg["parent_header"].get("msg_id") != msg_id:
        continue

    print("TYPE:", msg["msg_type"])
    print("CONTENT:", msg["content"])
    print()

    if (
        msg["msg_type"] == "status"
        and msg["content"].get("execution_state") == "idle"
    ):
        break

kc.stop_channels()
km.shutdown_kernel(now=True)