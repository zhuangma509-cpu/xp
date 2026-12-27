"""Reconstruct an independent schedule for the public eight-port interface."""
import struct

from generate import require

BASE = (0, 512, 1024, 1536)


def expected_bus(x, y, bases=BASE, cut=0):
    # Matrices are in row-major order, packed buses have lane zero at LSB.
    words = struct.unpack(">2048H", x + y)

    def beat(cycle, matrix, offset, stride):
        idx = [offset + j * stride for j in range(8)]
        addr = sum((bases[matrix] + k) << (11 * j) for j, k in enumerate(idx))
        data = sum(words[matrix * 512 + k] << (16 * j) for j, k in enumerate(idx))
        return cycle, int(matrix == 3), addr, data

    for n in range(192):
        if cut and n + 2 > cut:
            return
        group, col = divmod(n, 32)
        matrix, half = [(0, 0), (1, 0), (1, 1), (0, 1), (2, 0), (2, 1)][group]
        if matrix != 2:
            yield beat(n + 2, matrix, half * 256 + col, 32)
        else:
            offset = col * 8 if half == 0 else 256 + 32 * (col % 8) + 8 * (col // 8)
            yield beat(n + 2, 2, offset, 1)
    last = 0
    for z in range(64):
        group, rem = divmod(z, 32)
        row, tile = divmod(rem, 4)
        ready = 210 + 2 * (group * 32 + tile * 8 + row)
        last = max(last + 1, ready)
        if cut and last > cut:
            return
        yield beat(last, 3, 8 * z, 1)


def check_trace(actual, x, y, bases=BASE, cut=0):
    target = list(expected_bus(x, y, bases, cut))
    require(len(actual) == len(target), f"expected {len(target)} bus beats, got {len(actual)}")
    for j, (got, want) in enumerate(zip(actual, target)):
        require(got == want, f"bus beat {j}: got {got}, expected {want}")
    if not cut:
        require((len(actual), actual[192][0], actual[-1][0]) == (256, 210, 350),
                "wrong full frame schedule")
