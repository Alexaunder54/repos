import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from src.assembler import to_ir, assemble
from src.interpreter import run_program

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # tools -> src -> edu-vm
TESTS_DIR = PROJECT_ROOT / "tests"

MEM_SIZE = 65536
REGS = 32

# Expectations in comments
_BYTES_RE = re.compile(r"^\s*#\s*EXPECT\s+BYTES\s*:\s*(.+?)\s*$", re.IGNORECASE)
_MEM_RE = re.compile(r"^\s*#\s*EXPECT\s+MEM\[(\d+)\]\s*=\s*(-?\d+)\s*$", re.IGNORECASE)
_REG_RE = re.compile(r"^\s*#\s*EXPECT\s+REG\[(\d+)\]\s*=\s*(-?\d+)\s*$", re.IGNORECASE)
_ACC_RE = re.compile(r"^\s*#\s*EXPECT\s+ACC\s*=\s*(-?\d+)\s*$", re.IGNORECASE)


@dataclass
class Expectations:
    expected_bytes: Optional[bytes] = None
    expected_mem: List[Tuple[int, int]] = None
    expected_reg: List[Tuple[int, int]] = None
    expected_acc: Optional[int] = None

    def __post_init__(self):
        if self.expected_mem is None:
            self.expected_mem = []
        if self.expected_reg is None:
            self.expected_reg = []


def parse_expectations_and_rows(path: Path) -> Tuple[Expectations, List[List[str]]]:
    """
    Variant 20:
      - Program format: TEXT (algebraic), one instruction per line:
          LOAD_CONST 123
          WRITE_MEM 100
          READ_MEM
          SQRT 909
      - Comments start with '#'
      - We also tolerate commas: LOAD_CONST,123
      - Expectations are parsed from comment lines:
          # EXPECT BYTES: 25 13 00 00 00
          # EXPECT MEM[100] = 123
          # EXPECT ACC = 123
          # EXPECT REG[0] = 123   (compat)
    """
    exp = Expectations()
    rows: List[List[str]] = []

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            raw = line.rstrip("\n")
            stripped = raw.strip()
            if not stripped:
                continue

            # Expectation/comment line
            if stripped.startswith("#"):
                m = _BYTES_RE.match(raw)
                if m:
                    hex_part = m.group(1).replace(" ", "").replace("_", "")
                    exp.expected_bytes = bytes.fromhex(hex_part)
                    continue

                m = _MEM_RE.match(raw)
                if m:
                    exp.expected_mem.append((int(m.group(1)), int(m.group(2))))
                    continue

                m = _REG_RE.match(raw)
                if m:
                    exp.expected_reg.append((int(m.group(1)), int(m.group(2))))
                    continue

                m = _ACC_RE.match(raw)
                if m:
                    exp.expected_acc = int(m.group(1))
                    continue

                continue  # other comments ignored

            # Non-comment: allow inline comments " ... # ..."
            if "#" in raw:
                raw = raw.split("#", 1)[0].strip()
                if not raw:
                    continue

            # Accept both spaces and commas as separators
            raw = raw.replace(",", " ")
            parts = [p.strip() for p in raw.split() if p.strip()]
            if parts:
                rows.append(parts)

    return exp, rows


def assert_expected_bytes(binary: bytes, expected: bytes):
    if binary != expected:
        raise AssertionError(
            "Machine code mismatch.\n"
            f"Expected: {expected.hex(' ')}\n"
            f"Actual:   {binary.hex(' ')}"
        )


def get_acc_from_state(state: dict) -> Optional[int]:
    """
    Variant 20 is ACC-based.
    Prefer explicit 'acc' field, else use regs[0] as compatibility fallback.
    """
    if "acc" in state:
        return state["acc"]
    regs = state.get("regs", [])
    if regs:
        return regs[0]
    return None


def assert_expected_state(state: dict, exp: Expectations):
    mem = state.get("mem", [])
    regs = state.get("regs", [])

    for addr, val in exp.expected_mem:
        if addr < 0 or addr >= len(mem):
            raise AssertionError(f"MEM[{addr}] out of range (mem size={len(mem)})")
        if mem[addr] != val:
            raise AssertionError(f"MEM[{addr}] mismatch: expected {val}, got {mem[addr]}")

    for idx, val in exp.expected_reg:
        if idx < 0 or idx >= len(regs):
            raise AssertionError(f"REG[{idx}] out of range (regs={len(regs)})")
        if regs[idx] != val:
            raise AssertionError(f"REG[{idx}] mismatch: expected {val}, got {regs[idx]}")

    if exp.expected_acc is not None:
        acc = get_acc_from_state(state)
        if acc is None:
            raise AssertionError("ACC expectation provided, but ACC is not available in state")
        if acc != exp.expected_acc:
            raise AssertionError(f"ACC mismatch: expected {exp.expected_acc}, got {acc}")


def _run_program_compat(bin_path: str):
    """
    Interpreter API may differ between variants (dump_csv vs dump_xml).
    We try the most likely kwargs first and fall back.
    """
    # Common: just execute, no dump
    try:
        return run_program(
            bin_path,
            mem_size=MEM_SIZE,
            regs_count=REGS,
            dump_csv=None,
            dump_range=None,
        )
    except TypeError:
        # older signature from previous variant
        return run_program(
            bin_path,
            mem_size=MEM_SIZE,
            regs_count=REGS,
            dump_xml=None,
            dump_range=None,
        )


def run_test(path: Path):
    print(f"\n=== {path.name} ===")

    exp, rows = parse_expectations_and_rows(path)
    ir = to_ir(rows)
    binary = assemble(ir)

    # Encoding-only check: for Variant 20 instruction size can be 1 or 5 bytes.
    if exp.expected_bytes is not None:
        if len(binary) != len(exp.expected_bytes):
            raise AssertionError(
                f"EXPECT BYTES present, but program size is {len(binary)} bytes "
                f"(expected {len(exp.expected_bytes)}). "
                "For encoding tests, keep exactly ONE instruction."
            )
        assert_expected_bytes(binary, exp.expected_bytes)

        # If only encoding is requested and there are no runtime expectations -> done
        if not exp.expected_mem and not exp.expected_reg and exp.expected_acc is None:
            print("OK (encoding)")
            return None

    # Run interpreter
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(binary)
        bin_path = f.name

    state = _run_program_compat(bin_path)

    # Check expectations
    if exp.expected_mem or exp.expected_reg or exp.expected_acc is not None:
        assert_expected_state(state, exp)

    print("OK")
    return state


def main():
    # Variant 20: use .txt tests by default, but allow .csv too (if you keep some old tests)
    tests = sorted(list(TESTS_DIR.glob("*.txt")) + list(TESTS_DIR.glob("*.csv")))
    if not tests:
        print("No tests found in ./tests (expected *.txt)")
        return

    passed = 0
    failed = 0

    for t in tests:
        try:
            run_test(t)
            passed += 1
        except Exception as e:
            failed += 1
            print(f"FAILED: {t.name}")
            print(e)
            raise

    print(f"\nPassed: {passed}, Failed: {failed}")


if __name__ == "__main__":
    main()
