# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059f580 (jerhyn_npc_ai_logic) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python jerhyn_npc_ai_logic.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059f580

`FUN_0059f580` (`0x59f580..0x59f81b`, 668 bytes) is the Jerhyn NPC AI step
of the town-NPC think `FUN_005e7130` (town-npcs.md, class 0xc9): ECX the
game, EDX a second object kept at [EBP-4], two output pointers on the
stack (RET 8) that town-npcs.md names pbRunDefaultAi and pbDelayNextMove,
and the think acts on them after the call (a nonzero second pointer
reschedules at 0x14 frames, a zero first pointer returns at once).

The gates, in order. `FUN_00543640` (record lookup by kind) answers for
kind 0xb; a null record or a clear intro byte at +9 answers (1, 0). The
data at record +0x18 then needs its +0xd byte set, and `FUN_00544760`
(the quest-state query) has to answer 0 for kinds 0xc and 0xe (parameter
0xd). `FUN_0059d7c0` (the Seven Tombs record kind 0xd: present, intro set,
state below 2) has to answer 0, data +0x14 has to be clear, and
`FUN_0059d7e0` (that record at state 1) latches data +0x12 when it answers
nonzero; +0x12 then has to read 1. Each of those failures answers (1, 0).

With +0x13 clear or +0xf set the scan block runs instead: data +0x1a and
+0x1c are cleared, `FUN_005537d0` walks the unit chains of the record's
+4 object calling the callback `FUN_0059b820` (0x59b820 pushed as its last
argument; the callback sets +0x1a and +0x1c from a unit it accepts). A
clear +0x1a afterwards answers (0, 1); a set one calls `FUN_005ded90`
(game, the second object, the data's +0x20/+0x24 pair), sets +0x13 and
clears +0x12, and answers (0, 0).

Otherwise the outputs take (0, 1) and +0x11 gates the rest. Clear +0x11
keeps (0, 1). `FUN_005dc5c0` (the axis-gap distance between the second
object and the +0x20/+0x24 pair) over 2 (unsigned) sets +0x19, clears
+0x18, calls `FUN_005ded90` with the same pair and answers (0, 0) -- the
walk block. Within 2: `FUN_00552f60` looks the unit up (game, type 2, the
data's +0x38 id); null answers (0, 1). `unit_pos` (0x620870) fills the
frame pair, +4 goes on its first word, `unit_room` (0x620bb0) answers the
room, and `FUN_0064e7b0` probes free spots for shapes 1, 2 then 3 (room,
pair, shape, 0x3c01, 0). A nonzero probe reaches the relocate block:
`FUN_00554ea0` (game, second object, room, x+4, y, 0, 0) nonzero sets +0xf
and +0x14; both ways the answer stays (0, 1).

## The oracle

The twelve callees are hooked with answers from the case: the record
lookup, the quest query (per kind), the two Seven Tombs probes, the
distance, the unit lookup, `unit_pos` (writing the frame pair), the room,
the three free-spot probes (per shape), the relocate, the move and the
chain scan (whose handler stands in for the callback: it writes +0x1a and
+0x1c from the case). The rig seeds a pattern-filled data block, the
record (+4 the data, +9 the intro byte, +0x18 the state pointer) and the
0x40-byte state block, calls the entry and reads back the two outputs,
the state image and the ordered call log. `--mutation-check` plants one
defect at a time in the model: the gates, the latch, the scan block, the
walk block, the +4 on the first coordinate, the probe shapes and the flag
stores.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x59F580
NAME = "jerhyn_npc_ai_logic"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALL_LIMIT = 20000

HOOK_REC = 0x543640                # record lookup by kind (fastcall, plain ret)
HOOK_QUEST = 0x544760              # quest-state query (ECX game, EDX kind, stack 0xd)
HOOK_NOTSTARTED = 0x59D7C0         # the Seven Tombs record probe, answers AL
HOOK_ATSTATE1 = 0x59D7E0           # the same record at state 1, answers AL
HOOK_DIST = 0x5DC5C0               # axis-gap distance (ECX object, EDX x, stack y)
HOOK_FINDUNIT = 0x552F60           # unit lookup (ECX game, EDX type, stack id)
HOOK_POS = 0x620870                # unit_pos (unit, out x y), RET 8
HOOK_ROOM = 0x620BB0               # unit_room (unit), RET 4
HOOK_FREE = 0x64E7B0               # free-spot probe (room, pair, shape, 0x3c01, 0)
HOOK_RELOC = 0x554EA0              # the relocate (game, second object, room, x, y, 0, 0)
HOOK_MOVE = 0x5DED90               # the move (game, second object, x, y), RET 8
HOOK_CBSCAN = 0x5537D0             # the unit-chain scan with callback, RET 8
CB_ADDR = 0x59B820                 # the callback FUN_0059b820 pushed as its last arg
OP_CODE = 0x3C01                   # the fourth argument of the free-spot probes
REC_KIND = 0xB                     # the record kind the entry asks for
STATE_SIZE = 0x40                  # the data block the entry reads and writes
BLOCK_SIZE = 0x20                  # the filler blocks
A1_FILL = 0x11111111               # what the first output pointer starts as
A2_FILL = 0x22222222               # what the second output pointer starts as


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def initial_state(desc, seed):
    """The 0x40-byte data block before the call: pattern filler with the
    case's bytes and words at the offsets the entry uses."""
    img = bytearray(pattern(STATE_SIZE, seed))
    img[0x0D] = desc["s0d"]
    img[0x0F] = desc["s0f"]
    img[0x11] = desc["s11"]
    img[0x12] = desc["s12"]
    img[0x13] = desc["s13"]
    img[0x14] = desc["s14"]
    struct.pack_into("<I", img, 0x20, desc["s20"])
    struct.pack_into("<I", img, 0x24, desc["s24"])
    struct.pack_into("<I", img, 0x38, desc["s38"])
    return img


class Rig:
    """One emulator; the hooks answer from the case being run, so nothing
    carries over between cases."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        self.current = None
        self.log = []
        m = self.machine
        m.hook(HOOK_REC, self._rec, 0)
        m.hook(HOOK_QUEST, self._quest, 1)
        m.hook(HOOK_NOTSTARTED, self._notstarted, 0)
        m.hook(HOOK_ATSTATE1, self._atstate1, 0)
        m.hook(HOOK_DIST, self._dist, 1)
        m.hook(HOOK_FINDUNIT, self._findunit, 1)
        m.hook(HOOK_POS, self._pos, 2)
        m.hook(HOOK_ROOM, self._room, 1)
        m.hook(HOOK_FREE, self._free, 5)
        m.hook(HOOK_RELOC, self._reloc, 5)
        m.hook(HOOK_MOVE, self._move, 2)
        m.hook(HOOK_CBSCAN, self._cbscan, 2)

    def _reg(self, reg):
        return self.machine.mu.reg_read(reg)

    def _rec(self, e):
        kind = self._reg(UC_X86_REG_EDX)
        self.log.append(("rec", kind))
        return 0 if self.current["desc"]["rec_null"] else self.current["_rec"]

    def _quest(self, e):
        kind = self._reg(UC_X86_REG_EDX)
        self.log.append(("quest", kind, e.arg(0)))
        desc = self.current["desc"]
        return desc["q12"] if kind == 0xC else desc["q14"]

    def _notstarted(self, e):
        self.log.append(("notstarted",))
        return self.current["desc"]["notstarted"]

    def _atstate1(self, e):
        self.log.append(("atstate1",))
        return self.current["desc"]["atstate1"]

    def _dist(self, e):
        self.log.append(("dist", self._reg(UC_X86_REG_ECX),
                         self._reg(UC_X86_REG_EDX), e.arg(0)))
        return self.current["desc"]["dist"]

    def _findunit(self, e):
        qtype = self._reg(UC_X86_REG_EDX)
        self.log.append(("findunit", qtype, e.arg(0)))
        return 0 if self.current["desc"]["unit_null"] else self.current["_unit"]

    def _pos(self, e):
        desc = self.current["desc"]
        self.log.append(("pos", e.arg(0)))
        e.w32(e.arg(1), desc["posx"])
        e.w32(e.arg(1) + 4, desc["posy"])
        return desc["posy"]

    def _room(self, e):
        self.log.append(("room", e.arg(0)))
        return self.current["desc"]["room"]

    def _free(self, e):
        pair = e.arg(1)
        self.log.append(("free", e.arg(0), e.r32(pair), e.r32(pair + 4),
                         e.arg(2), e.arg(3), e.arg(4)))
        desc = self.current["desc"]
        shape = e.arg(2)
        return {1: desc["free1"], 2: desc["free2"], 3: desc["free3"]}[shape]

    def _reloc(self, e):
        self.log.append(("reloc", self._reg(UC_X86_REG_ECX),
                         self._reg(UC_X86_REG_EDX), e.arg(0), e.arg(1),
                         e.arg(2), e.arg(3), e.arg(4)))
        return self.current["desc"]["reloc"]

    def _move(self, e):
        self.log.append(("move", self._reg(UC_X86_REG_ECX),
                         self._reg(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    def _cbscan(self, e):
        self.log.append(("cbscan", self._reg(UC_X86_REG_ECX),
                         self._reg(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        desc = self.current["desc"]
        state = self.current["_state"]
        self.machine.mu.mem_write(state + 0x1A, b"\x01" if desc["cb_seen"] else b"\x00")
        self.machine.w32(state + 0x1C, desc["cb_id"])
        return 0

    def run(self, case):
        m = self.machine
        self.current = case
        self.log = []
        desc = case["desc"]
        seed = case["seed"]
        filler = pattern(BLOCK_SIZE, seed)
        blocks = []
        for _ in range(6):
            block = m.alloc(BLOCK_SIZE, zero=False)
            m.mu.mem_write(block, filler)
            blocks.append(block)
        game, obj2, data, rec, state, unit = blocks
        case["_game"] = game
        case["_obj2"] = obj2
        case["_data"] = data
        case["_rec"] = rec
        case["_state"] = state
        case["_unit"] = unit
        m.w32(rec + 4, data)
        m.mu.mem_write(rec + 9, bytes([desc["rec9"] & 0xFF]))
        m.w32(rec + 0x18, state)
        m.mu.mem_write(state, bytes(initial_state(desc, seed)))
        arg1p = m.alloc(4)
        m.w32(arg1p, A1_FILL)
        arg2p = m.alloc(4)
        m.w32(arg2p, A2_FILL)
        m.call(FUNC, arg1p, arg2p, ecx=game, edx=obj2, limit=CALL_LIMIT)
        return {"a1": m.r32(arg1p),
                "a2": m.r32(arg2p),
                "state": m.read(state, STATE_SIZE),
                "log": tuple(self.log)}


def base(**over):
    """The default case: the gates pass, the walk is within 2, the unit
    is found, the first shape probes free and the relocate succeeds."""
    desc = {"rec_null": False, "rec9": 1,
            "s0d": 1, "s0f": 0, "s11": 1, "s12": 1, "s13": 1, "s14": 0,
            "s20": 0x2A, "s24": 0x64, "s38": 0x77,
            "q12": 0, "q14": 0, "notstarted": 0, "atstate1": 0,
            "dist": 0, "unit_null": False, "posx": 0x30, "posy": 0x50,
            "room": 0x90, "free1": 0x555, "free2": 0, "free3": 0,
            "reloc": 0x1234, "cb_seen": False, "cb_id": 0}
    desc.update(over)
    return {"desc": desc, "seed": 0}


def fixed_cases():
    """The fixtures. Defaults: the record and the state gates pass, +0x12 is
    latched, the walk is within 2, shape 1 probes free, the relocate
    succeeds."""
    cases = [
        base(),                                        # 1 the deep success path
        base(rec_null=True),                           # 2 no record: (1, 0)
        base(rec9=0),                                  # 3 the clear intro byte: (1, 0)
        base(s0d=0),                                   # 4 the quest not started: (1, 0)
        base(q12=1),                                   # 5 kind 0xc answers: (1, 0)
        base(q14=1),                                   # 6 kind 0xe answers: (1, 0)
        base(notstarted=1),                            # 7 the Tombs probe: (1, 0)
        base(s14=1),                                   # 8 +0x14 set: (1, 0)
        base(atstate1=1, s12=0),                       # 9 the latch sets +0x12
        base(atstate1=0, s12=0),                       # 10 +0x12 stays clear: (1, 0)
        base(s13=0),                                   # 11 the scan block, callback quiet: (0, 1)
        base(s13=0, cb_seen=True, cb_id=0x42),         # 12 the scan block, callback fired: (0, 0)
        base(s0f=1),                                   # 13 the scan block via +0xf: (0, 1)
        base(s11=0),                                   # 14 no walk pending: keeps (0, 1)
        base(dist=3),                                  # 15 the walk block: (0, 0)
        base(dist=2),                                  # 16 the distance at the bound
        base(unit_null=True),                          # 17 no unit: (0, 1)
        base(free1=0, free2=0x777),                    # 18 the relocate via shape 2
        base(free1=0, free2=0, free3=0),               # 19 no free spot: (0, 1)
        base(reloc=0),                                 # 20 the relocate fails: keeps (0, 1)
        base(posx=0xFFFFFFFC),                         # 21 the first coordinate wraps
        base(atstate1=1, s12=1),                       # 22 the latch keeps +0x12
    ]
    for i, case in enumerate(cases):
        case["seed"] = 100 + i
    return cases


def random_case(rng):
    """A random mix: gates on both sides, the latch, the scan block, the
    walk bound, the unit lookup, the probe shapes, the relocate and the
    callback."""
    def byte():
        return rng.choice([0, 1, rng.randrange(256)])

    def word():
        return rng.choice([0, rng.randrange(1 << 16), 0xFFFFFFFC])
    return {"desc": {
        "rec_null": rng.randrange(8) == 0,
        "rec9": byte(),
        "s0d": byte(), "s0f": rng.randrange(4) == 0,
        "s11": byte(), "s12": byte(), "s13": rng.randrange(4) != 0, "s14": rng.randrange(6) == 0,
        "s20": rng.randrange(1 << 16), "s24": rng.randrange(1 << 16),
        "s38": rng.randrange(1 << 16),
        "q12": rng.randrange(3) == 0, "q14": rng.randrange(4) == 0,
        "notstarted": rng.randrange(4) == 0, "atstate1": rng.randrange(2) == 0,
        "dist": rng.choice([0, 1, 2, 3, 0x1E, 0x1F, rng.randrange(1 << 32)]),
        "unit_null": rng.randrange(6) == 0,
        "posx": word(), "posy": word(), "room": rng.randrange(1, 1 << 16),
        "free1": rng.randrange(3) == 0, "free2": rng.randrange(4) == 0,
        "free3": rng.randrange(5) == 0,
        "reloc": rng.randrange(3) == 0,
        "cb_seen": rng.randrange(2) == 0,
        "cb_id": rng.choice([0, rng.randrange(1 << 16), 0xFFFFFFFF])},
        "seed": rng.randrange(1 << 20)}


OBSERVABLES = ("a1", "a2", "state", "log")

MUTATIONS = ("rec9_ignored", "started_gate_ignored", "quest12_skipped",
             "quest14_skipped", "notstarted_ignored", "s14_gate_ignored",
             "atstate1_not_latched", "s12_gate_ignored",
             "blockD_first_cond_ignored", "blockD_second_cond_ignored",
             "cb_saw_gate_ignored", "d_move_skipped", "d_flags_missing",
             "dist_gate_inverted", "dist_gate_offbyone", "blockE_flags_wrong",
             "step10_args_wrong", "s11_gate_ignored", "unit_null_ignored",
             "x4_add_ignored", "free_first_skipped", "free_results_ignored",
             "reloc_zero_sets_flags", "reloc_flags_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                if isinstance(left, (bytes, bytearray)) or isinstance(right, (bytes, bytearray)):
                    for j in range(min(len(left or b""), len(right or b""))):
                        if left[j] != right[j]:
                            return (f"first difference at +0x{j:x}: got=0x{left[j]:02x} "
                                    f"want=0x{right[j]:02x}")
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def done(a1, a2, log, img):
    """The model's answer: the two outputs, the state image, the log."""
    return {"a1": a1, "a2": a2, "state": bytes(img), "log": tuple(log)}


def model(case, mutation=None):
    """What the function should do, from the case description; independent of
    the run."""
    desc = case["desc"]
    log = []
    img = initial_state(desc, case["seed"])
    game, obj2 = case["_game"], case["_obj2"]
    data, unit = case["_data"], case["_unit"]
    s20, s24 = desc["s20"], desc["s24"]

    log.append(("rec", REC_KIND))
    rec_ok = (not desc["rec_null"]) and desc["rec9"] != 0
    if mutation == "rec9_ignored":
        rec_ok = not desc["rec_null"]
    if not rec_ok:
        return done(1, 0, log, img)
    if img[0x0D] == 0 and mutation != "started_gate_ignored":
        return done(1, 0, log, img)
    log.append(("quest", 0xC, 0xD))
    if desc["q12"] != 0 and mutation != "quest12_skipped":
        return done(1, 0, log, img)
    log.append(("quest", 0xE, 0xD))
    if desc["q14"] != 0 and mutation != "quest14_skipped":
        return done(1, 0, log, img)
    log.append(("notstarted",))
    if desc["notstarted"] != 0 and mutation != "notstarted_ignored":
        return done(1, 0, log, img)
    if img[0x14] != 0 and mutation != "s14_gate_ignored":
        return done(1, 0, log, img)
    log.append(("atstate1",))
    if desc["atstate1"] != 0 and mutation != "atstate1_not_latched":
        img[0x12] = 1
    if img[0x12] != 1 and mutation != "s12_gate_ignored":
        return done(1, 0, log, img)

    if (img[0x13] == 0 and mutation != "blockD_first_cond_ignored") or \
            (img[0x0F] != 0 and mutation != "blockD_second_cond_ignored"):
        img[0x1A] = 0
        struct.pack_into("<I", img, 0x1C, 0)
        log.append(("cbscan", data, 0, 0, CB_ADDR))
        if desc["cb_seen"]:
            img[0x1A] = 1
            struct.pack_into("<I", img, 0x1C, desc["cb_id"])
        if img[0x1A] != 0 or mutation == "cb_saw_gate_ignored":
            if mutation != "d_move_skipped":
                log.append(("move", game, obj2, s20, s24))
            if mutation != "d_flags_missing":
                img[0x13] = 1
                img[0x12] = 0
            return done(0, 0, log, img)
        return done(0, 1, log, img)

    a1, a2 = 0, 1
    if mutation == "step10_args_wrong":
        a1, a2 = 1, 0
    if img[0x11] != 1 and mutation != "s11_gate_ignored":
        return done(a1, a2, log, img)
    log.append(("dist", obj2, s20, s24))
    far = (desc["dist"] & 0xFFFFFFFF) > 2
    if mutation == "dist_gate_inverted":
        far = not far
    elif mutation == "dist_gate_offbyone":
        far = (desc["dist"] & 0xFFFFFFFF) >= 2
    if far:
        if mutation == "blockE_flags_wrong":
            img[0x18] = 1
            img[0x19] = 0
        else:
            img[0x19] = 1
            img[0x18] = 0
        log.append(("move", game, obj2, s20, s24))
        return done(0, 0, log, img)

    log.append(("findunit", 2, desc["s38"]))
    found = 0 if desc["unit_null"] else unit
    if found == 0 and mutation != "unit_null_ignored":
        return done(0, 1, log, img)
    log.append(("pos", found))
    x4 = desc["posx"]
    if mutation != "x4_add_ignored":
        x4 = (desc["posx"] + 4) & 0xFFFFFFFF
    log.append(("room", found))
    shapes = ((1, desc["free1"]), (2, desc["free2"]), (3, desc["free3"]))
    if mutation == "free_first_skipped":
        shapes = shapes[1:]
    for shape, value in shapes:
        log.append(("free", desc["room"], x4, desc["posy"], shape, OP_CODE, 0))
        hit = value != 0
        if mutation == "free_results_ignored":
            hit = False
        if hit:
            log.append(("reloc", game, obj2, desc["room"], x4, desc["posy"], 0, 0))
            if desc["reloc"] != 0:
                if mutation != "reloc_flags_missing":
                    img[0x0F] = 1
                    img[0x14] = 1
            elif mutation == "reloc_zero_sets_flags":
                img[0x0F] = 1
                img[0x14] = 1
            return done(0, 1, log, img)
    return done(0, 1, log, img)


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(exe)
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(fixed))))
    return check_cases(rig, cases, mutation)


def check_cases(rig, cases, mutation):
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} desc={summarize(case['desc'])} "
                        f"{key}: {describe(key, got[key], want[key])}")
    return None


def summarize(desc):
    return (f"rec9={desc['rec9']} s0d={desc['s0d']} s11={desc['s11']} "
            f"s12={desc['s12']} s13={desc['s13']} s14={desc['s14']} "
            f"dist={desc['dist']:#x} free1={desc['free1']:#x} reloc={desc['reloc']:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()