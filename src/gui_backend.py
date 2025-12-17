from pathlib import Path
import tempfile

from src.interpreter import run_program


def run_binary_bytes(binary_bytes: bytes, mem_size: int = 1 << 16, regs_count: int = 32):
    """
    Helper for GUI: run already-assembled binary bytes and return interpreter state.

    Variant #20:
    - command memory and data memory are separated inside the interpreter
    - data memory size is mem_size
    - accumulator is exposed as state["acc"] and also mirrored as state["regs"][0]
    """
    with tempfile.NamedTemporaryFile(prefix="uvm_", suffix=".bin", delete=False) as tf:
        tf.write(binary_bytes)
        tmp_path = Path(tf.name)

    try:
        state = run_program(
            str(tmp_path),
            mem_size=mem_size,
            regs_count=regs_count,
            dump_csv=None,
            dump_range=None,
        )
        return state
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass
