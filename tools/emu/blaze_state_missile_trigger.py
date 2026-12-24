# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e3ab0 (blaze_state_missile_trigger) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python blaze_state_missile_trigger.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004e3ab0

`FUN_004e3ab0` (0x4e3ab0..0x4e3c43, fastcall with ECX the unit, plain RET;
its one caller is FUN_004807c0, which calls it when state 0xd is set —
collision.md's walk-step section) fires the queued-skill client missile under
the blaze state (state 13; skills.md:1751 documents the server side reading
"the skill and level from the state's stats 0x15e / 0x15f").

    path = [unit +0x2c]
    if !path: return                        # EAX carries the null it tested
    if !path_flag_8(path): return           # FUN_006505c0, nstack 1; EAX the answer
    list = stat_list(unit, 0xd)             # FUN_006256b0, nstack 2; null: return with EAX 0
    skill = stat_read(list, 0x15e)          # FUN_00625d00, nstack 3 (item-stat-state.md:80)
    level = stat_read(list, 0x15f)
    if skill <= 0 or skill >= [tables+0xba0]: return       # EAX the second answer
    if level < 0: level = 1                 # a negative level word is held to 1; zero stays
    row = skill_row(skill)                  # FUN_0045c4b0, native: base + id * 0x23c
    a = short [row +0xea]                   # the skill's cltmissilea..c (skill-functions.md)
    b = short [row +0xec]
    c = short [row +0xee]
    if a < 0 or a >= [tables+0xb6c]: return             # EAX a
    room = unit_room(unit)                  # FUN_00620bb0, nstack 1
    if town_gate(room): return              # FUN_0061ab00 (IsTown-style), nstack 1; EAX the gate
    x = pos_x(unit); y = pos_y(unit)        # FUN_0045adf0 / FUN_0045ae20, nstack 0 each
    fill(struct, 0, 0x5c)                   # FUN_00681ef0, nstack 0 (caller ADD ESP, 0xc)
    struct = { 0x21, unit, 0, 0, a, x, y, ..., skill, level }   # +0x2c/+0x30 the pair
    if b >= 0:                              # row selection through the unit RNG (native)
        mode = c < 0 ? 2 : 3                # FUN_0045c390(unit+0x20, mode), C = 0x6ac690c5
        total = [unit+0x20] * C + [unit+0x24]        # the 64-bit product plus the seed word
        r = total % mode                    # DIV on that sum; the pair stores low then high
        struct[+0x10] = {mode 3: 0 -> b, 1 -> c, else a; mode 2: 0 -> b, else a}[r]
    make_missile(struct)                    # FUN_004cd540 (make missile), thiscall ECX

The rig hooks the ten callees above plus the two position getters and lets
skill_row and the LCG run on real image bytes against fake tables: [0x744304]
points at a scripted block whose +0xb6c/+0xb98/+0xba0 words bound the missile
count, hold the skill-row base and the skill count. The observables are the
ordered hook log, the EAX answer of each exit path, the unit's RNG pair after
the run and ESP. `--mutation-check` plants one defect at a time in the model;
each must be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, \
    UC_X86_REG_ESP

FUNC = 0x4E3AB0
NAME = "blaze_state_missile_trigger"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
PATH_FLAG = 0x6505C0               # path_flag_8 (path), nstack 1
STAT_LIST = 0x6256B0               # the state's stat list (unit, state), nstack 2
STAT_READ = 0x625D00               # a stat's current value (list, id), nstack 3
UNIT_ROOM = 0x620BB0               # the room getter (unit), nstack 1
TOWN_GATE = 0x61AB00               # the IsTown-style gate (room), nstack 1
POS_X = 0x45ADF0                   # the unit's x, ECX the unit, nstack 0
POS_Y = 0x45AE20                   # the unit's y, ECX the unit, nstack 0
FILL = 0x681EF0                    # fill(buf, value, size), nstack 0 (caller cleans)
MAKE_MISSILE = 0x4CD540            # make missile (thiscall ECX struct), nstack 0
LCG_MUL = 0x6AC690C5               # FUN_0045c390 runs native on the fake tables
TABLES_PTR = 0x744304              # the game's data-table pointer word
ROW_A_OFF, ROW_B_OFF, ROW_C_OFF = 0xEA, 0xEC, 0xEE   # cltmissilea..c in the row
STATE_STAT, LEVEL_STAT = 0x15E, 0x15F                # the state's skill and level stats
STRUCT_SIZE = 0x5C
STRUCT_DWORDS = STRUCT_SIZE // 4
STRUCT_TYPE = 0x21                 # flags 1 + 0x20: position at +0x14, target point word
UNIT_SIZE = 0x40
PATH_SIZE = 0x80
LIMIT = 200000
KEYS = ("result", "log", "rng")


def u32(value):
    return value & M32


def short_word(value):
    """The signed short a row word holds."""
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def parse(case, mutation, env):
    """The model: the hook log, the exit answer and the RNG pair after the run."""
    (pflag, skill_id, level_raw, row_a, row_b, row_c, rx, rs, room, gate,
     px, py, spawn, scount, mcount, path_null, list_null) = case
    log = []
    rng_end = (u32(rx), u32(rs))
    if path_null:
        return {"result": 0, "log": (), "rng": rng_end}
    log.append(("path_flag", env["path"]))
    if pflag == 0 and mutation != "pflag_gate_ignored":
        return {"result": u32(pflag), "log": tuple(log), "rng": rng_end}
    stat_list = 0 if list_null else env["list"]
    log.append(("stat_list", env["unit"], 0xD))
    if list_null and mutation != "list_null_check_dropped":
        return {"result": 0, "log": tuple(log), "rng": rng_end}
    log.append(("stat_read", stat_list, STATE_STAT))
    # a swapped read would hand the level word to the skill gate and vice versa
    level_state = skill_id if mutation == "stat_values_swapped" else level_raw
    log.append(("stat_read", stat_list, LEVEL_STAT))
    if (skill_id <= 0 and mutation != "skill_gate_ignored") or \
            (skill_id >= scount and mutation != "skill_gate_off_by_one"):
        return {"result": u32(level_state), "log": tuple(log), "rng": rng_end}
    level = 1 if level_raw < 0 else level_raw
    if mutation == "level_clamp_never":
        level = level_raw
    elif mutation == "level_zero_clamped" and level_raw == 0:
        level = 1
    row_a, row_b, row_c = short_word(row_a), short_word(row_b), short_word(row_c)
    if (row_a < 0 and mutation != "row_a_gate_dropped") or \
            (row_a >= mcount and mutation != "row_a_upper_dropped"):
        return {"result": u32(row_a), "log": tuple(log), "rng": rng_end}
    log.append(("unit_room", env["unit"]))
    log.append(("town_gate", room))
    if gate != 0 and mutation != "town_gate_inverted":
        return {"result": u32(gate), "log": tuple(log), "rng": rng_end}
    x, y = (py, px) if mutation == "xy_swapped" else (px, py)
    log.append(("pos_x", env["unit"]))
    log.append(("pos_y", env["unit"]))
    row = row_a
    new_state = None
    if row_b >= 0 or mutation == "c_negative_gate_dropped":
        mode = 3 if (row_c >= 0 or mutation == "c_negative_gate_dropped") else 2
        total = rx * LCG_MUL + (rs if mutation != "rng_seed_ignored" else 0)
        new_state = True                       # the call ran and advanced the pair
        remainder = total % mode               # DIV on the full 64-bit sum
        rng_end = (u32(total), u32(total >> 32))   # low word state, high word beside it
        if mutation == "selector_b_c_swapped":
            row = {0: row_c, 1: row_b}.get(remainder, row_a)
        elif mutation == "selector_ge_one_is_b":
            row = row_a if remainder == 0 else row_b
        else:
            row = ({0: row_b, 1: row_c} if mode == 3 else {0: row_b}).get(remainder, row_a)
    body = [0] * STRUCT_DWORDS
    body[0] = 0x25 if mutation == "struct_type_wrong" else STRUCT_TYPE
    body[1] = env["unit"]
    body[4] = -1 if (mutation == "row_not_initialised" and new_state is not True
                     and row_b < 0) else u32(row)
    body[5], body[6] = u32(x), u32(y)
    body[11], body[12] = skill_id, level
    if mutation != "fill_missing":
        log.append(("fill", "buf", 0, STRUCT_SIZE))
    log.append(("make_missile", "buf", tuple(body)))
    return {"result": 0 if mutation == "spawn_result_dropped" else u32(spawn),
            "log": tuple(log), "rng": rng_end}


class Rig:
    """The emulated game with the ten callees hooked; skill_row and the LCG run natively."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.unit = machine.alloc(UNIT_SIZE)
        self.path = machine.alloc(PATH_SIZE)
        self.list = machine.alloc(8)
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(0x600 * 0x23C)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        machine.w32(TABLES_PTR, self.tables)
        machine.hook(PATH_FLAG, self.on_path_flag, 1)
        machine.hook(STAT_LIST, self.on_stat_list, 2)
        machine.hook(STAT_READ, self.on_stat_read, 3)
        machine.hook(UNIT_ROOM, self.on_unit_room, 1)
        machine.hook(TOWN_GATE, self.on_town_gate, 1)
        machine.hook(POS_X, self.on_pos_x, 0)
        machine.hook(POS_Y, self.on_pos_y, 0)
        machine.hook(FILL, self.on_fill, 0)
        machine.hook(MAKE_MISSILE, self.on_make_missile, 0)

    def on_path_flag(self, machine):
        self.events.append(("path_flag", machine.arg(0)))
        return self.answers["pflag"]

    def on_stat_list(self, machine):
        self.events.append(("stat_list", machine.arg(0), machine.arg(1)))
        return self.answers["list"]

    def on_stat_read(self, machine):
        stat = machine.arg(1)
        self.events.append(("stat_read", machine.arg(0), stat))
        return self.answers["stats"][stat]

    def on_unit_room(self, machine):
        self.events.append(("unit_room", machine.arg(0)))
        return self.answers["room"]

    def on_town_gate(self, machine):
        self.events.append(("town_gate", machine.arg(0)))
        return self.answers["gate"]

    def on_pos_x(self, machine):
        self.events.append(("pos_x", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["px"]

    def on_pos_y(self, machine):
        self.events.append(("pos_y", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["py"]

    def on_fill(self, machine):
        buf, fill, size = machine.arg(0), machine.arg(1) & 0xFF, machine.arg(2)
        machine.mu.mem_write(buf, bytes([fill]) * size)
        self.events.append(("fill", "buf", fill, size))
        return buf

    def on_make_missile(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        struct = tuple(machine.r32(ecx + 4 * i) for i in range(STRUCT_DWORDS))
        self.events.append(("make_missile", "buf", struct))
        return self.answers["spawn"]

    def run(self, case):
        (pflag, skill_id, level_raw, row_a, row_b, row_c, rx, rs, room, gate,
         px, py, spawn, scount, mcount, path_null, list_null) = case
        machine = self.machine
        self.events = []
        self.answers = {"pflag": pflag, "list": 0 if list_null else self.list,
                        "stats": {STATE_STAT: skill_id, LEVEL_STAT: level_raw},
                        "room": room, "gate": gate, "px": px, "py": py,
                        "spawn": spawn}
        machine.w32(self.unit + 0x2C, 0 if path_null else self.path)
        machine.w32(self.unit + 0x20, u32(rx))
        machine.w32(self.unit + 0x24, u32(rs))
        machine.w32(self.tables + 0xB6C, mcount & M32)
        machine.w32(self.tables + 0xB98, self.rows)
        machine.w32(self.tables + 0xBA0, scount & M32)
        if 0 < skill_id < scount:
            row = self.rows + skill_id * 0x23C
            for off, word in ((ROW_A_OFF, row_a), (ROW_B_OFF, row_b),
                              (ROW_C_OFF, row_c)):
                machine.mu.mem_write(row + off, (word & 0xFFFF).to_bytes(2, "little"))
        machine.call(FUNC, ecx=self.unit, limit=LIMIT)
        return {"result": machine.mu.reg_read(UC_X86_REG_EAX),
                "log": tuple(self.events),
                "rng": (machine.r32(self.unit + 0x20), machine.r32(self.unit + 0x24)),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def case(pflag=8, skill_id=3, level_raw=5, row_a=0xA1, row_b=0xB2, row_c=0xC3,
         rx=0, rs=0, room=0x660001, gate=0, px=0x33, py=0x44, spawn=0x99,
         scount=0x20, mcount=0x400, path_null=False, list_null=False):
    return (pflag, skill_id, level_raw, row_a, row_b, row_c, rx, rs, room,
            gate, px, py, spawn, scount, mcount, path_null, list_null)


def fixed_cases():
    """The full flow with each selector result, the mode-2 branch both ways,
    the b-less row, both clamps and each gate exit."""
    return [
        case(),                                    # mode 3, r=0: row = cltmissileb
        case(rx=2, spawn=0x5A),                    # mode 3, r=1: row = cltmissilec
        case(rx=1, spawn=0x5B),                    # mode 3, r=2: row = cltmissilea
        case(row_c=-5, rx=2, rs=6),                # mode 2 (c negative), r=0: row b
        case(row_c=-5, rx=1),                      # mode 2 (c negative), r=1: row a
        case(row_b=-3, rx=7, rs=9),                # no selection: the row stays a
        case(level_raw=-3),                        # a negative level word clamps to 1
        case(level_raw=0),                         # a zero level word stays 0
        case(skill_id=0, level_raw=3),             # the skill gate at or below zero
        case(skill_id=5, scount=5, level_raw=4),   # the skill count gate (id == count)
        case(row_a=-7),                            # a negative cltmissilea exits with it
        case(row_a=0x5000, mcount=0x400),          # an at-or-past-count row exits too
        case(gate=2, room=0x660002),               # the town gate answers non-zero
        case(pflag=0),                             # the flag gate returns 0
        case(path_null=True),                      # no path: nothing runs
        case(list_null=True),                      # a null stat list ends it after one call
    ]


MUTATIONS = (
    "pflag_gate_ignored", "list_null_check_dropped", "stat_values_swapped",
    "skill_gate_ignored", "skill_gate_off_by_one", "level_clamp_never",
    "level_zero_clamped", "row_a_gate_dropped", "row_a_upper_dropped",
    "town_gate_inverted", "xy_swapped", "c_negative_gate_dropped",
    "selector_b_c_swapped", "selector_ge_one_is_b", "row_not_initialised",
    "fill_missing", "rng_seed_ignored", "struct_type_wrong",
    "spawn_result_dropped",
)


def random_case(rng):
    """Random gates, row words around the boundaries (negative ones included),
    level words across zero and both null paths now and then."""
    scount = rng.choice([1, 2, 5, 0x20])
    mcount = rng.choice([0x400, 0x60])
    return case(
        pflag=rng.choice([8, 0x10, 0, 0x20]), skill_id=rng.choice(
            [-3, -1, 0, 1, 2, scount - 1, scount, scount + 1]),
        level_raw=rng.randrange(-6, 9), row_a=rng.choice(
            [-40, -1, 0, 1, mcount - 1, mcount, 0x5000, rng.randrange(64)]),
        row_b=rng.choice([-2, -1, 0, 3, rng.randrange(64)]),
        row_c=rng.choice([-9, -1, 0, 7, rng.randrange(64)]),
        rx=rng.getrandbits(31), rs=rng.getrandbits(31),
        room=rng.getrandbits(24), gate=rng.choice([0, 0, 1, 2]),
        px=rng.getrandbits(20), py=rng.getrandbits(20), spawn=rng.getrandbits(24),
        scount=scount, mcount=mcount, path_null=rng.randrange(30) == 0,
        list_null=rng.randrange(30) == 0)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "log":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    env = {"unit": rig.unit, "path": rig.path, "list": rig.list}
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, env)
        want["esp"] = rig.sp_init
        for key in KEYS + ("esp",):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=80)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()