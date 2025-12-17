import argparse
from pathlib import Path


OP_LOAD_CONST = 5
OP_READ_MEM   = 7
OP_WRITE_MEM  = 14
OP_SQRT       = 9


def _pack_a_b(opcode: int, b_value: int) -> bytes:
    """
    Pack opcode (4 bits) + B (32 bits) into 5 bytes (little-endian):
      val = opcode | (B << 4)
      bytes = val.to_bytes(5, 'little')
    """
    if not (0 <= opcode <= 0xF):
        raise ValueError(f"Opcode out of 4-bit range: {opcode}")

    # B occupies bits 4..35 => 32-bit unsigned value
    if not (0 <= b_value <= 0xFFFFFFFF):
        raise ValueError(f"B out of 32-bit range: {b_value}")

    val = (opcode & 0xF) | (int(b_value) << 4)
    return val.to_bytes(5, "little")


def encode_instr(ir: dict) -> bytes:
    cmd = ir["cmd"]

    if cmd == "LOAD_CONST":
        # LOAD_CONST <const>
        b_const = int(ir["B"])
        return _pack_a_b(OP_LOAD_CONST, b_const)

    if cmd == "READ_MEM":
        # READ_MEM (no args) => 1 byte, low nibble is opcode (0x07)
        return bytes([OP_READ_MEM & 0xF])

    if cmd == "WRITE_MEM":
        # WRITE_MEM <addr>
        b_addr = int(ir["B"])
        return _pack_a_b(OP_WRITE_MEM, b_addr)

    if cmd == "SQRT":
        # SQRT <addr>
        b_addr = int(ir["B"])
        return _pack_a_b(OP_SQRT, b_addr)

    raise ValueError(f"Unknown IR command: {cmd}")


def parse_text_program(path: str):
    """
    Variant #20 requires an 'algebraic' / high-level-like syntax.
    We support a simple readable form:

      LOAD_CONST 306
      READ_MEM
      WRITE_MEM 453
      SQRT 909

    Aliases also accepted:
      LOAD 306        -> LOAD_CONST 306
      READ            -> READ_MEM
      STORE 453       -> WRITE_MEM 453

    Comments:
      - Lines starting with '#' are ignored
      - Inline comments after '#' are removed
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(path)

    lines = p.read_text(encoding="utf-8").splitlines()
    out = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        # strip inline comments
        if "#" in line:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue

        # allow comma separation as well
        # e.g. "LOAD_CONST,306" or "WRITE_MEM,453"
        line = line.replace(",", " ")
        parts = [x for x in line.split() if x]
        if not parts:
            continue

        out.append(parts)

    return out


def to_ir(text_rows):
    """
    Convert tokenized rows to IR list (list of dicts).
    """
    ir = []
    for idx, row in enumerate(text_rows, start=1):
        cmd = row[0].upper()

        # aliases
        if cmd == "LOAD":
            cmd = "LOAD_CONST"
        elif cmd == "READ":
            cmd = "READ_MEM"
        elif cmd == "STORE":
            cmd = "WRITE_MEM"

        def need_args(n: int):
            if len(row) != n:
                raise ValueError(f"{cmd} expects {n-1} args, got {len(row)-1} at line {idx}: {row}")

        if cmd == "LOAD_CONST":
            need_args(2)
            B = int(row[1])
            ir.append({"cmd": "LOAD_CONST", "B": B})

        elif cmd == "READ_MEM":
            need_args(1)
            ir.append({"cmd": "READ_MEM"})

        elif cmd == "WRITE_MEM":
            need_args(2)
            B = int(row[1])  # address
            ir.append({"cmd": "WRITE_MEM", "B": B})

        elif cmd == "SQRT":
            need_args(2)
            B = int(row[1])  # address
            ir.append({"cmd": "SQRT", "B": B})

        else:
            raise ValueError(f"Unknown command '{row[0]}' at line {idx}: {row}")

    return ir


def assemble(ir_list):
    binary = bytearray()
    for instr in ir_list:
        binary.extend(encode_instr(instr))
    return binary


def fmt_bytes_hex(b: bytes):
    return ", ".join(f"0x{x:02X}" for x in b)


def main():
    parser = argparse.ArgumentParser(description="Assembler for UVM Variant #20 (TEXT -> BIN)")
    parser.add_argument("input", help="Path to input text program")
    parser.add_argument("output", help="Path to binary output")
    parser.add_argument("--test", action="store_true", help="Test mode: print IR and bytes")
    args = parser.parse_args()

    rows = parse_text_program(args.input)
    ir = to_ir(rows)

    if args.test:
        print("=== IR ===")
        for i, instr in enumerate(ir):
            print(f"{i:03}: {instr}")

    binary = assemble(ir)
    with open(args.output, "wb") as f:
        f.write(binary)

    print(f"Wrote binary '{args.output}' ({len(binary)} bytes).")

    if args.test:
        print("Bytes (hex):")
        print(fmt_bytes_hex(binary))


if __name__ == "__main__":
    main()
