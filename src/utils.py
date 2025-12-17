# utils.py (variant-agnostic, but compatible with Variant #20 5-byte instructions)

def mask(n: int) -> int:

    if n <= 0:
        return 0
    return (1 << n) - 1


def pack_fields(pairs, total_bits: int | None = None) -> int:

    val = 0
    for (v, start, width) in pairs:
        if width < 0 or start < 0:
            raise ValueError("start/width must be non-negative")
        val |= (int(v) & mask(width)) << int(start)

    if total_bits is not None:
        val &= mask(int(total_bits))

    return val


def unpack_field(cmd: int, start: int, width: int) -> int:

    return (int(cmd) >> int(start)) & mask(int(width))


def int_to_bytes(value: int, nbytes: int, byteorder: str = "little") -> bytes:

    if nbytes <= 0:
        raise ValueError("nbytes must be positive")
    return int(value).to_bytes(nbytes, byteorder, signed=False)


def bytes_to_int(data: bytes, byteorder: str = "little") -> int:

    return int.from_bytes(data, byteorder, signed=False)
