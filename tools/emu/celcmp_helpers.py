# SPDX-License-Identifier: GPL-3.0-or-later
"""Run six game.exe 1.14d SRC/CelCmp.cpp helpers in the emulator on synthetic state.

    uv run python celcmp_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_00601a30 (stdcall val, ret 4) and FUN_00601a40 (ret 0): store and read
  the global cel-frame hook pointer at DAT_008e8cb8.
- FUN_00601b10 (stdcall frame, ret 4): returns *(frame + 0x18); null frame
  aborts via FUN_00408090(0x62a), FUN_00408a60(0x6cc837, caller),
  FUN_00681e09(-1).
- FUN_00601e20 (thiscall arr, count, ret 4): growth step; for count < 0x15
  returns highest power of two <= count (1 for 0) without touching arr+0xc;
  for count >= 0x15 stores 0x15 at arr+0xc and returns 0x15.
- FUN_006030e0 (thiscall table, key, unused, ret 8): TSHashTable<CELLIST>
  lookup in bucket (key & table+0x24) of 12-byte intrusive lists at table+0x1c;
  stops on <= 0 (null or Storm negative sentinel).
- FUN_00603280 (thiscall table, ret 0): next-key allocator; increments
  table+0x48, skips 0 and sets table+0x4c = 1 on wrap, and once table+0x4c is
  set probes FUN_006030e0 (run for real) until a free key is found.

Hooked, not claimed: FUN_00408090, FUN_00408a60, FUN_00681e09 (null-frame
fatal path in FUN_00601b10). d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("celcmp_helpers.py requires assertions; do not use python -O")

HOOK_GLOBAL = 0x8E8CB8
ASSERT_EMPTY_STR = 0x6CC837
CALL_LIMIT = 100000


class Fatal(Exception):
    """Raised by the hooked fatal-error exit so a null guard ends the call."""


def check_hook_global(engine):
    """FUN_00601a30 writes DAT_008e8cb8 and FUN_00601a40 reads it back."""
    values = (0, 1, 0x0050B7B0, 0x12345678, 0xFFFFFFFF)
    for val in values:
        engine.w32(HOOK_GLOBAL, 0xDEADBEEF)
        engine.call(0x601A30, val, limit=CALL_LIMIT)
        assert engine.r32(HOOK_GLOBAL) == val, hex(val)
        assert engine.call(0x601A40, limit=CALL_LIMIT) == val, hex(val)
    return len(values)


def check_frame_record(engine):
    """FUN_00601b10 returns *(frame + 0x18) and aborts with line 0x62a on null."""
    events = []

    def assert_caller(machine):
        events.append(("caller", machine.arg(0)))
        return 0xCAFE062A

    def assert_msg(machine):
        events.append(("msg", machine.arg(0), machine.arg(1)))
        return 0

    def fatal_exit(machine):
        events.append(("exit", machine.arg(0)))
        raise Fatal()

    engine.hook(0x408090, assert_caller, 0)
    engine.hook(0x408A60, assert_msg, 0)
    engine.hook(0x681E09, fatal_exit, 0)

    frame = engine.alloc(0x30)
    cases = 0
    for rec_ptr in (0, 0x20001234, 0x7FFFFFFF):
        events.clear()
        engine.w32(frame + 0x18, rec_ptr)
        got = engine.call(0x601B10, frame, limit=CALL_LIMIT)
        assert got == rec_ptr and events == [], (hex(rec_ptr), hex(got), events)
        cases += 1

    events.clear()
    try:
        engine.call(0x601B10, 0, limit=CALL_LIMIT)
    except Fatal:
        pass
    else:
        raise AssertionError("null frame did not abort")
    assert events == [
        ("caller", 0x62A),
        ("msg", ASSERT_EMPTY_STR, 0xCAFE062A),
        ("exit", 0xFFFFFFFF),
    ], events
    return cases + 1


def check_growth_step(engine):
    """FUN_00601e20: highest power of two <= count (1 for 0) below 0x15; else sets +0xc = 0x15."""
    arr = engine.alloc(0x20)
    cases = (
        (0, 1, False),
        (1, 1, False),
        (2, 2, False),
        (3, 2, False),
        (4, 4, False),
        (7, 4, False),
        (8, 8, False),
        (15, 8, False),
        (16, 16, False),
        (20, 16, False),
        (21, 21, True),
        (22, 21, True),
        (1000, 21, True),
        (0xFFFFFFFF, 21, True),
    )
    for count, want, writes_field in cases:
        engine.w32(arr + 0x0C, 0xAAAAAAAA)
        got = engine.call(0x601E20, count, ecx=arr, limit=CALL_LIMIT)
        assert got == want, (count, got, want)
        want_field = 0x15 if writes_field else 0xAAAAAAAA
        assert engine.r32(arr + 0x0C) == want_field, (count, hex(engine.r32(arr + 0x0C)))
    return len(cases)


def build_hash_table(engine, mask, entries, link_offset=0x0C):
    """Allocate a synthetic TSHashTable<CELLIST> with `mask + 1` buckets and chained records."""
    table = engine.alloc(0x60)
    engine.mu.mem_write(table, bytes(0x60))
    nbuckets = mask + 1
    buckets = engine.alloc(nbuckets * 12)
    for idx in range(nbuckets):
        baddr = buckets + idx * 12
        sentinel = (~baddr) & 0xFFFFFFFF
        engine.w32(baddr + 0, link_offset)
        engine.w32(baddr + 4, sentinel)
        engine.w32(baddr + 8, sentinel)
    engine.w32(table + 0x1C, buckets)
    engine.w32(table + 0x24, mask)

    nodes = {}
    for key in entries:
        node = engine.alloc(0x38)
        engine.mu.mem_write(node, bytes(0x38))
        engine.w32(node + 0x00, key & 0xFFFFFFFF)
        baddr = buckets + (key & mask) * 12
        old_head = engine.r32(baddr + 8)
        engine.w32(node + link_offset + 4, old_head)
        engine.w32(baddr + 8, node)
        nodes[key] = node
    return table, nodes


def check_hash_lookup(engine):
    """FUN_006030e0: bucket lookup by key & mask, handling empty/multi-node chains and sentinels."""
    table, nodes = build_hash_table(engine, 3, (1, 5, 9, 2, 0x80000001))
    cases = 0
    for key, want in (
        (1, nodes[1]),
        (5, nodes[5]),
        (9, nodes[9]),
        (2, nodes[2]),
        (0x80000001, nodes[0x80000001]),
        (0, 0),    # empty bucket
        (3, 0),    # empty bucket
        (13, 0),   # non-empty bucket 1, key absent
        (6, 0),    # non-empty bucket 2, key absent
    ):
        got = engine.call(0x6030E0, key, 0xDEADBEEF, ecx=table, limit=CALL_LIMIT)
        assert got == want, (hex(key), hex(got), hex(want))
        cases += 1
    return cases


def check_next_key(engine):
    """FUN_00603280: increments +0x48, skips 0 and sets +0x4c on wrap, probes FUN_006030e0 when wrapped."""
    table, _ = build_hash_table(engine, 3, (1, 2, 5))
    cases = 0

    # Normal increment with wrapped flag clear (+0x4c == 0): returns 1 even though key 1 is in table.
    engine.w32(table + 0x48, 0)
    engine.w32(table + 0x4C, 0)
    got = engine.call(0x603280, ecx=table, limit=CALL_LIMIT)
    assert (got, engine.r32(table + 0x48), engine.r32(table + 0x4C)) == (1, 1, 0)
    cases += 1

    # Wrap from 0xffffffff -> skips 0, sets +0x4c = 1, skips occupied 1 and 2, returns 3.
    engine.w32(table + 0x48, 0xFFFFFFFF)
    engine.w32(table + 0x4C, 0)
    got = engine.call(0x603280, ecx=table, limit=CALL_LIMIT)
    assert (got, engine.r32(table + 0x48), engine.r32(table + 0x4C)) == (3, 3, 1)
    cases += 1

    # Already wrapped (+0x4c == 1) at 4: skips occupied 5 and returns 6.
    engine.w32(table + 0x48, 4)
    engine.w32(table + 0x4C, 1)
    got = engine.call(0x603280, ecx=table, limit=CALL_LIMIT)
    assert (got, engine.r32(table + 0x48), engine.r32(table + 0x4C)) == (6, 6, 1)
    cases += 1
    return cases


CHECKS = (
    ("FUN_00601a30/00601a40", 0x601A30, check_hook_global),
    ("FUN_00601b10", 0x601B10, check_frame_record),
    ("FUN_00601e20", 0x601E20, check_growth_step),
    ("FUN_006030e0", 0x6030E0, check_hash_lookup),
    ("FUN_00603280", 0x603280, check_next_key),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00601a30/00601a40": (
        (0x601A30, None, b"\xc2\x04\x00"),
        (0x601A40, None, b"\x31\xc0\xc3"),
    ),
    "FUN_00601b10": (
        (0x601B1B, b"\x2a\x06", b"\x2b\x06"),
        (0x601B3B, b"\x18", b"\x14"),
        (0x601B10, None, b"\xc2\x04\x00"),
    ),
    "FUN_00601e20": (
        (0x601E28, b"\x15", b"\x14"),
        (0x601E4C, b"\x15", b"\x16"),
        (0x601E20, None, b"\xc2\x04\x00"),
    ),
    "FUN_006030e0": (
        (0x603112, b"\x74", b"\x75"),
        (0x6030E0, None, b"\xc2\x08\x00"),
    ),
    "FUN_00603280": (
        (0x603296, b"\x75", b"\x74"),
        (0x6032A1, b"\x74", b"\x75"),
        (0x603280, None, b"\xc3"),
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
        print(f"ok: {total} cases over {len(CHECKS)} checks")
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
