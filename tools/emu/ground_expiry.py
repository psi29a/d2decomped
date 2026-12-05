# SPDX-License-Identifier: GPL-3.0-or-later
"""A ground item's time, as the oracle: FUN_00558a10, FUN_0052d310, FUN_00558b90, FUN_00542ac0, FUN_00541ac0 with FUN_00541990.

    uv run python ground_expiry.py gen 50000 3 > cases.tsv
    uv run python ground_expiry.py game cases.tsv > g.txt     # each case line + game.exe's answer
    ../../build/tests/test_ground_expiry g.txt | diff g.txt -
    uv run python ground_expiry.py gen 2000 1 > f.tsv          # the fixture test_ground_expiry checks
    uv run python ground_expiry.py game f.tsv > fg.txt
    uv run python ground_expiry.py inc fg.txt > ../../tests/ground_expiry_cases.inc
    uv run python ground_expiry.py coverage cases.tsv          # instructions of the bodies never reached

What the run shows (gen 50000 3): rules::ground_deadline, ground_sweep_frame,
ground_due, asleep_due and ground_wake match game.exe on all 50000 cases,
the 32-bit range of the frame and the deadline included. `coverage` lists
what one record a case can't reach: FUN_00542ac0's walk to a second node
(0x542ae0) and its unlink behind an earlier record (0x542b05), and
FUN_00541990's items inside the item (0x541a0e..0x541abb, a socketed
item's contents, and its fatal line 0x10c); not claimed here.

A case line is `id fn quest quality type coins sock deadline frame`; the
game's frame (game +0xa8) is `frame` in every one:
- fn 1 runs FUN_00558a10 (ECX game, EDX item). quest is FUN_00628cd0's
  answer, quality FUN_00627e70's, type FUN_0062b400's (4 gold), coins
  FUN_00625480's for stat 0xe, sock FUN_00629bb0's for type 0x35 (through
  FUN_0062beb0, run for real). The answer is EAX, the deadline.
- fn 2 runs FUN_0052d310 (EDI game): the answer is 1 when it called
  FUN_00558b90 then FUN_00542ac0 for acts 0..4 in turn (ECX game, EDX
  act), 0 when it called neither.
- fn 3 runs FUN_00558b90 (ECX game, EDX act 2) on one room holding one unit
  of unit type `type` whose data +0x24 is `deadline`: 1 when it took it
  (FUN_00555600 called for it, after FUN_005538d0, with unit flag 2
  cleared), 0 when it left it (nothing called).
- fn 4 runs FUN_00542ac0 (ECX game, EDX act 3) on one inactive node
  holding one item record with `deadline` at +4: 1 when it freed it
  (FUN_0040b480, line 0x723, the node's list emptied), 0 when it kept it.
- fn 5 runs FUN_00541ac0 (EAX the record, EBX game, the room on the stack)
  with FUN_00541990 run for real (FUN_0062e410 and FUN_00558cb0 hooked:
  an item with no items inside): `kept deadline`, kept 1 with the made
  unit's data +0x24, or 0 0 when the record was only freed.
The answer is two numbers after the case line. d2d's side is
rules::ground_* (tests/test_ground_expiry.cpp).
"""
import random
import sys

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

BODIES = {0x558A10: 134, 0x52D310: 49, 0x558B90: 180, 0x542AC0: 119, 0x541AC0: 76, 0x541990: 299}
U32 = 0xFFFFFFFF


def gen(count, seed):
    """Random cases, the frame and deadline over the whole 32-bit range and round each test's edge."""
    rng = random.Random(seed)
    for case in range(count):
        fn = rng.randint(1, 5)
        frame = rng.choice((rng.getrandbits(32), rng.randint(0, 2_000_000), rng.choice((0, 1, 1499, 1500, 1501, 3000, 0x7FFFFFFF, 0x80000000,
                                                                                          0xFFFFFFFF, 0xFFFFFA24, 0x7FFFFDC4))))
        deadline = rng.choice((0, rng.getrandbits(32), (frame + rng.randint(-3, 3)) & U32, (frame + 15000 + rng.randint(-3, 3)) & U32,
                               rng.randint(1, 3_000_000)))
        quest = int(rng.random() < 0.15)
        quality = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, -1, rng.randint(-50, 50)))
        item_type = rng.choice((4, 4, 0, 3, 5, rng.randint(0, 100)))
        coins = rng.choice((9999, 10000, 10001, 0, -1, rng.randint(-(1 << 31), (1 << 31) - 1), rng.randint(0, 2_000_000)))
        sock = int(rng.random() < 0.4)
        if fn == 3:
            item_type = rng.choice((4, 4, 4, 0, 1, 2, 3, 5))
        print(case, fn, quest, quality, item_type, coins, sock, deadline, frame)


def rig(gate):
    """game.exe with the callees hooked; returns the machine, the game record and the call log.
    `gate`: the machine for fn 2, the two sweeps hooked (the others run FUN_00558b90 for real)."""
    machine = emu.Emu()
    game = machine.alloc(0x200)
    state, calls = {}, []

    machine.hook(0x628CD0, lambda current: state["quest"], 1)
    machine.hook(0x627E70, lambda current: state["quality"] & U32, 1)
    machine.hook(0x62B400, lambda current: state["type"], 1)

    def stat(current):
        """Stat 0xe of the item: the coins."""
        calls.append(("stat", current.arg(0), current.arg(1), current.arg(2)))
        return state["coins"] & U32

    def type_test(current):
        """FUN_00629bb0: the item and type 0x35, as FUN_0062beb0 passes them."""
        calls.append(("type", current.arg(0), current.arg(1)))
        return state["sock"]

    machine.hook(0x625480, stat, 3)
    machine.hook(0x629BB0, type_test, 2)

    def sweep(name):
        def hooked(current):
            calls.append((name, current.mu.reg_read(UC_X86_REG_ECX), current.mu.reg_read(UC_X86_REG_EDX)))
            return 0
        return hooked

    if gate:
        machine.hook(0x558B90, sweep("awake"), 0)
        machine.hook(0x542AC0, sweep("asleep"), 0)
    machine.hook(0x61A180, lambda current: state["room"], 1)
    machine.hook(0x620BB0, lambda current: state["room"], 1)
    for address, name, pops in ((0x61A270, "unroom", 3), (0x623830, "unpath", 1), (0x64C370, "uncollide", 1)):
        machine.hook(address, lambda current, name=name: calls.append((name, current.arg(0))) or 0, pops)
    machine.hook(0x5538D0, lambda current: calls.append(("each", current.mu.reg_read(UC_X86_REG_EDX), current.arg(0))) or 0, 1)
    machine.hook(0x555600, lambda current: calls.append(("free_unit", current.mu.reg_read(UC_X86_REG_EDX))) or 0, 0)
    machine.hook(0x40B480, lambda current: calls.append(("free", current.mu.reg_read(UC_X86_REG_EDX), current.arg(1))) or 0, 3)

    def unpack(current):
        """FUN_0062e410: the record's header, no items inside (the count EBP-0x14 FUN_00541990 reads)."""
        current.mu.mem_write(current.arg(3), b"\0" * 0x28)
        return 0

    def make(current):
        """FUN_00558cb0: the item unit made from the record, its byte count through arg 4."""
        calls.append(("make", current.arg(0), current.arg(1)))
        current.w32(current.arg(4), 0)
        return state["unit"]

    machine.hook(0x62E410, unpack, 4)
    machine.hook(0x558CB0, make, 6)
    return machine, game, state, calls


def run(machine, game, state, calls, row):
    """One case's two numbers."""
    fn, quest, quality, item_type, coins, sock, deadline, frame = row
    machine.w32(game + 0xA8, frame)
    calls.clear()
    state.update(quest=quest, quality=quality, type=item_type, coins=coins, sock=sock)
    if fn == 1:
        item = machine.alloc(0x40)
        got = machine.call(0x558A10, ecx=game, edx=item, limit=10000)
        assert machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
        for call in calls:
            assert call in (("stat", item, 0xE, 0), ("type", item, 0x35)), call
        return got & U32, 0
    if fn == 2:
        machine.call(0x52D310, regs={"edi": game}, limit=10000)
        if not calls:
            return 0, 0
        want = [(name, game, act) for act in range(5) for name in ("awake", "asleep")]
        assert calls == want, calls
        return 1, 0
    if fn == 3:
        act, room, unit, data = machine.alloc(0x10), machine.alloc(0x100), machine.alloc(0x100), machine.alloc(0x40)
        for offset in range(0, 0x14, 4):
            machine.w32(game + 0xBC + offset, 0)
        machine.w32(game + 0xBC + 2 * 4, act)
        state["room"] = room
        machine.w32(room + 0x74, unit)
        machine.w32(unit, item_type)
        machine.w32(unit + 0xC, 0x1234)
        machine.w32(unit + 0x14, data)
        machine.w32(unit + 0xC4, 0xFFFFFFFF)
        machine.w32(data + 0x24, deadline)
        machine.call(0x558B90, ecx=game, edx=2, limit=10000)
        if not calls:
            return 0, 0
        want = [("unroom", room), ("unpath", unit), ("uncollide", unit), ("each", 0x557FA0, unit), ("free_unit", unit)]
        assert calls == want and machine.r32(unit + 0xC4) == 0xFFFFFFFD, calls
        return 1, 0
    if fn == 4:
        node, record = machine.alloc(0x18), machine.alloc(0x10)
        for offset in range(0, 0x14, 4):
            machine.w32(game + 0xD8 + offset, 0)
        machine.w32(game + 0xD8 + 3 * 4, node)
        machine.w32(node + 8, record)
        machine.w32(record + 4, deadline)
        machine.call(0x542AC0, ecx=game, edx=3, limit=10000)
        if not calls:
            assert machine.r32(node + 8) == record
            return 0, 0
        assert calls == [("free", record, 0x723)] and machine.r32(node + 8) == 0, calls
        return 1, 0
    record, room, unit, data = machine.alloc(0x40), machine.alloc(0x10), machine.alloc(0x100), machine.alloc(0x40)
    machine.w32(record + 4, deadline)
    machine.w32(unit + 0x14, data)
    machine.w32(data + 0x24, 0xDEADBEEF)
    state["unit"] = unit
    machine.call(0x541AC0, room, regs={"eax": record, "ebx": game}, limit=10000)
    assert machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    made = [call for call in calls if call[0] == "make"]
    assert calls[-1] == ("free", record, 0x126), calls
    if not made:
        return 0, 0
    assert made == [("make", record + 0xE, 0)], made
    return 1, machine.r32(data + 0x24)


def rows(path):
    with open(path) as source:
        for line in source:
            fields = line.split()
            if fields:
                yield line.rstrip("\n"), [int(value) for value in fields[1:9]]


def game_answers(path):
    rigs = {gate: rig(gate) for gate in (False, True)}
    for line, row in rows(path):
        first, second = run(*rigs[row[0] == 2], row)
        print(line, first, second)


def coverage(path):
    """The instructions of the six bodies no case reached."""
    rigs = {gate: rig(gate) for gate in (False, True)}
    seen = set()

    def code(unicorn, address, size, data):
        seen.add(address)

    for machine, *_ in rigs.values():
        for start, size in BODIES.items():
            machine.mu.hook_add(UC_HOOK_CODE, code, begin=start, end=start + size - 1)
    for _line, row in rows(path):
        run(*rigs[row[0] == 2], row)
    machine = rigs[False][0]
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32
    disassembler = Cs(CS_ARCH_X86, CS_MODE_32)
    for start, size in BODIES.items():
        for insn in disassembler.disasm(machine.read(start, size), start):
            if insn.address not in seen and insn.mnemonic != "nop" and not (insn.mnemonic == "lea" and insn.op_str in ("esp, [esp]", "edi, [edi]")):
                print(f"{insn.address:08x} {insn.mnemonic} {insn.op_str}")


def inc(path):
    print("// Stock game.exe 1.14d, FUN_00558a10 (1), FUN_0052d310 (2), FUN_00558b90 (3), FUN_00542ac0 (4), FUN_00541ac0 + FUN_00541990 (5);"
          " generated by tools/emu/ground_expiry.py (gen 2000 1, then game, then inc).")
    print("// fn, quest, quality, type, coins, sock, deadline, frame; then the answer's two numbers")
    with open(path) as source:
        for line in source:
            fields = line.split()
            if not fields:
                continue
            values = [int(value) for value in fields[1:]]
            fn, quest, quality, item_type, coins, sock, deadline, frame, first, second = values
            coins_text = "(-2147483647 - 1)" if coins == -(1 << 31) else str(coins)
            print(f"    {{ {{ {fn}, {quest}, {quality}, {item_type}, {coins_text}, {sock}, {deadline}u, {frame}u }}, {{ {first}u, {second}u }} }},")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif command == "game":
        game_answers(sys.argv[2])
    elif command == "inc":
        inc(sys.argv[2])
    elif command == "coverage":
        coverage(sys.argv[2])
    else:
        sys.exit(__doc__)
