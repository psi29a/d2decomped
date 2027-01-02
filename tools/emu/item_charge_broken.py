# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d item charge-update (FUN_004c1e40) and S->C 0x7d broken-item (FUN_004c2270).

# gaps-runs: 004c1e40 004c2270

    uv run python item_charge_broken.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004c1e40 (ECX = item, EDX = skill_id, stack[0] = level, stack[1] =
  charges, ret 8): encodes layer = (skill_id << (*(*0x744304 + 0xc6c) & 31)) +
  (level & *(*0x744304 + 0xc70)); walks flag-0x40 stat sublists via
  FUN_00625760 / FUN_00625730 querying stat 0xcc via FUN_00625d00; on first
  non-zero hit rejects max outside 1..255 (returning 0), else clamps charges
  into [0, max] and writes (max << 8) + clamped via FUN_00627220 (returning 1).
  On miss, recurses over socketed items in *(item + 0x60) via FUN_0063b2c0 /
  FUN_0063dfd0 / FUN_0063dfa0.
- FUN_004c2270 (S->C 0x7d handler, ECX = packet, ret 0): looks up item
  (type 4, id u32(pkt+6)) and owner (type u8(pkt+1), id u32(pkt+2)) via
  FUN_00463990; reads body slot via FUN_00623d60(owner, item); for action
  u32(pkt+0xa) == 0x100 sets item flag 0x100 to u32(pkt+0xe) and runs the
  broken-item refresh chain; for action == 0x200 clears flag 0x100 and runs
  the repair refresh chain; ignores other actions.

Hooked, not claimed: FUN_00625760, FUN_00625730, FUN_00625d00, FUN_00627220,
FUN_0063b2c0, FUN_0063dfd0, FUN_0063dfa0, FUN_00463990, FUN_00623d60,
FUN_006280d0, FUN_0046f950, FUN_004c1290, FUN_00470610, FUN_00663cc0,
FUN_004c1350, FUN_004c12f0. Their arguments and order are recorded and
asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("item_charge_broken.py requires assertions; do not use python -O")

DATA_TABLES_PTR = 0x744304
CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches convention."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_item_charge_update(engine):
    """FUN_004c1e40: layer encoding, 0..max clamping, invalid-max reject, and socket recursion."""
    tables = engine.alloc(0xD00)
    engine.w32(DATA_TABLES_PTR, tables)
    engine.w32(tables + 0xC6C, 6)     # skill shift = 6
    engine.w32(tables + 0xC70, 0x3F)  # level mask = 0x3f

    outer_item = engine.alloc(0x80)
    socket_item = engine.alloc(0x80)
    engine.w32(outer_item + 0x60, 0x40001000)
    engine.w32(socket_item + 0x60, 0)

    first_list = {outer_item: 0x5001, socket_item: 0x5002}
    next_list = {0x5001: 0, 0x5002: 0}
    stat_raw = {}
    writes = []

    engine.hook(0x625760, lambda m: first_list.get(m.arg(0), 0), 2)
    engine.hook(0x625730, lambda m: next_list.get(m.arg(0), 0), 2)
    engine.hook(0x625D00, lambda m: stat_raw.get((m.arg(0), m.arg(1), m.arg(2)), 0), 3)
    engine.hook(
        0x627220,
        lambda m: (writes.append((m.arg(0), m.arg(1), m.arg(2), m.arg(3), m.arg(4))), 0)[1],
        5,
    )
    engine.hook(0x63B2C0, lambda m: 0x6001 if m.arg(0) == 0x40001000 else 0, 1)
    engine.hook(0x63DFD0, lambda m: socket_item if m.arg(0) == 0x6001 else 0, 1)
    engine.hook(0x63DFA0, lambda m: 0, 1)

    layer = (54 << 6) + (3 & 0x3F)  # skill 54 (Teleport), level 3
    cases = 0

    # 1. Direct hit on outer_item with max=10, new_charges=15 -> clamped to 10 -> (10 << 8) + 10.
    writes.clear()
    stat_raw.clear()
    stat_raw[(0x5001, 0xCC, layer)] = (10 << 8) | 4
    assert call_checked(engine, 0x4C1E40, 0xC3, 15, ecx=outer_item, edx=54) == 1
    assert writes == [(0x5001, 0xCC, (10 << 8) + 10, layer, outer_item)]
    cases += 1

    # 2. Direct hit with negative new_charges (-5) -> clamped to 0 -> (10 << 8) + 0.
    writes.clear()
    assert call_checked(engine, 0x4C1E40, 3, 0xFFFFFFFB, ecx=outer_item, edx=54) == 1
    assert writes == [(0x5001, 0xCC, 10 << 8, layer, outer_item)]
    cases += 1

    # 3. Direct hit with max == 0 (raw = 0x0005 -> max 0 outside 1..255) -> returns 0 without writing.
    writes.clear()
    stat_raw[(0x5001, 0xCC, layer)] = 5
    assert call_checked(engine, 0x4C1E40, 3, 2, ecx=outer_item, edx=54) == 0
    assert writes == []
    cases += 1

    # 4. Miss on outer_item, hit on socket_item -> recurses into socket inventory and writes socket_item.
    writes.clear()
    stat_raw.clear()
    stat_raw[(0x5002, 0xCC, layer)] = (20 << 8) | 5
    assert call_checked(engine, 0x4C1E40, 3, 12, ecx=outer_item, edx=54) == 1
    assert writes == [(0x5002, 0xCC, (20 << 8) + 12, layer, socket_item)]
    cases += 1

    # 5. Miss everywhere -> returns 0, no writes.
    writes.clear()
    stat_raw.clear()
    assert call_checked(engine, 0x4C1E40, 3, 12, ecx=outer_item, edx=54) == 0
    assert writes == []
    cases += 1
    return cases


def check_s2c_7d_broken_item(engine):
    """FUN_004c2270: handles action 0x100 (broken) and 0x200 (repaired) for worn items."""
    item = engine.alloc(0x20)
    engine.w32(item + 0x10, 1)  # old item mode
    owner = engine.alloc(0x20)
    pkt = engine.alloc(0x20)

    unit_map = {(4, 0x2222): item, (0, 0x1111): owner}
    events = []

    engine.hook(
        0x463990,
        lambda m: unit_map.get((m.mu.reg_read(emu.UC_X86_REG_EDX), m.mu.reg_read(emu.UC_X86_REG_ECX)), 0),
        0,
    )
    engine.hook(0x623D60, lambda m: (events.append(("slot", m.arg(0), m.arg(1))), 5)[1], 2)
    engine.hook(0x6280D0, lambda m: (events.append(("flag", m.arg(0), m.arg(1), m.arg(2))), 0)[1], 3)
    engine.hook(0x46F950, lambda m: (events.append(("refresh_gfx", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(
        0x4C1290,
        lambda m: (events.append(("break_visual", m.mu.reg_read(emu.UC_X86_REG_ESI), m.arg(0))), 0)[1],
        1,
    )
    engine.hook(
        0x470610,
        lambda m: (events.append(("mode_load", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )
    engine.hook(
        0x663CC0,
        lambda m: (events.append(("apply_stats", m.arg(0), m.arg(1), m.arg(2), m.arg(3))), 0)[1],
        4,
    )
    engine.hook(0x4C1350, lambda m: (events.append(("finish",)), 0)[1], 0)
    engine.hook(
        0x4C12F0,
        lambda m: (
            events.append((
                "repair_visual",
                m.mu.reg_read(emu.UC_X86_REG_EAX),
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.arg(0),
                m.arg(1),
            )),
            0,
        )[1],
        2,
    )

    cases = 0
    # 1. Action 0x100 (broken) -> sets flag 0x100 to pkt+0xe (1) and runs broken chain.
    events.clear()
    engine.mu.mem_write(pkt, struct.pack("<BBIIII", 0x7D, 0, 0x1111, 0x2222, 0x100, 1))
    call_checked(engine, 0x4C2270, ecx=pkt)
    assert events == [
        ("slot", owner, item),
        ("flag", item, 0x100, 1),
        ("refresh_gfx", owner),
        ("break_visual", owner, 5),
        ("mode_load", owner, 0),
        ("apply_stats", owner, item, 1, 1),
        ("finish",),
    ], events
    cases += 1

    # 2. Action 0x200 (repaired) -> clears flag 0x100 to 0 and runs repair chain.
    events.clear()
    engine.mu.mem_write(pkt, struct.pack("<BBIIII", 0x7D, 0, 0x1111, 0x2222, 0x200, 99))
    call_checked(engine, 0x4C2270, ecx=pkt)
    assert events == [
        ("slot", owner, item),
        ("flag", item, 0x100, 0),
        ("repair_visual", item, owner, 1, 5),
        ("apply_stats", owner, item, 0, 0),
        ("finish",),
    ], events
    cases += 1

    # 3. Unknown action 0x300 -> resolves slot only, no flag or visual changes.
    events.clear()
    engine.mu.mem_write(pkt, struct.pack("<BBIIII", 0x7D, 0, 0x1111, 0x2222, 0x300, 0))
    call_checked(engine, 0x4C2270, ecx=pkt)
    assert events == [("slot", owner, item)]
    cases += 1
    return cases


CHECKS = (
    ("FUN_004c1e40", 0x4C1E40, check_item_charge_update),
    ("FUN_004c2270", 0x4C2270, check_s2c_7d_broken_item),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004c1e40": (
        (0x4C1E78, b"\xcc\x00", b"\xcd\x00"),
        (0x4C1EE7, b"\xfe\x00", b"\x04\x00"),
        (0x4C1F09, b"\x08", b"\x07"),
        (0x4C1E40, None, b"\xc2\x08\x00"),
    ),
    "FUN_004c2270": (
        (0x4C227E, b"\x04", b"\x05"),
        (0x4C22BC, b"\x00\x01", b"\x01\x01"),
        (0x4C2303, b"\x00\x02", b"\x01\x02"),
        (0x4C2270, None, b"\xc3"),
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
            except AssertionError:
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
