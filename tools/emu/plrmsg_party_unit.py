# SPDX-License-Identifier: GPL-3.0-or-later
"""Run five C->S packet handlers of PlrMsg.cpp in the emulator on synthetic state.

    uv run python plrmsg_party_unit.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0054aad0 (0x16, size 13): rejects type >= 6 (returns 2) and self-target
  player type 0 with id == unit+0xc (returns 3; -1 when unit is null); else
  returns FUN_00548b00(ecx=unit, edx=type, id, action, game).
- FUN_0054b790 (0x2a, size 9): checks FUN_00549350(game, eax=unit, item_id) and
  FUN_00549150(game, unit, cube_id); if both return 0, calls FUN_005628c0(game,
  unit, item_id, cube_id, &err), returning 3 when ret == 0 and err != 0, else 0.
- FUN_0054c2a0 (0x5d, size 7): checks FUN_0053fd10(game) (returns 3 if nonzero)
  and action <= 10 (returns 2 if > 10); returns FUN_005a6000(game, unit, action,
  player_id, flag).
- FUN_0054c300 (0x5e, size 6): checks FUN_0053fd10(game) (returns 3 if nonzero)
  and action <= 10 (returns 2 if > 10); calls FUN_005a6000(game, unit, action,
  player_id, 0) and returns 0.
- FUN_0054c6d0 (0x4b, size 9): rejects type >= 6 (returns 2); looks up target
  via FUN_00552f60(game, type, id); returns 3 if type == 0 and target != unit;
  returns 1 if target == 0 or FUN_0065a590(unit, target) == 0; else calls
  FUN_0064c040(target), sets bit 0x10000 in *(target + 0xc8), and returns 0.

Hooked, not claimed: FUN_00548b00, FUN_00549350, FUN_00549150, FUN_005628c0,
FUN_0053fd10, FUN_005a6000, FUN_00552f60, FUN_0065a590, FUN_0064c040. Their
arguments are recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("plrmsg_party_unit.py requires assertions; do not use python -O")

CALL_LIMIT = 100000


def write_packet(engine, buf, payload):
    """Write raw packet bytes into the emulator buffer."""
    engine.mu.mem_write(buf, payload + bytes(0x40 - len(payload)))


def check_0x16(engine):
    """FUN_0054aad0 (C->S 0x16): size 13, type < 6, self-player guard, FUN_00548b00."""
    game = engine.alloc(0x100)
    unit = engine.alloc(0x100)
    pkt = engine.alloc(0x40)
    interact_ret = [0]
    calls = []

    def interact(machine):
        calls.append((
            "interact",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            machine.arg(0),
            machine.arg(1),
            machine.arg(2),
        ))
        return interact_ret[0]

    engine.hook(0x548B00, interact, 3)
    engine.w32(unit + 0x0C, 0x777)

    cases = 0
    for bad_size in (0, 5, 12, 14):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BIII", 0x16, 4, 1, 0))
        got = engine.call(0x54AAD0, pkt, bad_size, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (3, []), (bad_size, got, calls)
        cases += 1

    for bad_type in (6, 7, 0xFFFFFFFF):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BIII", 0x16, bad_type, 1, 0))
        got = engine.call(0x54AAD0, pkt, 13, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (2, []), (bad_type, got, calls)
        cases += 1

    # Self-target player (type 0, id == unit+0xc) -> returns 3.
    calls.clear()
    write_packet(engine, pkt, struct.pack("<BIII", 0x16, 0, 0x777, 1))
    got = engine.call(0x54AAD0, pkt, 13, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (3, []), (got, calls)
    cases += 1

    # Null unit treats self_id as -1 (0xffffffff): type 0 with id -1 returns 3.
    calls.clear()
    write_packet(engine, pkt, struct.pack("<BIII", 0x16, 0, 0xFFFFFFFF, 1))
    got = engine.call(0x54AAD0, pkt, 13, ecx=game, edx=0, limit=CALL_LIMIT)
    assert (got, calls) == (3, []), (got, calls)
    cases += 1

    # Non-player with same id (type 4, id == 0x777) and valid types 0..5 pass through.
    for unit_type, target_id, action, status in (
        (0, 0x778, 0, 0),
        (4, 0x777, 1, 2),
        (5, 0x1234, 3, 1),
    ):
        calls.clear()
        interact_ret[0] = status
        write_packet(engine, pkt, struct.pack("<BIII", 0x16, unit_type, target_id, action))
        got = engine.call(0x54AAD0, pkt, 13, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (
            status,
            [("interact", unit, unit_type, target_id, action, game)],
        ), (unit_type, got, calls)
        cases += 1
    return cases


def check_0x2a(engine):
    """FUN_0054b790 (C->S 0x2a): size 9, two gates, FUN_005628c0 with out-err flag."""
    game = engine.alloc(0x100)
    unit = engine.alloc(0x100)
    pkt = engine.alloc(0x40)
    ret_book = [0]
    ret_cube = [0]
    ret_into = [0]
    out_err = [0]
    calls = []

    def check_book(machine):
        calls.append(("book", machine.mu.reg_read(emu.UC_X86_REG_ECX), machine.mu.reg_read(emu.UC_X86_REG_EAX), machine.arg(0)))
        return ret_book[0]

    def check_cube(machine):
        calls.append(("cube", machine.mu.reg_read(emu.UC_X86_REG_ECX), machine.arg(0), machine.arg(1)))
        return ret_cube[0]

    def into_cube(machine):
        err_ptr = machine.arg(2)
        calls.append((
            "into",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            machine.arg(0),
            machine.arg(1),
            machine.r32(err_ptr),
        ))
        machine.w32(err_ptr, out_err[0])
        return ret_into[0]

    engine.hook(0x549350, check_book, 1)
    engine.hook(0x549150, check_cube, 2)
    engine.hook(0x5628C0, into_cube, 3)

    cases = 0
    for bad_size in (0, 5, 8, 10):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BII", 0x2A, 0x11, 0x22))
        got = engine.call(0x54B790, pkt, bad_size, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (3, []), (bad_size, got, calls)
        cases += 1

    # First gate fails -> returns its status directly.
    calls.clear()
    ret_book[0] = 2
    write_packet(engine, pkt, struct.pack("<BII", 0x2A, 0x11, 0x22))
    got = engine.call(0x54B790, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (2, [("book", game, unit, 0x11)]), (got, calls)
    cases += 1

    # Second gate fails -> returns its status directly.
    calls.clear()
    ret_book[0] = 0
    ret_cube[0] = 1
    write_packet(engine, pkt, struct.pack("<BII", 0x2A, 0x11, 0x22))
    got = engine.call(0x54B790, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (1, [("book", game, unit, 0x11), ("cube", game, unit, 0x22)]), (got, calls)
    cases += 1

    # Both gates pass: test all 4 (ret_into, out_err) combinations.
    ret_cube[0] = 0
    for into_val, err_val, want in (
        (0, 0, 0),
        (0, 1, 3),
        (1, 0, 0),
        (1, 1, 0),
    ):
        calls.clear()
        ret_into[0] = into_val
        out_err[0] = err_val
        write_packet(engine, pkt, struct.pack("<BII", 0x2A, 0xAA, 0xBB))
        got = engine.call(0x54B790, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (
            want,
            [("book", game, unit, 0xAA), ("cube", game, unit, 0xBB), ("into", game, unit, 0xAA, 0xBB, 0)],
        ), (into_val, err_val, got, calls)
        cases += 1
    return cases


def check_0x5d(engine):
    """FUN_0054c2a0 (C->S 0x5d): size 7, FUN_0053fd10 gate, action <= 10, returns FUN_005a6000."""
    game = engine.alloc(0x100)
    unit = engine.alloc(0x100)
    pkt = engine.alloc(0x40)
    party_blocked = [0]
    party_ret = [0]
    calls = []

    def party_gate(machine):
        calls.append(("gate", machine.mu.reg_read(emu.UC_X86_REG_ECX)))
        return party_blocked[0]

    def party_act(machine):
        calls.append((
            "party",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            machine.arg(0),
            machine.arg(1),
            machine.arg(2),
        ))
        return party_ret[0]

    engine.hook(0x53FD10, party_gate, 0)
    engine.hook(0x5A6000, party_act, 3)

    cases = 0
    for bad_size in (0, 6, 8):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBBI", 0x5D, 1, 1, 0x42))
        got = engine.call(0x54C2A0, pkt, bad_size, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (3, []), (bad_size, got, calls)
        cases += 1

    # Gate blocks -> returns 3.
    calls.clear()
    party_blocked[0] = 1
    write_packet(engine, pkt, struct.pack("<BBBI", 0x5D, 1, 1, 0x42))
    got = engine.call(0x54C2A0, pkt, 7, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (3, [("gate", game)]), (got, calls)
    cases += 1

    # Action > 10 -> returns 2.
    party_blocked[0] = 0
    for bad_act in (11, 255):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBBI", 0x5D, bad_act, 1, 0x42))
        got = engine.call(0x54C2A0, pkt, 7, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (2, [("gate", game)]), (bad_act, got, calls)
        cases += 1

    # Valid actions 0..10 forward (action, player_id, flag) and return callee status.
    for action, flag, pid, status in ((0, 0, 0x10, 0), (10, 1, 0x12345678, 2), (7, 0xFF, 0x99, 1)):
        calls.clear()
        party_ret[0] = status
        write_packet(engine, pkt, struct.pack("<BBBI", 0x5D, action, flag, pid))
        got = engine.call(0x54C2A0, pkt, 7, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (status, [("gate", game), ("party", game, unit, action, pid, flag)]), (action, got, calls)
        cases += 1
    return cases


def check_0x5e(engine):
    """FUN_0054c300 (C->S 0x5e): size 6, FUN_0053fd10 gate, action <= 10, FUN_005a6000(..., 0), returns 0."""
    game = engine.alloc(0x100)
    unit = engine.alloc(0x100)
    pkt = engine.alloc(0x40)
    party_blocked = [0]
    calls = []

    def party_gate(machine):
        calls.append(("gate", machine.mu.reg_read(emu.UC_X86_REG_ECX)))
        return party_blocked[0]

    def party_act(machine):
        calls.append((
            "party",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            machine.arg(0),
            machine.arg(1),
            machine.arg(2),
        ))
        return 0x99

    engine.hook(0x53FD10, party_gate, 0)
    engine.hook(0x5A6000, party_act, 3)

    cases = 0
    for bad_size in (0, 5, 7):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBI", 0x5E, 1, 0x42))
        got = engine.call(0x54C300, pkt, bad_size, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (3, []), (bad_size, got, calls)
        cases += 1

    # Gate blocks -> returns 3.
    calls.clear()
    party_blocked[0] = 1
    write_packet(engine, pkt, struct.pack("<BBI", 0x5E, 1, 0x42))
    got = engine.call(0x54C300, pkt, 6, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (3, [("gate", game)]), (got, calls)
    cases += 1

    # Action > 10 -> returns 2.
    party_blocked[0] = 0
    for bad_act in (11, 255):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBI", 0x5E, bad_act, 0x42))
        got = engine.call(0x54C300, pkt, 6, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (2, [("gate", game)]), (bad_act, got, calls)
        cases += 1

    # Valid actions 0..10 pass flag = 0 and always return 0 (ignoring callee's 0x99).
    for action, pid in ((0, 0x10), (10, 0xABCDEF01)):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBI", 0x5E, action, pid))
        got = engine.call(0x54C300, pkt, 6, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (0, [("gate", game), ("party", game, unit, action, pid, 0)]), (action, got, calls)
        cases += 1
    return cases


def check_0x4b(engine):
    """FUN_0054c6d0 (C->S 0x4b): size 9, type < 6, self-player check, near check, flag 0x10000."""
    game = engine.alloc(0x100)
    unit = engine.alloc(0x100)
    other = engine.alloc(0x100)
    pkt = engine.alloc(0x40)
    found_unit = [0]
    is_near = [1]
    calls = []

    def lookup(machine):
        calls.append(("lookup", machine.mu.reg_read(emu.UC_X86_REG_ECX), machine.mu.reg_read(emu.UC_X86_REG_EDX), machine.arg(0)))
        return found_unit[0]

    def room_near(machine):
        calls.append(("near", machine.arg(0), machine.arg(1)))
        return is_near[0]

    def update_unit(machine):
        calls.append(("update", machine.arg(0)))
        return 0

    engine.hook(0x552F60, lookup, 1)
    engine.hook(0x65A590, room_near, 2)
    engine.hook(0x64C040, update_unit, 1)

    cases = 0
    for bad_size in (0, 5, 8, 10):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BII", 0x4B, 1, 0x55))
        got = engine.call(0x54C6D0, pkt, bad_size, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (3, []), (bad_size, got, calls)
        cases += 1

    for bad_type in (6, 7):
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BII", 0x4B, bad_type, 0x55))
        got = engine.call(0x54C6D0, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (2, []), (bad_type, got, calls)
        cases += 1

    # Player type 0 resolving to another unit -> returns 3.
    calls.clear()
    found_unit[0] = other
    write_packet(engine, pkt, struct.pack("<BII", 0x4B, 0, 0x55))
    got = engine.call(0x54C6D0, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (3, [("lookup", game, 0, 0x55)]), (got, calls)
    cases += 1

    # Non-player missing -> returns 1.
    calls.clear()
    found_unit[0] = 0
    write_packet(engine, pkt, struct.pack("<BII", 0x4B, 1, 0x55))
    got = engine.call(0x54C6D0, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (1, [("lookup", game, 1, 0x55)]), (got, calls)
    cases += 1

    # Found but not near -> returns 1, no update or flag write.
    calls.clear()
    found_unit[0] = other
    is_near[0] = 0
    engine.w32(other + 0xC8, 0x5)
    write_packet(engine, pkt, struct.pack("<BII", 0x4B, 1, 0x55))
    got = engine.call(0x54C6D0, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
    assert (got, calls) == (1, [("lookup", game, 1, 0x55), ("near", unit, other)]), (got, calls)
    assert engine.r32(other + 0xC8) == 0x5
    cases += 1

    # Near target (type 1 other and type 0 self) -> calls FUN_0064c040 and ORs 0x10000 at +0xc8.
    is_near[0] = 1
    for unit_type, target in ((0, unit), (1, other), (5, other)):
        calls.clear()
        found_unit[0] = target
        engine.w32(target + 0xC8, 0x1234)
        write_packet(engine, pkt, struct.pack("<BII", 0x4B, unit_type, 0x88))
        got = engine.call(0x54C6D0, pkt, 9, ecx=game, edx=unit, limit=CALL_LIMIT)
        assert (got, calls) == (
            0,
            [("lookup", game, unit_type, 0x88), ("near", unit, target), ("update", target)],
        ), (unit_type, got, calls)
        assert engine.r32(target + 0xC8) == 0x11234
        cases += 1
    return cases


CHECKS = (
    ("FUN_0054aad0", 0x54AAD0, check_0x16),
    ("FUN_0054b790", 0x54B790, check_0x2a),
    ("FUN_0054c2a0", 0x54C2A0, check_0x5d),
    ("FUN_0054c300", 0x54C300, check_0x5e),
    ("FUN_0054c6d0", 0x54C6D0, check_0x4b),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0054aad0": (
        (0x54AAD6, b"\x0d", b"\x0c"),
        (0x54AAEE, b"\x06", b"\x05"),
        (0x54AAD0, None, b"\xc2\x08\x00"),
    ),
    "FUN_0054b790": (
        (0x54B796, b"\x09", b"\x08"),
        (0x54B7F3, b"\x03", b"\x02"),
        (0x54B790, None, b"\xc2\x08\x00"),
    ),
    "FUN_0054c2a0": (
        (0x54C2A6, b"\x07", b"\x06"),
        (0x54C2CB, b"\x0a", b"\x09"),
        (0x54C2A0, None, b"\xc2\x08\x00"),
    ),
    "FUN_0054c300": (
        (0x54C306, b"\x06", b"\x07"),
        (0x54C32A, b"\x0a", b"\x09"),
        (0x54C300, None, b"\xc2\x08\x00"),
    ),
    "FUN_0054c6d0": (
        (0x54C6D6, b"\x09", b"\x08"),
        (0x54C6EF, b"\x06", b"\x05"),
        (0x54C746, b"\x01", b"\x02"),
        (0x54C6D0, None, b"\xc2\x08\x00"),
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
