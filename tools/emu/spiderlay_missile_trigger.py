# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e2d40 (spiderlay_missile_trigger) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python spiderlay_missile_trigger.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004e2d40

`FUN_004e2d40` (0x4e2d40..0x4e2ec5, fastcall with ECX the unit, plain RET;
the one caller is FUN_004807c0 which calls it when state 0x16 is set,
collision.md's "per-type step" section) fires the queued-skill missile
trigger: skill 0xad (SpiderLay per skill-functions.md:201, which also names
state 22 spiderlay), missile row 0x8f and sound row 0x726.

    path = [unit +0x2c]
    if !path: return 0
    if !path_flag_8(path): return 0            # FUN_006505c0, nstack 1, zero test
    entry = skill_by_id(unit, 0xad)            # FUN_006439f0, nstack 0 (thiscall,
                                               # the PUSH 0x1 stays for skill_level)
    level = skill_level(unit, entry, 1)        # FUN_006442a0, nstack 3, RET 0xc
    room = unit_room(unit)                     # FUN_00620bb0, nstack 1
    x, y = the static path +0xc / +0x10 for unit types 2, 4, 5 (signed),
            else path_get_x / path_get_y (FUN_006488c0 / FUN_00648900, nstack 1)
    node = byte [path + 0x65]                 # FUN_00648810, nstack 1, RET 4
    dir = table745600[node]                   # FUN_0063e7a0, nstack 1, RET 4;
                                              # entries 0..63 hold 0..7
    b = (0xa, 0x8, 0x16, 0x14, 0x12, 0x10, 0xe, 0xc)[dir]
    dx = sign(0x6ea998[b]); dy = sign(0x6ea978[b])  # FUN_0063e7e0, nstack 3, RET 0xc:
    x += dx; y += dy                      # the first output dword lands on x, the 2nd on y
    cell = FUN_00463740(room, x, y)            # nstack 1, RET 4 (room ECX, x EDX, y stack)
    if FUN_0061ab00(cell): return 0            # the IsTown-style gate, nstack 1, RET 4
    struct = zeros to 0x5c bytes
    FUN_00681ef0(struct, 0, 0x5c)              # the fill, nstack 0 (caller ADD ESP, 0xc)
    store { 0x25, unit, 0, 0, 0x8f, x, y, x + 2 * dx, y + 2 * dy,
            0, 3, 0, level } into struct
    res = make_missile(struct)                 # FUN_004cd540, nstack 0, thiscall ECX
    queue_sound(0x726, unit, 0, 0, 0)          # FUN_004b9a00, nstack 3, RET 0xc
    return res                                 # the sound's answer is dropped

The rig hooks the fourteen callees (the node read and the two table lookups
run against the real image bytes) and calls the real function with the unit
and a fake path block; the observables are the ordered hook log with the
0x5c-byte missile struct, the result and ESP. `--mutation-check` plants one
defect per run in the model; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x4E2D40
NAME = "spiderlay_missile_trigger"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
PATH_FLAG = 0x6505C0               # path_flag_8 (path), nstack 1
SKILL_BY_ID = 0x6439F0             # skill by id (ECX unit, EDX id), nstack 0
SKILL_LEVEL = 0x6442A0             # skill_level (unit, entry, with_items), nstack 3
UNIT_ROOM = 0x620BB0               # unit_room (unit), nstack 1
PATH_GET_X = 0x6488C0              # GetXPos (path), nstack 1
PATH_GET_Y = 0x648900              # GetYPos (path), nstack 1
NODE_BYTE = 0x648810               # the facing byte at path +0x65, nstack 1
DIR_REMAP = 0x63E7A0               # the direction remap table at 0x745600, nstack 1
BYTE_PAIR = 0x63E7E0               # lookup_signed_byte_pair (b, p, q), nstack 3
POS_ID = 0x463740                  # the room cell of (x, y), nstack 1
TOWN_GATE = 0x61AB00               # the IsTown-style gate, nstack 1
FILL = 0x681EF0                    # the zero fill (buf, fill, size), nstack 0
MAKE_MISSILE = 0x4CD540            # make missile (thiscall ECX struct), nstack 0
QUEUE_SOUND = 0x4B9A00             # queue a sound (ECX row, EDX unit), nstack 3
DIR_TABLE = 0x745600               # the node -> direction remap table
PAIR_T998 = 0x6EA998               # the first signed offset table
PAIR_T978 = 0x6EA978               # the second signed offset table
DIR_BYTES = (0xA, 0x8, 0x16, 0x14, 0x12, 0x10, 0xE, 0xC)
SKILL_ID = 0xAD
MISSILE_ROW = 0x8F
SOUND_ROW = 0x726
STRUCT_TYPE = 0x25
STRUCT_MODE = 3
STRUCT_SIZE = 0x5C
STRUCT_DWORDS = STRUCT_SIZE // 4
UNIT_SIZE = 0x40
PATH_SIZE = 0x80
LIMIT = 200000
KEYS = ("result", "log", "esp")


def sign_byte(b):
    """The signed value of a byte, like MOVSX."""
    return b - 256 if b >= 128 else b


def parse(case, mutation, tabs, unit, path):
    """The model: the hook log with the missile struct, and the result."""
    (utype, sx, sy, node, pflag, entry, level, room, px, py, pos_id, gate,
     spawn, sound, path_null) = case
    t998, t978, dir_table = tabs
    if path_null:
        return {"result": ("ret", 0), "log": (), "esp": None}
    log = [("path_flag", path, pflag)]
    if pflag == 0 and mutation != "skill_gate_ignored":
        early = 1 if mutation == "early_paths_eax_one" else 0
        return {"result": ("ret", early), "log": tuple(log), "esp": None}
    skill_id = 0xAC if mutation == "skill_id_wrong" else SKILL_ID
    log.append(("skill_by_id", unit, skill_id, entry))
    with_items = 0 if mutation == "level_with_items_zero" else 1
    log.append(("skill_level", unit, entry, with_items))
    log.append(("unit_room", unit))
    if mutation == "static_types_wrong":
        static = utype in (2, 4)
    elif mutation == "static_includes_3":
        static = utype in (2, 3, 4, 5)
    else:
        static = utype in (2, 4, 5)
    if static:
        x, y = sx, sy
    else:
        log.append(("path_get_x", path))
        log.append(("path_get_y", path))
        x, y = px, py
    if mutation == "static_xy_swapped":
        x, y = (sy, sx) if static else (py, px)
    node_arg = node + 1 if mutation == "node_off_by_one" else node
    log.append(("node_byte", path, node))
    dir_idx = dir_table[node_arg]
    log.append(("dir_remap", node_arg, dir_idx))
    b = DIR_BYTES[(dir_idx + 1) % 8 if mutation == "dir_array_shift"
                  else dir_idx]
    if mutation == "pair_tables_swapped":
        dx, dy = sign_byte(t978[b]), sign_byte(t998[b])
    elif mutation == "pair_unsigned":
        dx, dy = t998[b], t978[b]
    else:
        dx, dy = sign_byte(t998[b]), sign_byte(t978[b])
    log.append(("byte_pair", b, dx, dy))
    if mutation == "xy_offsets_swapped":
        x, y = (x + dy) & M32, (y + dx) & M32
    else:
        x, y = (x + dx) & M32, (y + dy) & M32
    pre_x, pre_y = (sx, sy) if static else (px, py)
    log_pos = ("pos_id", room, pre_x if mutation == "pos_id_args_pre_add" else x,
               pre_y if mutation == "pos_id_args_pre_add" else y)
    log.append(log_pos)
    if (gate != 0) if mutation != "town_gate_inverted" else (gate == 0):
        log.append(("town_gate", pos_id))
        early = 1 if mutation == "early_paths_eax_one" else 0
        return {"result": ("ret", early), "log": tuple(log), "esp": None}
    log.append(("town_gate", pos_id))
    log.append(("fill", "buf", 0, STRUCT_SIZE))
    struct = [STRUCT_TYPE if mutation != "struct_type_wrong" else 0x24,
              unit, 0, 0,
              MISSILE_ROW if mutation != "struct_row_wrong" else 0x8E,
              pre_x if mutation == "struct_xy_pre_add" else x,
              pre_y if mutation == "struct_xy_pre_add" else y,
              (x + (dx if mutation == "double_factor_one" else 2 * dx)) & M32,
              (y + (dy if mutation == "double_factor_one" else 2 * dy)) & M32,
              0,
              STRUCT_MODE if mutation != "struct_three_wrong" else 4,
              0,
              0 if mutation == "struct_level_zero" else level]
    struct += [0] * (STRUCT_DWORDS - len(struct))
    log.append(("make_missile", "buf", tuple(struct)))
    sound_row = 0x725 if mutation == "sound_id_wrong" else SOUND_ROW
    log.append(("queue_sound", sound_row, unit, 0, 0, 0))
    eax = 0 if mutation == "spawn_result_dropped" else spawn
    return {"result": ("ret", eax), "log": tuple(log), "esp": None}


class Rig:
    """The emulated game with the fourteen callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.unit = machine.alloc(UNIT_SIZE)
        self.path = machine.alloc(PATH_SIZE)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        self.t998 = bytes(machine.read(PAIR_T998, 32))
        self.t978 = bytes(machine.read(PAIR_T978, 32))
        self.dir_table = bytes(machine.read(DIR_TABLE, 256))
        machine.hook(PATH_FLAG, self.on_path_flag, 1)
        machine.hook(SKILL_BY_ID, self.on_skill_by_id, 0)
        machine.hook(SKILL_LEVEL, self.on_skill_level, 3)
        machine.hook(UNIT_ROOM, self.on_unit_room, 1)
        machine.hook(PATH_GET_X, self.on_path_get_x, 1)
        machine.hook(PATH_GET_Y, self.on_path_get_y, 1)
        machine.hook(NODE_BYTE, self.on_node_byte, 1)
        machine.hook(DIR_REMAP, self.on_dir_remap, 1)
        machine.hook(BYTE_PAIR, self.on_byte_pair, 3)
        machine.hook(POS_ID, self.on_pos_id, 1)
        machine.hook(TOWN_GATE, self.on_town_gate, 1)
        machine.hook(FILL, self.on_fill, 0)
        machine.hook(MAKE_MISSILE, self.on_make_missile, 0)
        machine.hook(QUEUE_SOUND, self.on_queue_sound, 3)

    def on_path_flag(self, machine):
        self.events.append(("path_flag", machine.arg(0),
                            self.answers["pflag"]))
        return self.answers["pflag"]

    def on_skill_by_id(self, machine):
        self.events.append(("skill_by_id",
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            self.answers["entry"]))
        return self.answers["entry"]

    def on_skill_level(self, machine):
        self.events.append(("skill_level", machine.arg(0), machine.arg(1),
                            machine.arg(2)))
        return self.answers["level"]

    def on_unit_room(self, machine):
        self.events.append(("unit_room", machine.arg(0)))
        return self.answers["room"]

    def on_path_get_x(self, machine):
        self.events.append(("path_get_x", machine.arg(0)))
        return self.answers["px"]

    def on_path_get_y(self, machine):
        self.events.append(("path_get_y", machine.arg(0)))
        return self.answers["py"]

    def on_node_byte(self, machine):
        node = machine.read(machine.arg(0) + 0x65, 1)[0]
        self.events.append(("node_byte", machine.arg(0), node))
        return node

    def on_dir_remap(self, machine):
        idx = machine.arg(0)
        byte = machine.read(DIR_TABLE + idx, 1)[0]
        self.events.append(("dir_remap", idx, byte))
        return byte

    def on_byte_pair(self, machine):
        idx = machine.arg(0) & 0xFF
        out1 = sign_byte(self.t998[idx])
        out2 = sign_byte(self.t978[idx])
        machine.w32(machine.arg(1), out1 & M32)
        machine.w32(machine.arg(2), out2 & M32)
        self.events.append(("byte_pair", idx, out1, out2))
        return out2

    def on_pos_id(self, machine):
        self.events.append(("pos_id", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0)))
        return self.answers["pos_id"]

    def on_town_gate(self, machine):
        self.events.append(("town_gate", machine.arg(0)))
        return self.answers["gate"]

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

    def on_queue_sound(self, machine):
        self.events.append(("queue_sound",
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.answers["sound"]

    def run(self, case):
        (utype, sx, sy, node, pflag, entry, level, room, px, py, pos_id, gate,
         spawn, sound, path_null) = case
        machine = self.machine
        self.events = []
        self.answers = {"pflag": pflag, "entry": entry, "level": level,
                        "room": room, "px": px, "py": py, "pos_id": pos_id,
                        "gate": gate, "spawn": spawn, "sound": sound}
        machine.w32(self.unit, utype & M32)
        machine.w32(self.unit + 0x2c, 0 if path_null else self.path)
        machine.w32(self.path + 0xc, sx & M32)
        machine.w32(self.path + 0x10, sy & M32)
        machine.w32(self.path + 0x65, node & 0xFF)
        machine.call(FUNC, ecx=self.unit, limit=LIMIT)
        return {"result": ("ret", machine.mu.reg_read(UC_X86_REG_EAX)),
                "log": tuple(self.events),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(utype=0, sx=0x11, sy=0x22, node=0, pflag=8, entry=0x550001, level=3,
         room=0x660001, px=0x33, py=0x44, pos_id=0x77, gate=0, spawn=0x99,
         sound=0, path_null=False):
    return (utype, sx, sy, node, pflag, entry, level, room, px, py, pos_id,
            gate, spawn, sound, path_null)


def fixed_cases():
    """The dynamic and static position branches, the node table edges, the
    two early returns, the null path and the distinct answer values."""
    return [
        case(),                                    # the dynamic default flow
        case(utype=2),                             # static type 2
        case(utype=5),                             # static type 5
        case(utype=3),                             # dynamic type 3
        case(utype=-1),                            # negative type: signed, dynamic
        case(utype=4, sx=0x1234, sy=0x5678),       # static with distinct sizes
        case(pflag=0),                             # the flag gate returns 0
        case(pflag=0x10),                          # a nonzero flag other than 8
        case(gate=1),                              # the town gate returns 0
        case(gate=2),                              # another nonzero gate
        case(path_null=True),                      # the null path: no hook runs
        case(node=3),                              # direction 0: both -2
        case(node=4),                              # direction 1: dx 0, dy -2
        case(node=12),                             # direction 2: dx 2, dy -2
        case(node=20),                             # direction 3: dx 2, dy 0
        case(node=28),                             # direction 4: both 2
        case(node=36),                             # direction 5: dx 0, dy 2
        case(node=44),                             # direction 6: dx -2, dy 2
        case(node=52, utype=2),                    # direction 7 on a static type
        case(level=7, spawn=0x5A, sound=1),        # distinct answers
        case(entry=0x55AA02, room=0x660002, pos_id=0x78, px=0x303, py=0x404),
    ]


MUTATIONS = (
    "skill_gate_ignored", "early_paths_eax_one", "static_types_wrong",
    "static_includes_3", "static_xy_swapped", "skill_id_wrong",
    "level_with_items_zero", "node_off_by_one", "dir_array_shift",
    "pair_tables_swapped", "pair_unsigned", "xy_offsets_swapped",
    "pos_id_args_pre_add", "town_gate_inverted", "struct_type_wrong",
    "struct_row_wrong", "struct_xy_pre_add", "double_factor_one",
    "struct_three_wrong", "struct_level_zero", "spawn_result_dropped",
    "sound_id_wrong",
)


def random_case(rng):
    """Random unit types (a negative one on one run in twenty), node bytes
    within the remap table's sane range and answers of both gate kinds."""
    utype = rng.randrange(-3, 8) if rng.randrange(20) == 0 \
        else rng.randrange(6)
    return case(utype=utype, sx=rng.getrandbits(20), sy=rng.getrandbits(20),
                node=rng.randrange(64), pflag=rng.choice([0, 8, 0x10]),
                entry=rng.getrandbits(24), level=rng.randrange(12),
                room=rng.getrandbits(24), px=rng.getrandbits(20),
                py=rng.getrandbits(20), pos_id=rng.getrandbits(20),
                gate=rng.choice([0, 1]), spawn=rng.getrandbits(20),
                sound=rng.getrandbits(8), path_null=rng.randrange(30) == 0)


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
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, (rig.t998, rig.t978, rig.dir_table),
                     rig.unit, rig.path)
        if got["result"][0] == "ret":
            want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["result"][0] == "ret" and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
