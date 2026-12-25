# SPDX-License-Identifier: GPL-3.0-or-later
"""Run five game.exe 1.14d game-state memory helpers on synthetic state.

# gaps-runs: 00451850 00534800 00534840 00534880 00534970

    uv run python state_memory_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_00451850 (ret 0): walks the linked list at DAT_007a2760 (next at
  +0x1f48), freeing each node via FUN_0040b3c0(ecx=node, edx=0x6d5f04, 0x120,
  0); leaves DAT_007a2760 unchanged.
- FUN_00534800 (ECX = game, EDX = unit, ret 0): looks up player data via
  FUN_006221a0(unit); if non-null, fills +0x60..+0x68 with 3 calls to
  FUN_00572560(game) and zeroes +0x6c.
- FUN_00534840 (EBX = pdata, EDI = game, ret 0): walks pdata+0x98 (next at
  +0x10), freeing each node via FUN_0040b480(ecx=game+0x1c, edx=node,
  0x6e0a1c, 0x2b, 0), and clears pdata+0x98 = 0.
- FUN_00534880 (ECX = game, EDX = unit, ret 0): looks up player data via
  FUN_006221a0(unit); if non-null, calls FUN_00534840 for real, then calls
  FUN_00572620(game, slot) and zeroes each of the 3 slots at +0x60..+0x68.
- FUN_00534970 (EAX = player_unit, EBX = game, ret 0): walks corpse list from
  FUN_0063d570(*(unit+0x60)) via FUN_0063d610; for each node resolves id via
  FUN_0063d630, looks up player unit via FUN_00552f60(game, 0, id), removes
  from room via FUN_0061a270 if FUN_00620bb0(corpse) != 0, and frees via
  FUN_00555600(game, corpse).

Hooked, not claimed: FUN_0040b3c0, FUN_0040b480, FUN_006221a0, FUN_00572560,
FUN_00572620, FUN_0063d570, FUN_0063d610, FUN_0063d630, FUN_00552f60,
FUN_00620bb0, FUN_0061a270, FUN_00555600. Their arguments and order are
recorded and asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("state_memory_helpers.py requires assertions; do not use python -O")

CLIENT_LIST_HEAD = 0x7A2760
CLIENT_SRC_STR = 0x6D5F04
PLAYER_SRC_STR = 0x6E0A1C
CALL_LIMIT = 100000


def call_checked(engine, address, **kwargs):
    """Run engine.call and assert that execution returned to RET_MAGIC rather than hitting CALL_LIMIT."""
    result = engine.call(address, limit=CALL_LIMIT, **kwargs)
    eip = engine.mu.reg_read(emu.UC_X86_REG_EIP)
    assert eip == emu.RET_MAGIC, f"call to {address:08x} did not return: stopped at {eip:08x}"
    return result


def check_client_list_free(engine):
    """FUN_00451850: walks DAT_007a2760 (+0x1f48 links) calling FUN_0040b3c0(..., 0x120, 0)."""
    freed = []
    engine.hook(
        0x40B3C0,
        lambda m: (
            freed.append((
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
                m.arg(1),
            )),
            0,
        )[1],
        2,
    )

    cases = 0
    # 1. Empty list -> no frees.
    freed.clear()
    engine.w32(CLIENT_LIST_HEAD, 0)
    call_checked(engine, 0x451850)
    assert freed == []
    cases += 1

    # 2. Two-node chain -> frees node1 then node2 with line 0x120.
    node1 = engine.alloc(0x1F50)
    node2 = engine.alloc(0x1F50)
    engine.w32(node1 + 0x1F48, node2)
    engine.w32(node2 + 0x1F48, 0)
    engine.w32(CLIENT_LIST_HEAD, node1)
    freed.clear()
    call_checked(engine, 0x451850)
    assert freed == [
        (node1, CLIENT_SRC_STR, 0x120, 0),
        (node2, CLIENT_SRC_STR, 0x120, 0),
    ], freed
    cases += 1
    return cases


def check_npc_flags_alloc(engine):
    """FUN_00534800: null pdata is a no-op; non-null allocates 3 slots at +0x60..+0x68 and zeroes +0x6c."""
    pdata = engine.alloc(0xA0)
    pdata_ret = [0]
    alloc_vals = iter((0x20001001, 0x20001002, 0x20001003))
    calls = []

    engine.hook(0x6221A0, lambda m: (calls.append(("pdata", m.arg(0))), pdata_ret[0])[1], 1)
    engine.hook(
        0x572560,
        lambda m: (calls.append(("alloc", m.mu.reg_read(emu.UC_X86_REG_ECX))), next(alloc_vals))[1],
        0,
    )

    cases = 0
    # 1. Null player data -> no allocations.
    calls.clear()
    pdata_ret[0] = 0
    call_checked(engine, 0x534800, ecx=0x30001000, edx=0x30002000)
    assert calls == [("pdata", 0x30002000)]
    cases += 1

    # 2. Non-null player data -> 3 allocations stored at +0x60/+0x64/+0x68 and +0x6c = 0.
    calls.clear()
    pdata_ret[0] = pdata
    engine.w32(pdata + 0x6C, 0xDEADBEEF)
    call_checked(engine, 0x534800, ecx=0x30001000, edx=0x30002000)
    assert calls == [
        ("pdata", 0x30002000),
        ("alloc", 0x30001000),
        ("alloc", 0x30001000),
        ("alloc", 0x30001000),
    ], calls
    assert (engine.r32(pdata + 0x60), engine.r32(pdata + 0x64), engine.r32(pdata + 0x68), engine.r32(pdata + 0x6C)) == (
        0x20001001,
        0x20001002,
        0x20001003,
        0,
    )
    cases += 1
    return cases


def check_player_list_free(engine):
    """FUN_00534840: walks pdata+0x98 (+0x10 links), frees via FUN_0040b480(pool, node, ..., 0x2b, 0), clears head."""
    game = engine.alloc(0x40)
    pdata = engine.alloc(0xA0)
    engine.w32(game + 0x1C, 0x4000001C)
    freed = []
    engine.hook(
        0x40B480,
        lambda m: (
            freed.append((
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
                m.arg(1),
                m.arg(2),
            )),
            0,
        )[1],
        3,
    )

    cases = 0
    # 1. Empty list -> no frees, +0x98 stays 0.
    freed.clear()
    engine.w32(pdata + 0x98, 0)
    call_checked(engine, 0x534840, regs={"ebx": pdata, "edi": game})
    assert freed == [] and engine.r32(pdata + 0x98) == 0
    cases += 1

    # 2. Two-node chain -> frees node1, node2, then clears pdata+0x98.
    node1 = engine.alloc(0x20)
    node2 = engine.alloc(0x20)
    engine.w32(node1 + 0x10, node2)
    engine.w32(node2 + 0x10, 0)
    engine.w32(pdata + 0x98, node1)
    freed.clear()
    call_checked(engine, 0x534840, regs={"ebx": pdata, "edi": game})
    assert freed == [
        (0x4000001C, node1, PLAYER_SRC_STR, 0x2B, 0),
        (0x4000001C, node2, PLAYER_SRC_STR, 0x2B, 0),
    ], freed
    assert engine.r32(pdata + 0x98) == 0
    cases += 1
    return cases


def check_player_data_free3(engine):
    """FUN_00534880: runs real FUN_00534840 then frees and zeroes 3 slots at +0x60..+0x68."""
    game = engine.alloc(0x40)
    pdata = engine.alloc(0xA0)
    node = engine.alloc(0x20)
    engine.w32(game + 0x1C, 0x4000002C)
    pdata_ret = [0]
    calls = []

    engine.hook(0x6221A0, lambda m: (calls.append(("pdata", m.arg(0))), pdata_ret[0])[1], 1)
    engine.hook(
        0x40B480,
        lambda m: (calls.append(("pool_free", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        3,
    )
    engine.hook(
        0x572620,
        lambda m: (calls.append(("intro_free", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )

    cases = 0
    # 1. Null pdata -> no frees.
    calls.clear()
    pdata_ret[0] = 0
    call_checked(engine, 0x534880, ecx=game, edx=0x30005000)
    assert calls == [("pdata", 0x30005000)]
    cases += 1

    # 2. Non-null pdata with 1 list node and 3 intro records -> frees list node, then 3 intros, zeroes all.
    calls.clear()
    pdata_ret[0] = pdata
    engine.w32(node + 0x10, 0)
    engine.w32(pdata + 0x98, node)
    engine.w32(pdata + 0x60, 0x111)
    engine.w32(pdata + 0x64, 0x222)
    engine.w32(pdata + 0x68, 0x333)
    call_checked(engine, 0x534880, ecx=game, edx=0x30005000)
    assert calls == [
        ("pdata", 0x30005000),
        ("pool_free", 0x4000002C, node),
        ("intro_free", game, 0x111),
        ("intro_free", game, 0x222),
        ("intro_free", game, 0x333),
    ], calls
    assert (engine.r32(pdata + 0x98), engine.r32(pdata + 0x60), engine.r32(pdata + 0x64), engine.r32(pdata + 0x68)) == (
        0,
        0,
        0,
        0,
    )
    cases += 1
    return cases


def check_corpses_free(engine):
    """FUN_00534970: walks corpse nodes, removes found corpses with rooms via FUN_0061a270, frees via FUN_00555600."""
    player = engine.alloc(0x80)
    engine.w32(player + 0x60, 0x50000060)
    corpse_in_room = engine.alloc(0x20)
    engine.w32(corpse_in_room + 0x00, 0)
    engine.w32(corpse_in_room + 0x0C, 0xAA)
    corpse_no_room = engine.alloc(0x20)
    engine.w32(corpse_no_room + 0x00, 0)
    engine.w32(corpse_no_room + 0x0C, 0xBB)

    # 3 corpse nodes: node1 -> in room, node2 -> missing unit, node3 -> no room.
    next_map = {0x6001: 0x6002, 0x6002: 0x6003, 0x6003: 0}
    id_map = {0x6001: 0xAA, 0x6002: 0xCC, 0x6003: 0xBB}
    unit_map = {0xAA: corpse_in_room, 0xCC: 0, 0xBB: corpse_no_room}
    room_map = {corpse_in_room: 0x70001000, corpse_no_room: 0}
    first_node = [0]
    calls = []

    engine.hook(0x63D570, lambda m: (calls.append(("first", m.arg(0))), first_node[0])[1], 1)
    engine.hook(0x63D610, lambda m: next_map[m.arg(0)], 1)
    engine.hook(0x63D630, lambda m: id_map[m.arg(0)], 1)
    engine.hook(
        0x552F60,
        lambda m: (
            calls.append(("find", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX), m.arg(0))),
            unit_map[m.arg(0)],
        )[1],
        1,
    )
    engine.hook(0x620BB0, lambda m: room_map[m.arg(0)], 1)
    engine.hook(0x61A270, lambda m: (calls.append(("room_del", m.arg(0), m.arg(1), m.arg(2))), 0)[1], 3)
    engine.hook(
        0x555600,
        lambda m: (calls.append(("unit_free", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )

    cases = 0
    # 1. No corpses -> returns immediately.
    calls.clear()
    first_node[0] = 0
    call_checked(engine, 0x534970, regs={"eax": player, "ebx": 0x30009000})
    assert calls == [("first", 0x50000060)]
    cases += 1

    # 2. Three corpse nodes covering in-room, missing, and no-room paths.
    calls.clear()
    first_node[0] = 0x6001
    call_checked(engine, 0x534970, regs={"eax": player, "ebx": 0x30009000})
    assert calls == [
        ("first", 0x50000060),
        ("find", 0x30009000, 0, 0xAA),
        ("room_del", 0x70001000, 0, 0xAA),
        ("unit_free", 0x30009000, corpse_in_room),
        ("find", 0x30009000, 0, 0xCC),
        ("find", 0x30009000, 0, 0xBB),
        ("unit_free", 0x30009000, corpse_no_room),
    ], calls
    cases += 1
    return cases


CHECKS = (
    ("FUN_00451850", 0x451850, check_client_list_free),
    ("FUN_00534800", 0x534800, check_npc_flags_alloc),
    ("FUN_00534840", 0x534840, check_player_list_free),
    ("FUN_00534880", 0x534880, check_player_data_free3),
    ("FUN_00534970", 0x534970, check_corpses_free),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00451850": (
        (0x45186B, b"\x20\x01", b"\x21\x01"),
        (0x451850, None, b"\xc3"),
    ),
    "FUN_00534800": (
        (0x53481A, b"\x03", b"\x02"),
        (0x534800, None, b"\xc3"),
    ),
    "FUN_00534840": (
        (0x534859, b"\x2b", b"\x2c"),
        (0x534840, None, b"\xc3"),
    ),
    "FUN_00534880": (
        (0x53489A, b"\x03", b"\x02"),
        (0x534880, None, b"\xc3"),
    ),
    "FUN_00534970": (
        (0x534972, b"\x60", b"\x64"),
        (0x534970, None, b"\xc3"),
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
