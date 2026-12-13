# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005fd350 (where a nest's young can come out) run in Game.exe against d2d's nest_spot_free.

    D2_MPQ_DIR=... uv run python nest_spot.py            # run the cases, check the hooks' arguments
    D2_MPQ_DIR=... uv run python nest_spot.py --dump     # the C++ cases for tests/nest_spot_cases.inc

The real function runs. Hooked (answers outside the claim): the room holding a point (FUN_00463740: a room or none)
and the collision test (FUN_0064d9b0: the spot is blocked or not). The hooks assert what the function asks:
one room lookup and one collision test at the BaseId's own spot (crownest 0xce 3 below, sarcophagus 0xe4 2 below,
Vile Mother 0x12a the spot itself unless the flag is set, 0x14e 2 up and left, 0x210 2 right and 4 below), the
collision test with size 2 and mask 0x3c01 (0x1c0 for 0x14e). Any other BaseId, or a class outside the table, is free
without asking (a class outside the table, a BaseId past it). A case is `base x y flag in_room blocked want`.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC = 0x5FD350
ADDR_TABLES = 0x744304
ROW_STRIDE = 0x1A8
ROWS = 0x300
# BaseId: (dx, dy, mask) of its spot; None when the flag frees it.
SPOTS = {0xCE: (0, 3, 0x3C01), 0xE4: (0, 2, 0x3C01), 0x12A: (0, 0, 0x3C01), 0x14E: (-2, -2, 0x1C0), 0x210: (2, 4, 0x3C01)}
OTHERS = (0x00, 0x01, 0x80, 0xCD, 0xCF, 0xE3, 0x129, 0x14D, 0x211, 0x2FF, 0x300, 0x400)   # the last two past the table


def signed(value):
    return value - (1 << 32) if value >> 31 else value


def want(base, in_room, blocked, flag):
    """What the function's code answers (the claim): free unless its spot is out of rooms or blocked."""
    if base not in SPOTS or (base == 0x12A and flag):
        return 1
    return int(in_room and not blocked)


def make_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        base = rng.choice(list(SPOTS) * 3 + list(OTHERS))
        flag = int(rng.random() < 0.3)
        in_room = rng.random() < 0.7
        blocked = rng.random() < 0.4
        dx, dy, _mask = SPOTS.get(base, (0, 0, 0x3C01))
        dest_x, dest_y = (rng.randint(3, 70), rng.randint(3, 70)) if in_room else (rng.choice((-3, 76, 90)), rng.randint(3, 70))
        cases.append((base, dest_x - dx, dest_y - dy, flag, int(in_room), int(blocked)))
    return cases


def main():
    dump = "--dump" in sys.argv
    machine = emu.Emu()
    tables = machine.alloc(0x1000)
    rows = machine.alloc(ROWS * ROW_STRIDE)
    view = machine.view("data_tables", tables)
    view.monstats = rows
    view.spawn_class_count = ROWS
    machine.w32(ADDR_TABLES, tables)
    caster_room, spot_room = machine.alloc(0x80), machine.alloc(0x80)
    cur = {}

    def find_room(em):
        room, at_x, at_y = em.mu.reg_read(UC_X86_REG_ECX), signed(em.mu.reg_read(UC_X86_REG_EDX)), signed(em.arg(0))
        assert room == caster_room
        assert (at_x, at_y) == cur["spot"], f"room asked at {(at_x, at_y)}, not {cur['spot']}"
        cur["asked_room"] = cur.get("asked_room", 0) + 1
        return spot_room if cur["in_room"] else 0

    def collide(em):
        room, at_x, at_y, size, mask = em.arg(0), signed(em.arg(1)), signed(em.arg(2)), em.arg(3), em.arg(4)
        assert room == spot_room and size == 2 and mask == cur["mask"], f"collision test {(hex(room), size, hex(mask))}"
        assert (at_x, at_y) == cur["spot"], f"collision asked at {(at_x, at_y)}, not {cur['spot']}"
        cur["asked_collision"] = cur.get("asked_collision", 0) + 1
        return cur["blocked"]

    machine.hook(0x463740, find_room, 1)
    machine.hook(0x64D9B0, collide, 5)
    bad = 0
    cases = make_cases(3000, 20261209) + [(0xCE, 20, 20, 0, 1, 0), (0x12A, 20, 20, 1, 0, 1), (0x12A, 20, 20, 0, 1, 1)]
    for index, (base, x, y, flag, in_room, blocked) in enumerate(cases):
        class_index = index % ROWS
        machine.view("monstats_spawn", rows + class_index * ROW_STRIDE).base_id = base
        dx, dy, mask = SPOTS.get(base, (0, 0, 0x3C01))
        cur.clear()
        cur.update(spot=(x + dx, y + dy), in_room=in_room, blocked=blocked, mask=mask)
        got = machine.call(FUNC, x, y, flag, ecx=class_index, edx=caster_room) & 0xFF
        expected = want(base, in_room, blocked, flag)
        asks = (cur.get("asked_room", 0), cur.get("asked_collision", 0))
        expected_asks = (0, 0) if base not in SPOTS or (base == 0x12A and flag) else (1, 1 if in_room else 0)
        if got != expected or asks != expected_asks:
            bad += 1
            print(f"MISMATCH {(base, x, y, flag, in_room, blocked)}: got {got} asks {asks}, want {expected} asks {expected_asks}", file=sys.stderr)
        if dump:
            print(f'"{base} {x} {y} {flag} {in_room} {blocked} {got}",')
    # A class outside the table is free without a question.
    for class_index in (-1, ROWS, ROWS + 5):
        cur.clear()
        got = machine.call(FUNC, 10, 10, 0, ecx=class_index & 0xFFFFFFFF, edx=caster_room) & 0xFF
        if got != 1 or cur.get("asked_room"):
            bad += 1
            print(f"MISMATCH class {class_index}: got {got}", file=sys.stderr)
    if bad:
        sys.exit(1)
    if not dump:
        print(f"ok: {len(cases)} FUN_005fd350 cases and 3 out-of-table classes, 0 differ")


if __name__ == "__main__":
    main()
