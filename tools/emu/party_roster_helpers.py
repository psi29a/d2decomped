# SPDX-License-Identifier: GPL-3.0-or-later
"""Run two game.exe 1.14d party roster helpers (FUN_0047a270 and FUN_0047a370).

# gaps-runs: 0047a270 0047a370

    uv run python party_roster_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0047a270 (roster_set_alt_ids, ECX = id, EDX = alt1, stack[0] = alt2,
  ret 4): looks up roster record via FUN_004792e0(edx=id); if non-null, writes
  alt1 to +0x3c and alt2 to +0x40.
- FUN_0047a370 (roster_set_relation_word, ECX = id, EDX = other_id,
  stack[0] = rel_word, ret 4): looks up roster record via FUN_004792e0(edx=id);
  if non-null, calls FUN_004dc320(id, other_id), FUN_004dc4c0(id, other_id,
  u16(rel_word)), FUN_0049a640(), checks local player GUID via FUN_00463dd0()
  (using -1 when null), and calls FUN_00479230(id) when other_id matches.

Hooked, not claimed: FUN_004792e0, FUN_004dc320, FUN_004dc4c0, FUN_0049a640,
FUN_00463dd0, FUN_00479230. Their arguments and order are recorded and
asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("party_roster_helpers.py requires assertions; do not use python -O")

CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches stdcall/fastcall cleanup."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_roster_set_alt_ids(engine):
    """FUN_0047a270: null lookup is a no-op; found record writes +0x3c = EDX and +0x40 = stack[0]."""
    rec = engine.alloc(0x60)
    find_ret = [0]
    seen = []
    engine.hook(0x4792E0, lambda m: (seen.append(m.mu.reg_read(emu.UC_X86_REG_EDX)), find_ret[0])[1], 0)

    cases = 0
    # 1. Record not found -> no writes.
    seen.clear()
    find_ret[0] = 0
    engine.w32(rec + 0x3C, 0xAAAA)
    engine.w32(rec + 0x40, 0xBBBB)
    call_checked(engine, 0x47A270, 0x2222, ecx=0x10, edx=0x1111)
    assert seen == [0x10] and (engine.r32(rec + 0x3C), engine.r32(rec + 0x40)) == (0xAAAA, 0xBBBB)
    cases += 1

    # 2. Record found -> writes +0x3c and +0x40.
    seen.clear()
    find_ret[0] = rec
    call_checked(engine, 0x47A270, 0x2222, ecx=0x10, edx=0x1111)
    assert seen == [0x10] and (engine.r32(rec + 0x3C), engine.r32(rec + 0x40)) == (0x1111, 0x2222)
    cases += 1
    return cases


def check_roster_set_relation_word(engine):
    """FUN_0047a370: updates relation word, refreshes party UI, and recolours pets when targeting local player."""
    rec = engine.alloc(0x60)
    local_player = engine.alloc(0x20)
    engine.w32(local_player + 0x08, 0x9999)
    engine.w32(local_player + 0x0C, 0x7777)

    find_ret = [0]
    player_ret = [0]
    events = []

    engine.hook(0x4792E0, lambda m: (events.append(("find", m.mu.reg_read(emu.UC_X86_REG_EDX))), find_ret[0])[1], 0)
    engine.hook(
        0x4DC320,
        lambda m: (events.append(("rel_ensure", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )
    engine.hook(
        0x4DC4C0,
        lambda m: (
            events.append((
                "rel_set",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
            )),
            0,
        )[1],
        1,
    )
    engine.hook(0x49A640, lambda m: (events.append(("rebuild",)), 0)[1], 0)
    engine.hook(0x463DD0, lambda m: (events.append(("local_player",)), player_ret[0])[1], 0)
    engine.hook(0x479230, lambda m: (events.append(("recolour", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)

    cases = 0
    # 1. Roster record not found -> returns immediately.
    events.clear()
    find_ret[0] = 0
    call_checked(engine, 0x47A370, 0xABCD1234, ecx=0x42, edx=0x7777)
    assert events == [("find", 0x42)]
    cases += 1

    # 2. Found, other_id != local player GUID -> no recolour; word zero-extended to u16 (0x1234).
    events.clear()
    find_ret[0] = rec
    player_ret[0] = local_player
    call_checked(engine, 0x47A370, 0xABCD1234, ecx=0x42, edx=0x8888)
    assert events == [
        ("find", 0x42),
        ("rel_ensure", 0x42, 0x8888),
        ("rel_set", 0x42, 0x8888, 0x1234),
        ("rebuild",),
        ("local_player",),
    ]
    cases += 1

    # 3. Found, other_id == local player GUID -> calls FUN_00479230(id).
    events.clear()
    call_checked(engine, 0x47A370, 0x00001234, ecx=0x42, edx=0x7777)
    assert events == [
        ("find", 0x42),
        ("rel_ensure", 0x42, 0x7777),
        ("rel_set", 0x42, 0x7777, 0x1234),
        ("rebuild",),
        ("local_player",),
        ("recolour", 0x42),
    ]
    cases += 1

    # 4. Found, null local player, other_id == 0xffffffff -> matches -1 sentinel and calls recolour.
    events.clear()
    player_ret[0] = 0
    call_checked(engine, 0x47A370, 0x0005, ecx=0x42, edx=0xFFFFFFFF)
    assert events[-2:] == [("local_player",), ("recolour", 0x42)]
    cases += 1
    return cases


CHECKS = (
    ("FUN_0047a270", 0x47A270, check_roster_set_alt_ids),
    ("FUN_0047a370", 0x47A370, check_roster_set_relation_word),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0047a270": (
        (0x47A286, b"\x3c", b"\x40"),
        (0x47A289, b"\x40", b"\x44"),
        (0x47A270, None, b"\xc2\x04\x00"),
    ),
    "FUN_0047a370": (
        (0x47A38E, b"\xb7", b"\xb6"),
        (0x47A3B0, b"\x0c", b"\x08"),
        (0x47A3B3, b"\x75", b"\x74"),
        (0x47A370, None, b"\xc2\x04\x00"),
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
