# SPDX-License-Identifier: GPL-3.0-or-later
"""Run four game.exe 1.14d DT1 cache and block-fixup helpers on synthetic state.

    uv run python dt1_cache_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_005fdf80 (ECX = name, ret 0): opens DT1 via FUN_00516e46(0, name,
  &handle, 0); returns 0 on open failure; else reads 0x114 bytes via
  FUN_00516f85, closes via FUN_00516e84, and returns 0x114 + tile_count * 0x60
  (with 32-bit arithmetic) from header offset +0x10c.
- FUN_00600710 (ESI = name, ret 0): walks the DT1 cache list at DAT_008adbb4
  (next at +0x10c) with an exact case-sensitive strcmp against node +0x00;
  returns matching node or 0.
- FUN_00600760 (stdcall name, ret 4): calls FUN_00600710 for real and returns
  *(node + 0x108) on hit or 0 on miss.
- FUN_0060a4c0 (stdcall tile, ret 4): aborts via FUN_00408090(0x3c9),
  FUN_00408a60(0x6cc837, caller), FUN_00681e09(-1) on null tile; else adds
  base = *(tile + 0x54) to each 0x14-byte block's +0x10 field for
  *(tile + 0x50) blocks without altering signed x (+0x00) or y (+0x02).

Hooked, not claimed: FUN_00516e46, FUN_00516f85, FUN_00516e84, FUN_00408090,
FUN_00408a60, FUN_00681e09. Their arguments are recorded and asserted. d2d is
not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("dt1_cache_helpers.py requires assertions; do not use python -O")

CACHE_HEAD = 0x8ADBB4
ASSERT_EMPTY_STR = 0x6CC837
CALL_LIMIT = 100000


class Fatal(Exception):
    """Raised by the hooked fatal-error exit so a null guard ends the call."""


def check_header_prefix_size(engine):
    """FUN_005fdf80: open fail -> 0; open ok -> read 0x114, close, return 0x114 + count * 0x60."""
    open_ok = [1]
    tile_count = [0]
    handle_val = [0x12345678]
    events = []

    def open_file(machine):
        handle_ptr = machine.arg(0)
        events.append((
            "open",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            machine.arg(1),
        ))
        if open_ok[0]:
            machine.w32(handle_ptr, handle_val[0])
            return 1
        return 0

    def read_file(machine):
        buf = machine.arg(0)
        size = machine.arg(1)
        events.append((
            "read",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            size,
        ))
        header = bytearray(size)
        if size >= 0x110:
            struct.pack_into("<I", header, 0x10C, tile_count[0] & 0xFFFFFFFF)
        machine.mu.mem_write(buf, bytes(header))
        return 1

    def close_file(machine):
        events.append((
            "close",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
        ))
        return 1

    engine.hook(0x516E46, open_file, 2)
    engine.hook(0x516F85, read_file, 2)
    engine.hook(0x516E84, close_file, 0)

    name_ptr = engine.put(b"data\\global\\tiles\\act1\\town\\floor.dt1\0")
    cases = 0

    # Open failure returns 0 without reading or closing.
    events.clear()
    open_ok[0] = 0
    got = engine.call(0x5FDF80, ecx=name_ptr, limit=CALL_LIMIT)
    assert got == 0, got
    assert events == [("open", 0, name_ptr, 0)], events
    cases += 1

    # Open success: Blank.dt1 (2 -> 0x1d4), Warp.dt1 (81 -> 0x1f74), 0, 1, and 32-bit wrap.
    open_ok[0] = 1
    for count in (0, 1, 2, 81, 1000, 0x02AAAAAA):
        events.clear()
        tile_count[0] = count
        got = engine.call(0x5FDF80, ecx=name_ptr, limit=CALL_LIMIT)
        want = (0x114 + count * 0x60) & 0xFFFFFFFF
        assert got == want, (count, hex(got), hex(want))
        assert events == [
            ("open", 0, name_ptr, 0),
            ("read", 0, handle_val[0], 0x114),
            ("close", 0, handle_val[0]),
        ], events
        cases += 1
    return cases


def make_cache_node(engine, name_bytes, dt1_ptr, index_ptr, next_ptr):
    """Allocate one 0x110-byte DT1 cache node."""
    node = engine.alloc(0x110)
    engine.mu.mem_write(node, bytes(0x110))
    engine.mu.mem_write(node, name_bytes + b"\x00")
    engine.w32(node + 0x104, dt1_ptr)
    engine.w32(node + 0x108, index_ptr)
    engine.w32(node + 0x10C, next_ptr)
    return node


def check_cache_find(engine):
    """FUN_00600710: exact case-sensitive strcmp across DAT_008adbb4 (+0x10c links)."""
    cases = 0

    # Empty list -> 0.
    engine.w32(CACHE_HEAD, 0)
    query = engine.put(b"floor.dt1\0")
    assert engine.call(0x600710, regs={"esi": query}, limit=CALL_LIMIT) == 0
    cases += 1

    # 3-node list covering odd/even lengths and head/middle/tail matches.
    node_tail = make_cache_node(engine, b"a", 0x1001, 0x2001, 0)
    node_mid = make_cache_node(engine, b"Warp.dt1", 0x1002, 0x2002, node_tail)
    node_head = make_cache_node(engine, b"Blank.dt1", 0x1003, 0x2003, node_mid)
    engine.w32(CACHE_HEAD, node_head)

    for text, expected in (
        (b"Blank.dt1", node_head),
        (b"Warp.dt1", node_mid),
        (b"a", node_tail),
        (b"warp.dt1", 0),       # case-sensitive
        (b"Warp.dt", 0),        # prefix mismatch
        (b"Warp.dt1x", 0),      # suffix mismatch
        (b"", 0),               # empty string
        (b"ab", 0),             # 2nd-byte mismatch in 2-byte loop
    ):
        qptr = engine.put(text + b"\x00")
        got = engine.call(0x600710, regs={"esi": qptr}, limit=CALL_LIMIT)
        assert got == expected, (text, hex(got), hex(expected))
        cases += 1
    return cases


def check_cache_index_wrapper(engine):
    """FUN_00600760: calls FUN_00600710 for real and returns *(node + 0x108) or 0."""
    node_b = make_cache_node(engine, b"town.dt1", 0x3001, 0x44444444, 0)
    node_a = make_cache_node(engine, b"cave.dt1", 0x3002, 0x55555555, node_b)
    engine.w32(CACHE_HEAD, node_a)

    cases = 0
    for text, want in (
        (b"cave.dt1", 0x55555555),
        (b"town.dt1", 0x44444444),
        (b"Town.dt1", 0),
        (b"missing.dt1", 0),
    ):
        qptr = engine.put(text + b"\x00")
        got = engine.call(0x600760, qptr, limit=CALL_LIMIT)
        assert got == want, (text, hex(got), hex(want))
        cases += 1
    return cases


def check_block_fixup(engine):
    """FUN_0060a4c0: rebases block[i]+0x10 by *(tile+0x54) without altering signed x/y; null aborts."""
    events = []

    def assert_caller(machine):
        events.append(("caller", machine.arg(0)))
        return 0xBEEF0001

    def assert_msg(machine):
        events.append(("msg", machine.arg(0), machine.arg(1)))
        return 0

    def fatal_exit(machine):
        events.append(("exit", machine.arg(0)))
        raise Fatal()

    engine.hook(0x408090, assert_caller, 0)
    engine.hook(0x408A60, assert_msg, 0)
    engine.hook(0x681E09, fatal_exit, 0)

    cases = 0

    # Null tile -> fatal abort with line 0x3c9.
    events.clear()
    try:
        engine.call(0x60A4C0, 0, limit=CALL_LIMIT)
    except Fatal:
        pass
    else:
        raise AssertionError("null tile did not abort")
    assert events == [
        ("caller", 0x3C9),
        ("msg", ASSERT_EMPTY_STR, 0xBEEF0001),
        ("exit", 0xFFFFFFFF),
    ], events
    cases += 1

    # Count <= 0 -> no-op.
    tile = engine.alloc(0x60)
    blocks = engine.alloc(0x14 * 4)
    for count in (0, -1):
        events.clear()
        engine.w32(tile + 0x50, count & 0xFFFFFFFF)
        engine.w32(tile + 0x54, blocks)
        engine.w32(blocks + 0x10, 0x123)
        engine.call(0x60A4C0, tile, limit=CALL_LIMIT)
        assert engine.r32(blocks + 0x10) == 0x123
        assert events == []
        cases += 1

    # 3 blocks with negative/positive signed X and Y: only +0x10 is rebased.
    block_specs = (
        (-32, -64, 1, 0x20, 0x3C),
        (16, -12, 0, 0x40, 0x5C),
        (0, 128, 1, 0x10, 0x9C),
    )
    events.clear()
    engine.w32(tile + 0x50, len(block_specs))
    engine.w32(tile + 0x54, blocks)
    for idx, (bx, by, fmt, length, rel_off) in enumerate(block_specs):
        raw = struct.pack("<hhIHHII", bx, by, 0, fmt, length, 0, rel_off)
        engine.mu.mem_write(blocks + idx * 0x14, raw)
    engine.call(0x60A4C0, tile, limit=CALL_LIMIT)
    assert events == []
    for idx, (bx, by, fmt, length, rel_off) in enumerate(block_specs):
        got_x, got_y, z0, got_fmt, got_len, z1, got_ptr = struct.unpack(
            "<hhIHHII",
            engine.read(blocks + idx * 0x14, 0x14),
        )
        assert (got_x, got_y, z0, got_fmt, got_len, z1) == (bx, by, 0, fmt, length, 0), idx
        assert got_ptr == ((blocks + rel_off) & 0xFFFFFFFF), (idx, hex(got_ptr))
    cases += 1
    return cases


CHECKS = (
    ("FUN_005fdf80", 0x5FDF80, check_header_prefix_size),
    ("FUN_00600710", 0x600710, check_cache_find),
    ("FUN_00600760", 0x600760, check_cache_index_wrapper),
    ("FUN_0060a4c0", 0x60A4C0, check_block_fixup),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_005fdf80": (
        (0x5FDFE8, b"\x05", b"\x04"),
        (0x5FDFEC, b"\x14\x01", b"\x15\x01"),
        (0x5FDF80, None, b"\xc3"),
    ),
    "FUN_00600710": (
        (0x60074B, b"\x74", b"\x75"),
        (0x600738, b"\x02", b"\x01"),
        (0x600710, None, b"\xc3"),
    ),
    "FUN_00600760": (
        (0x600773, b"\x08\x01", b"\x04\x01"),
        (0x600760, None, b"\xc2\x04\x00"),
    ),
    "FUN_0060a4c0": (
        (0x60A4FD, b"\x10", b"\x0c"),
        (0x60A505, b"\x14", b"\x18"),
        (0x60A4CB, b"\xc9\x03", b"\xca\x03"),
        (0x60A4C0, None, b"\xc2\x04\x00"),
    ),
}


def run_check(executable, check, patches=()):
    """Run one check in a fresh emulator after applying byte patches; return its case count."""
    engine = emu.Emu(exe=executable)
    for address, _, broken in patches:
        engine.mu.mem_write(address, broken)
        engine.mu.ctl_remove_cache(address, address + len(broken))
    return check(engine)


def main():
    """Run every check, or with --mutation-check require each patched target to fail."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", required=True, help="local game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true", help="require every patched target to fail")
    options = parser.parse_args()
    if not options.mutation_check:
        total = 0
        for name, _, check in CHECKS:
            cases = run_check(options.exe, check)
            total += cases
            print(f"ok: {name}: {cases} cases")
        print(f"ok: {total} cases over {len(CHECKS)} functions")
        return
    caught = 0
    pristine = emu.Emu(exe=options.exe)
    for name, _, check in CHECKS:
        run_check(options.exe, check)
        for address, original, _ in MUTATIONS[name]:
            assert original is None or pristine.read(address, len(original)) == original, hex(address)
        for patch in MUTATIONS[name]:
            try:
                run_check(options.exe, check, (patch,))
            except (AssertionError, Fatal):
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            except RuntimeError as fault:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {fault}") from None
            except SystemExit as stop:
                if str(stop).startswith("emu:"):
                    raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {stop}") from None
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            else:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: NOT caught")
    print(f"ok: {caught} target mutations caught")


if __name__ == "__main__":
    main()
