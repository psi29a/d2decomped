# SPDX-License-Identifier: GPL-3.0-or-later
"""Run two game.exe 1.14d Act 2 quest helpers (FUN_0059b820 and FUN_0059d7c0).

# gaps-runs: 0059b820 0059d7c0

    uv run python quests_act2_jerhyn.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0059b820 (Q14_CheckDurielProximity, ECX = game, EDX = player, 1 unused
  stack arg, ret 4): checks player's quest-record bits 0 and 1 for quest 0xe
  (Seven Tombs) via FUN_0065c310; when neither is 1, loads quest 0xb data via
  FUN_00543640, measures FUN_005dc5c0(player, data+0x20, data+0x24) <= 0x1e
  (30), sets data+0x1a = 1 and data+0x1c = player+0xc (or -1 if player is
  null), and returns 1; else returns 0.
- FUN_0059d7c0 (Q14_IsSevenTombsNotStarted, ECX = game, ret 0): looks up
  quest 0xd via FUN_00543640; returns AL = 0 when quest != 0, byte +9 != 0
  (introduced), and byte +0xc < 2 (nStateFlag); returns AL = 1 otherwise.

Hooked, not claimed: FUN_006221a0, FUN_0065c310, FUN_00543640, FUN_005dc5c0.
Their arguments and order are recorded and asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("quests_act2_jerhyn.py requires assertions; do not use python -O")

CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches convention."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_duriel_proximity(engine):
    """FUN_0059b820: quest-0xe bit 0/1 filter, quest-0xb coords distance <= 0x1e, sets +0x1a and +0x1c."""
    game = engine.alloc(0x80)
    engine.mu.mem_write(game + 0x6D, b"\x02")  # difficulty 2 -> pdata+0x18
    player = engine.alloc(0x20)
    engine.w32(player + 0x0C, 0xCAFEBABE)
    pdata = engine.alloc(0x40)
    engine.w32(pdata + 0x10 + 2 * 4, 0x40001234)
    qstate = engine.alloc(0x40)
    qdata = engine.alloc(0x40)
    engine.w32(qstate + 0x18, qdata)
    engine.w32(qdata + 0x20, 5050)
    engine.w32(qdata + 0x24, 5120)

    bit_map = {(0xE, 0): 0, (0xE, 1): 0}
    dist_ret = [0]
    calls = []

    engine.hook(0x6221A0, lambda m: (calls.append(("pdata", m.arg(0))), pdata)[1], 1)
    engine.hook(
        0x65C310,
        lambda m: (calls.append(("qbit", m.arg(0), m.arg(1), m.arg(2))), bit_map[(m.arg(1), m.arg(2))])[1],
        3,
    )
    engine.hook(
        0x543640,
        lambda m: (calls.append(("quest", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), qstate)[1],
        0,
    )
    engine.hook(
        0x5DC5C0,
        lambda m: (calls.append(("dist", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX), m.arg(0))), dist_ret[0])[1],
        1,
    )

    cases = 0
    # 1. Quest 0xe bit 0 == 1 -> returns 0 immediately.
    calls.clear()
    bit_map[(0xE, 0)] = 1
    bit_map[(0xE, 1)] = 0
    engine.mu.mem_write(qdata + 0x1A, b"\x00")
    assert call_checked(engine, 0x59B820, 0, ecx=game, edx=player) == 0
    assert calls == [("pdata", player), ("qbit", 0x40001234, 0xE, 0)]
    cases += 1

    # 2. Quest 0xe bit 1 == 1 -> returns 0 after checking bits 0 and 1.
    calls.clear()
    bit_map[(0xE, 0)] = 0
    bit_map[(0xE, 1)] = 1
    assert call_checked(engine, 0x59B820, 0, ecx=game, edx=player) == 0
    assert calls == [("pdata", player), ("qbit", 0x40001234, 0xE, 0), ("qbit", 0x40001234, 0xE, 1)]
    cases += 1

    # 3. Distance 0x1f (31, just above 0x1e) -> returns 0, +0x1a stays 0.
    calls.clear()
    bit_map[(0xE, 1)] = 0
    dist_ret[0] = 0x1F
    engine.mu.mem_write(qdata + 0x1A, b"\x00")
    engine.w32(qdata + 0x1C, 0)
    assert call_checked(engine, 0x59B820, 0, ecx=game, edx=player) == 0
    assert engine.read(qdata + 0x1A, 1) == b"\x00" and engine.r32(qdata + 0x1C) == 0
    assert calls[-2:] == [("quest", game, 0xB), ("dist", player, 5050, 5120)]
    cases += 1

    # 4. Distance 0x1e (30, boundary inclusive) -> sets +0x1a = 1, +0x1c = player GUID, returns 1.
    calls.clear()
    dist_ret[0] = 0x1E
    assert call_checked(engine, 0x59B820, 0, ecx=game, edx=player) == 1
    assert engine.read(qdata + 0x1A, 1) == b"\x01" and engine.r32(qdata + 0x1C) == 0xCAFEBABE
    cases += 1

    # 5. Null player, distance 0 -> sets +0x1a = 1, +0x1c = 0xffffffff, returns 1.
    calls.clear()
    dist_ret[0] = 0
    engine.mu.mem_write(qdata + 0x1A, b"\x00")
    engine.w32(qdata + 0x1C, 0)
    assert call_checked(engine, 0x59B820, 0, ecx=game, edx=0) == 1
    assert engine.read(qdata + 0x1A, 1) == b"\x01" and engine.r32(qdata + 0x1C) == 0xFFFFFFFF
    cases += 1
    return cases


def check_seven_tombs_not_started(engine):
    """FUN_0059d7c0: false (0) when quest 0xd exists, +9 != 0, and +0xc < 2; true (1) otherwise."""
    qstate = engine.alloc(0x20)
    quest_ret = [0]
    seen = []
    engine.hook(
        0x543640,
        lambda m: (seen.append((m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), quest_ret[0])[1],
        0,
    )

    cases = 0
    # 1. Null quest -> AL = 1.
    seen.clear()
    quest_ret[0] = 0
    assert (call_checked(engine, 0x59D7C0, ecx=0x30001000) & 0xFF) == 1
    assert seen == [(0x30001000, 0xD)]
    cases += 1

    # 2. Introduced == 0, state == 0 -> AL = 1.
    quest_ret[0] = qstate
    engine.mu.mem_write(qstate + 0x09, b"\x00")
    engine.mu.mem_write(qstate + 0x0C, b"\x00")
    assert (call_checked(engine, 0x59D7C0, ecx=0x30001000) & 0xFF) == 1
    cases += 1

    # 3. Introduced == 1, state == 0 -> AL = 0.
    engine.mu.mem_write(qstate + 0x09, b"\x01")
    engine.mu.mem_write(qstate + 0x0C, b"\x00")
    assert (call_checked(engine, 0x59D7C0, ecx=0x30001000) & 0xFF) == 0
    cases += 1

    # 4. Introduced == 1, state == 1 -> AL = 0.
    engine.mu.mem_write(qstate + 0x0C, b"\x01")
    assert (call_checked(engine, 0x59D7C0, ecx=0x30001000) & 0xFF) == 0
    cases += 1

    # 5. Introduced == 1, state == 2 -> AL = 1.
    engine.mu.mem_write(qstate + 0x0C, b"\x02")
    assert (call_checked(engine, 0x59D7C0, ecx=0x30001000) & 0xFF) == 1
    cases += 1
    return cases


CHECKS = (
    ("FUN_0059b820", 0x59B820, check_duriel_proximity),
    ("FUN_0059d7c0", 0x59D7C0, check_seven_tombs_not_started),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0059b820": (
        (0x59B854, b"\x0b", b"\x0c"),
        (0x59B872, b"\x1e", b"\x1d"),
        (0x59B87A, b"\x01", b"\x00"),
        (0x59B820, None, b"\x33\xc0\xc2\x04\x00"),
    ),
    "FUN_0059d7c0": (
        (0x59D7C1, b"\x0d", b"\x0e"),
        (0x59D7D7, b"\x02", b"\x03"),
        (0x59D7C0, None, b"\xb0\x01\xc3"),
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
