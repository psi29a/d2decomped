# SPDX-License-Identifier: GPL-3.0-or-later
"""Run five game.exe 1.14d PetType and GAME/RosterPets.cpp helpers in Unicorn.

    uv run python roster_pet_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_00478a20 (ECX = row_index, ret 0): bounds-checked PetType.txt row lookup;
  returns [tables+0xbe8] + row_index * 0xe0 when 0 <= row_index < [tables+0xbf0]
  (tables = [0x744304]), else 0 (negative indices short-circuit before reading
  [0x744304]).
- FUN_00478a50 (void, ret 0): frees every node in the client roster-pet list
  DAT_007bb5bc (next at +0x30) via FUN_0040b3c0(ECX=node, EDX=0x6d7250,
  line=0x2f, flags=0) and clears DAT_007bb5bc to 0.
- FUN_00478ab0 (EDX = pet_id, ret 0): unlinks and frees the first node in
  DAT_007bb5bc with PetType dword +4 == 7 (merc) and pet id +8 == pet_id via
  FUN_0040b3c0(ECX=node, EDX=0x6d7250, line=0x59, flags=0).
- FUN_00478e40 (ECX = pet_id, ret 0): returns node + 0x24 for the first node in
  DAT_007bb5bc with +8 == pet_id, else 0.
- FUN_00478f70 (ECX = owner_unit, ret 0): takes owner_id = -1 when owner_unit
  is null else [owner_unit+0xc]; returns 1 if any node in DAT_007bb5bc has
  +0xc == owner_id, else 0.

Hooked, not claimed: FUN_0040b3c0 (memory free) in FUN_00478a50 and
FUN_00478ab0. FUN_00478a20, FUN_00478e40 and FUN_00478f70 have no callees.
d2d is not compared.
"""
import argparse
import sys

import emu
from unicorn import UC_HOOK_MEM_READ
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

if not __debug__:
    sys.exit("roster_pet_helpers.py requires assertions; do not use python -O")

DATA_TABLES_PTR = 0x744304
PET_TYPE_BASE_OFF = 0xBE8
PET_TYPE_COUNT_OFF = 0xBF0
PET_TYPE_STRIDE = 0xE0

ROSTER_PETS_HEAD = 0x7BB5BC
ROSTER_PETS_SRC_STR = 0x6D7250
NODE_SIZE = 0x34
CALL_LIMIT = 200000


def make_node(engine, pet_type, pet_id, owner_id, next_ptr=0):
    """Allocate one 0x34-byte RosterPets node."""
    node = engine.alloc(NODE_SIZE)
    engine.w32(node + 0x00, 0)
    engine.w32(node + 0x04, pet_type & 0xFFFFFFFF)
    engine.w32(node + 0x08, pet_id & 0xFFFFFFFF)
    engine.w32(node + 0x0C, owner_id & 0xFFFFFFFF)
    engine.w32(node + 0x30, next_ptr)
    return node


def call_native(engine, addr, *args, **kwargs):
    """Run one native function and require it to reach emu.RET_MAGIC."""
    got = engine.call(addr, *args, limit=CALL_LIMIT, **kwargs)
    eip = engine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise RuntimeError(f"call {addr:#x} stopped at {eip:#x} before RET_MAGIC")
    return got


def hook_free(engine, log):
    """Hook FUN_0040b3c0(ECX=ptr, EDX=src_file, stack0=line, stack1=flags), ret 8."""
    def on_free(machine):
        log.append((
            machine.mu.reg_read(UC_X86_REG_ECX),
            machine.mu.reg_read(UC_X86_REG_EDX),
            machine.arg(0),
            machine.arg(1),
        ))
        return 1

    engine.hook(0x40B3C0, on_free, 2)


def check_pettype_row(engine):
    """FUN_00478a20: signed 0 <= index < [tables+0xbf0] -> [tables+0xbe8] + index*0xe0, else 0."""
    cases = 0
    tables = engine.alloc(0xC00)
    pet_base = 0x24001000
    engine.w32(DATA_TABLES_PTR, tables)
    engine.w32(tables + PET_TYPE_BASE_OFF, pet_base)

    # Empty table: index 0 is out of range.
    engine.w32(tables + PET_TYPE_COUNT_OFF, 0)
    assert call_native(engine, 0x478A20, ecx=0) == 0
    cases += 1

    # Populated table (20 rows, matching stock PetType.txt count).
    count = 20
    engine.w32(tables + PET_TYPE_COUNT_OFF, count)
    table_reads = []
    read_hook = engine.mu.hook_add(
        UC_HOOK_MEM_READ,
        lambda _mu, _access, addr, size, _val, _data: table_reads.append((addr, size)),
        begin=DATA_TABLES_PTR,
        end=DATA_TABLES_PTR + 3,
    )
    try:
        for bad in (-1, -17, -0x80000000):
            table_reads.clear()
            got = call_native(engine, 0x478A20, ecx=bad & 0xFFFFFFFF)
            assert got == 0 and not table_reads, (bad, hex(got), table_reads)
            cases += 1
    finally:
        engine.mu.hook_del(read_hook)

    for idx in (0, 1, 7, 15, count - 1):
        got = call_native(engine, 0x478A20, ecx=idx)
        assert got == pet_base + idx * PET_TYPE_STRIDE, (idx, hex(got))
        cases += 1

    for idx in (count, count + 1, 0x7FFFFFFF):
        got = call_native(engine, 0x478A20, ecx=idx)
        assert got == 0, (idx, hex(got))
        cases += 1

    return cases


def check_roster_pets_free_all(engine):
    """FUN_00478a50: walks DAT_007bb5bc (+0x30), frees each node (line 0x2f, flags 0), clears head."""
    freed = []
    hook_free(engine, freed)
    cases = 0

    # 1. Empty list: no frees, head remains 0.
    engine.w32(ROSTER_PETS_HEAD, 0)
    freed.clear()
    call_native(engine, 0x478A50)
    assert freed == [] and engine.r32(ROSTER_PETS_HEAD) == 0
    cases += 1

    # 2. Single node.
    node0 = make_node(engine, 7, 101, 1, 0)
    engine.w32(ROSTER_PETS_HEAD, node0)
    freed.clear()
    call_native(engine, 0x478A50)
    assert freed == [(node0, ROSTER_PETS_SRC_STR, 0x2F, 0)]
    assert engine.r32(ROSTER_PETS_HEAD) == 0
    cases += 1

    # 3. Three nodes freed in head-to-tail order.
    node2 = make_node(engine, 3, 203, 2, 0)
    node1 = make_node(engine, 7, 202, 2, node2)
    node0 = make_node(engine, 11, 201, 1, node1)
    engine.w32(ROSTER_PETS_HEAD, node0)
    freed.clear()
    call_native(engine, 0x478A50)
    assert freed == [
        (node0, ROSTER_PETS_SRC_STR, 0x2F, 0),
        (node1, ROSTER_PETS_SRC_STR, 0x2F, 0),
        (node2, ROSTER_PETS_SRC_STR, 0x2F, 0),
    ]
    assert engine.r32(ROSTER_PETS_HEAD) == 0
    cases += 1

    return cases


def check_roster_pets_remove_merc(engine):
    """FUN_00478ab0: unlinks and frees first node with +4 == 7 and +8 == EDX (line 0x59, flags 0)."""
    freed = []
    hook_free(engine, freed)
    cases = 0

    # 1. Empty list: no-op.
    engine.w32(ROSTER_PETS_HEAD, 0)
    freed.clear()
    call_native(engine, 0x478AB0, edx=42)
    assert freed == [] and engine.r32(ROSTER_PETS_HEAD) == 0
    cases += 1

    # 2. Same pet_id with PetType != 7, or PetType == 7 with different pet_id: untouched.
    node1 = make_node(engine, 7, 99, 1, 0)
    node0 = make_node(engine, 6, 42, 1, node1)
    engine.w32(ROSTER_PETS_HEAD, node0)
    freed.clear()
    call_native(engine, 0x478AB0, edx=42)
    assert freed == [] and engine.r32(ROSTER_PETS_HEAD) == node0
    assert engine.r32(node0 + 0x30) == node1
    cases += 1

    # 3. Head match: head advances to next, node0 freed at line 0x59.
    node1 = make_node(engine, 7, 77, 1, 0)
    node0 = make_node(engine, 7, 55, 1, node1)
    engine.w32(ROSTER_PETS_HEAD, node0)
    freed.clear()
    call_native(engine, 0x478AB0, edx=55)
    assert freed == [(node0, ROSTER_PETS_SRC_STR, 0x59, 0)]
    assert engine.r32(ROSTER_PETS_HEAD) == node1
    cases += 1

    # 4. Middle match with a later duplicate: only first match unlinked and freed.
    node2 = make_node(engine, 7, 88, 2, 0)
    node1 = make_node(engine, 7, 88, 1, node2)
    node0 = make_node(engine, 11, 88, 1, node1)
    engine.w32(ROSTER_PETS_HEAD, node0)
    freed.clear()
    call_native(engine, 0x478AB0, edx=88)
    assert freed == [(node1, ROSTER_PETS_SRC_STR, 0x59, 0)]
    assert engine.r32(ROSTER_PETS_HEAD) == node0
    assert engine.r32(node0 + 0x30) == node2
    assert engine.r32(node2 + 0x30) == 0
    cases += 1

    return cases


def check_roster_pet_data_by_id(engine):
    """FUN_00478e40: returns node + 0x24 for first node with +8 == ECX, else 0."""
    cases = 0

    # 1. Empty list.
    engine.w32(ROSTER_PETS_HEAD, 0)
    assert call_native(engine, 0x478E40, ecx=10) == 0
    cases += 1

    node2 = make_node(engine, 15, 300, 2, 0)
    node1 = make_node(engine, 7, 200, 1, node2)
    node0 = make_node(engine, 3, 100, 1, node1)
    engine.w32(ROSTER_PETS_HEAD, node0)

    # 2. Miss, head match, middle match, tail match.
    for pet_id, want in ((999, 0), (100, node0 + 0x24), (200, node1 + 0x24), (300, node2 + 0x24)):
        got = call_native(engine, 0x478E40, ecx=pet_id)
        assert got == want, (pet_id, hex(got), hex(want))
        cases += 1

    return cases


def check_owner_has_pet(engine):
    """FUN_00478f70: owner_id = -1 if unit == 0 else [unit+0xc]; 1 if any node has +0xc == owner_id."""
    cases = 0
    unit_a = engine.alloc(0x10)
    unit_b = engine.alloc(0x10)
    engine.w32(unit_a + 0x0C, 50)
    engine.w32(unit_b + 0x0C, 99)

    # 1. Empty list with non-null and null units.
    engine.w32(ROSTER_PETS_HEAD, 0)
    assert call_native(engine, 0x478F70, ecx=unit_a) == 0
    assert call_native(engine, 0x478F70, ecx=0) == 0
    cases += 2

    # 2. List with owner ids 0 and 50: unit_a matches, unit_b and null unit (-1) miss.
    node1 = make_node(engine, 7, 20, 50, 0)
    node0 = make_node(engine, 3, 10, 0, node1)
    engine.w32(ROSTER_PETS_HEAD, node0)
    assert call_native(engine, 0x478F70, ecx=unit_a) == 1
    assert call_native(engine, 0x478F70, ecx=unit_b) == 0
    assert call_native(engine, 0x478F70, ecx=0) == 0
    cases += 3

    # 3. Null unit matches a node whose owner id is -1 (0xffffffff).
    node_neg = make_node(engine, 7, 30, -1, node0)
    engine.w32(ROSTER_PETS_HEAD, node_neg)
    assert call_native(engine, 0x478F70, ecx=0) == 1
    cases += 1

    return cases


CHECKS = (
    ("FUN_00478a20", 0x478A20, check_pettype_row),
    ("FUN_00478a50", 0x478A50, check_roster_pets_free_all),
    ("FUN_00478ab0", 0x478AB0, check_roster_pets_remove_merc),
    ("FUN_00478e40", 0x478E40, check_roster_pet_data_by_id),
    ("FUN_00478f70", 0x478F70, check_owner_has_pet),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00478a20": (
        (0x478A24, b"\x7c", b"\x7d"),
        (0x478A32, b"\x7d", b"\x7f"),
        (0x478A36, b"\xe0", b"\xe4"),
        (0x478A20, None, b"\x33\xc0\xc3"),
    ),
    "FUN_00478a50": (
        (0x478A66, b"\x2f", b"\x30"),
        (0x478A75, b"\x75\xe9", b"\x90\x90"),
        (0x478A50, None, b"\xc3"),
    ),
    "FUN_00478ab0": (
        (0x478AC3, b"\x07", b"\x06"),
        (0x478AE2, b"\x59", b"\x5a"),
        (0x478AF4, b"\x59", b"\x5a"),
        (0x478AB0, None, b"\xc3"),
    ),
    "FUN_00478e40": (
        (0x478E61, b"\x24", b"\x20"),
        (0x478E40, None, b"\x33\xc0\xc3"),
    ),
    "FUN_00478f70": (
        (0x478F7B, b"\xff", b"\x00"),
        (0x478F95, b"\x01", b"\x00"),
        (0x478F70, None, b"\x33\xc0\xc3"),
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
