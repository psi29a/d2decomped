# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00548520 (scmd_stat_update) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scmd_stat_update.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00548520

FUN_00548520 (`0x548520..0x5485ad`, fastcall ECX a unit and EDX a stat id,
one stack value word and one more that must be the client's own player,
`RET 8`) sends one stat update to the client — unit_stats_send's per-stat step
and fr_revive's recorded client update. It first resolves the packet object
through FUN_005531c0 (pushed opcode 0x153; null is fatal, line 0x154). Then:
a unit equal to that argument goes through scmd_set_stat with the stack value
and the EDX stat; a null unit sends id -1; any other unit sends `[unit+0xc]`.
Both non-self sends go through scmd_id_u8_u32_u32 with DL 0x20, that id, the
EDX stat and the stack value pushed on the stack.

## The oracle

All three callees are hooks recording their arguments, so this claims the
picker's own logic: which send fires for self versus other versus null units,
and which words go into it. Fixed cases cover each branch with known values;
random cases re-roll the kinds, ids and values.

`--mutation-check` flips one formula per defect: `null_id_zeroed`,
`id_from_wrong_offset`, `stat_and_value_swapped`, `dl_carries_the_stat` and
`value_zeroed`.

d2d has no counterpart of this function (the client reads the world; sends are
the netplay code's; not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x548520            # the picker itself; fastcall ECX/EDX, RET 8
OBJ = 0x5531C0             # packet object getter: fastcall on EDX's tag + pushed opcode
OPCODE = 0x153             # what it is pushed with here
STAT_SEND = 0x53BE40       # scmd_set_stat(value, stat in EDX): pops the pushed word
ID_SEND = 0x53C1D0         # scmd_id_u8_u32_u32(DL 0x20, id, stat, value): pops three words
UNIT_ID_OFF = 0xC          # the id word a non-self unit contributes
DIRTY = 0xDEADBEEF         # what the rig fills the scratch with
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00548520 on game.exe with the three callees recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case

    def install(self):
        m = self.machine

        def obj(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            opcode = _u32(e.r32(esp + 4))
            if opcode != OPCODE:
                raise SystemExit(f"OBJ got opcode {opcode:#x}, not {OPCODE:#x}")
            self.events.append(("obj", opcode))
            return m.alloc(8)

        def stat_send(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("stat", _u32(e.r32(esp + 4)), e.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        def id_send(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            dl = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
            self.events.append(("id", dl, _u32(e.r32(esp + 4)),
                                e.mu.reg_read(UC_X86_REG_EBX), _u32(e.r32(esp + 12))))
            return 0

        m.hook(OBJ, obj, 1)
        m.hook(STAT_SEND, stat_send, 1)
        m.hook(ID_SEND, id_send, 3)

    def run_case(self, case):
        """Write the inputs, call the function and hand back its events."""
        m = self.machine
        self.events.clear()
        unit = case["unit"]                       # a fixture pointer from compare, or None
        if unit is not None and "unit_id" in case:
            m.w32(unit + UNIT_ID_OFF, case["unit_id"])   # only the id slot carries meaning here
        m.call(FUNC, case["value"], case["client_player"], regs={"ecx": unit or 0, "edx": case["stat"]}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events)


def build_players(m):
    """The client's own player and one other dirty unit with an id at +0xc."""
    out = []
    for _ in range(2):
        base = m.alloc(0x20)
        for off in range(0, 0x20, 4):
            m.w32(base + off, DIRTY)
        out.append(base)
    m.w32(out[1] + UNIT_ID_OFF, 0x1234)
    return out[0], out[1]


def random_case(rng, client, other):
    kind = rng.choice(("self", "other", "null"))
    case = {"unit": {"self": client, "other": other, "null": None}[kind], "client_player": client,
            "value": rng.randrange(1, 0x1000), "stat": rng.choice((3, 5))}
    if kind == "other":
        case["unit_id"] = rng.randrange(1, 0x10000)
    return case


def model(case, mutation=None):
    """The expected event list for one case."""
    events = [("obj", OPCODE)]
    value, stat = case["value"], case["stat"]
    if case["unit"] is not None and case["unit"] == case["client_player"]:
        swapped = mutation == "stat_and_value_swapped"
        events.append(("stat", stat if swapped else value, value if swapped else stat))
        return events
    id_word = 0xFFFFFFFF if case["unit"] is None else _u32(case["unit_id"])
    if mutation == "null_id_zeroed":
        id_word = 0
    elif mutation == "id_from_wrong_offset" and case["unit"] is not None:
        id_word = DIRTY                          # what [unit+0x10] holds in the rig
    dl = stat if mutation == "dl_carries_the_stat" else 0x20
    if mutation == "value_zeroed":
        value = 0
    swapped = mutation == "stat_and_value_swapped"
    events.append(("id", dl, id_word, value if swapped else stat, stat if swapped else value))
    return events


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    client, other = build_players(rig.machine)
    fixed = [
        {"unit": client, "client_player": client, "value": 0x1234, "stat": 5},        # own player
        {"unit": other, "client_player": client, "value": 0x2345, "stat": 3, "unit_id": 0x1234},
        {"unit": None, "client_player": client, "value": 0x3456, "stat": 7},          # null unit
    ]
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else random_case(rng, client, other)
        want_events = model(case, mutation)
        events = rig.run_case(case)
        if events != want_events:
            return f"case {number}: events {events} != expected {want_events}"
    return None


MUTATIONS = [
    "null_id_zeroed",          # the null unit sends id 0 instead of -1
    "id_from_wrong_offset",    # the id comes from +0x10 instead of +0xc
    "stat_and_value_swapped",  # value and stat trade slots in the send that fires
    "dl_carries_the_stat",     # DL holds the EDX stat instead of the constant 0x20
    "value_zeroed",            # the stack value word reaches the send as 0
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 3)} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()