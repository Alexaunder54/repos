#!/usr/bin/env python3

import argparse
import csv
import math
from pathlib import Path


OP_LOAD_CONST = 5
OP_READ_MEM   = 7
OP_WRITE_MEM  = 14
OP_SQRT       = 9


def _check_addr(addr: int, mem_size: int, what: str = "memory access"):
    if addr < 0 or addr >= mem_size:
        raise IndexError(f"{what}: address {addr} out of bounds (0..{mem_size-1})")


def _decode_5bytes(code: bytes, pc: int):
    """
    Decode 5-byte instruction from code[pc:pc+5] using the same packing as assembler:
      val = opcode | (B << 4)  (little-endian, 5 bytes)
      opcode = val & 0xF
      B = (val >> 4) & 0xFFFFFFFF
    Returns (opcode, B, new_pc)
    """
    if pc + 5 > len(code):
        raise ValueError("Truncated 5-byte instruction at end of code")
    chunk = code[pc:pc + 5]
    val = int.from_bytes(chunk, "little")
    opcode = val & 0xF
    B = (val >> 4) & 0xFFFFFFFF
    return opcode, B, pc + 5


def run_binary_bytes(code_bytes: bytes, mem_size: int = 1 << 16, regs_count: int = 32):
    """
    Run program from raw bytes.
    - code_bytes lives in command memory
    - data memory is a separate array of mem_size words (ints)
    - ACC is the only real register

    NOTE: for compatibility with GUI that expects "regs", we expose regs[0] = ACC
          and the rest regs are zeros (size = regs_count).
    """
    code = bytes(code_bytes)
    data_mem = [0] * mem_size

    acc = 0
    pc = 0  # byte index in code memory

    # Compatibility surface for UI/tools expecting "regs"
    regs = [0] * max(1, int(regs_count))

    while pc < len(code):
        first = code[pc]
        opcode = first & 0xF  # bits 0..3

        if opcode == OP_READ_MEM:
            # 1-byte instruction
            pc += 1
            addr = int(acc)
            _check_addr(addr, mem_size, "READ_MEM")
            acc = int(data_mem[addr])

        elif opcode == OP_LOAD_CONST:
            opcode2, B, pc = _decode_5bytes(code, pc)
            if opcode2 != OP_LOAD_CONST:
                raise ValueError(f"Decode mismatch for LOAD_CONST, got opcode={opcode2}")
            # B is 32-bit unsigned, keep as Python int (can be used for addresses too)
            acc = int(B)

        elif opcode == OP_WRITE_MEM:
            opcode2, B, pc = _decode_5bytes(code, pc)
            if opcode2 != OP_WRITE_MEM:
                raise ValueError(f"Decode mismatch for WRITE_MEM, got opcode={opcode2}")
            addr = int(B)
            _check_addr(addr, mem_size, "WRITE_MEM")
            data_mem[addr] = int(acc)

        elif opcode == OP_SQRT:
            opcode2, B, pc = _decode_5bytes(code, pc)
            if opcode2 != OP_SQRT:
                raise ValueError(f"Decode mismatch for SQRT, got opcode={opcode2}")

            src_addr = int(B)
            _check_addr(src_addr, mem_size, "SQRT operand")

            dst_addr = int(acc)
            _check_addr(dst_addr, mem_size, "SQRT result")

            x = int(data_mem[src_addr])
            if x < 0:
                raise ValueError(f"SQRT on negative value: MEM[{src_addr}]={x}")
            data_mem[dst_addr] = int(math.isqrt(x))

        else:
            raise ValueError(f"Unknown opcode A={opcode} at pc={pc}")

        # update compatibility regs
        regs[0] = int(acc)

    return {
        "acc": int(acc),
        "regs": regs,        # regs[0] mirrors ACC
        "mem": data_mem,     # data memory only
        "pc": pc,
        "code_len": len(code),
    }


def _dump_csv(mem: list[int], dump_path: str, dump_range: tuple[int, int]):
    start, end = dump_range
    if start < 0 or end < 0 or start > end:
        raise ValueError("Invalid dump range")
    if end >= len(mem):
        raise IndexError("Dump range out of bounds")

    out_p = Path(dump_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    with open(out_p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["address", "value"])
        for addr in range(start, end + 1):
            w.writerow([addr, mem[addr]])


def parse_range(s: str):
    # format "start-end"
    if "-" not in s:
        raise argparse.ArgumentTypeError("Range must be start-end")
    a, b = s.split("-", 1)
    return (int(a), int(b))


def run_program(
    bin_path: str,
    mem_size: int = 1 << 16,
    regs_count: int = 32,
    dump_csv: str | None = None,
    dump_range: tuple[int, int] | None = None,
    # Backward-compat alias (some callers might still pass dump_xml):
    dump_xml: str | None = None,
):
    p = Path(bin_path)
    if not p.exists():
        raise FileNotFoundError(bin_path)

    code_bytes = p.read_bytes()
    state = run_binary_bytes(code_bytes, mem_size=mem_size, regs_count=regs_count)

    # Support either dump_csv or dump_xml argument name (but output is CSV format in variant 20)
    out_dump = dump_csv if dump_csv is not None else dump_xml

    if out_dump is not None and dump_range is not None:
        _dump_csv(state["mem"], out_dump, dump_range)

    return state


def main():
    parser = argparse.ArgumentParser(description="Interpreter for UVM Variant #20")
    parser.add_argument("binary", help="Path to binary program")
    parser.add_argument("dump_csv", help="Path to CSV dump file")
    parser.add_argument("range", help="Memory dump range start-end (e.g. 100-220)")
    parser.add_argument("--mem-size", type=int, default=1 << 16, help="Data memory size (words)")
    parser.add_argument("--regs", type=int, default=32, help="Compatibility regs count (ACC is regs[0])")
    args = parser.parse_args()

    dump_range = parse_range(args.range)
    run_program(
        args.binary,
        mem_size=args.mem_size,
        regs_count=args.regs,
        dump_csv=args.dump_csv,
        dump_range=dump_range,
    )
    print("Program executed. Dump written to", args.dump_csv)


if __name__ == "__main__":
    main()
