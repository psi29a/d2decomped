# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0050a2d0 (glide_sprite_texture_setup) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python glide_sprite_texture_setup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0050a2d0

`FUN_0050a2d0` (0x50a2d0..0x50a44a, EDI the sprite record, no stack words,
plain RET) sizes the texture of a glSprite.cpp sprite record and fills its s / t
extents; video-drivers.md's "Src/glSprite.cpp" section describes the record:
`+4` width, `+8` height, `+0x14` / `+0x18` the texture size, `+0x1c` its area,
`+0x20..+0x2c` the s / t extents, `+0x30` the larger side's log2, `+0x34` the
aspect index. Seven callers invoke it (FUN_0050acc0 glide_unit_cel_draw and the
slot helpers FUN_0050b0d0, FUN_0050b190, FUN_0050b230, FUN_0050b500,
FUN_0050b690, FUN_0050b720).

    tw = ladder(record +4)          # >0x80 -> 0x100, >0x40 -> 0x80, >0x20 -> 0x40,
                                    # >0x10 -> 0x20, else (w > 8) * 8 + 8, signed
    th = ladder(record +8)          # the same ladder
    record +0x14 = tw; record +0x18 = th
    big = max(tw, th)
    record +0x30 = log2(big)        # 0x100 -> 8, 0x80 -> 7, 0x40 -> 6, 0x20 -> 5,
                                    # 0x10 -> 4, 8 -> 3
    if tw == th:
        record +0x34 = 0
    elif th > tw:                   # taller: double tw up to three times
        k = the least i in 0..2 with 2**(i+1) * tw > th, else 3
        record +0x14 = th >> k      # the width field takes the shrunk height
        record +0x34 = TAB_TALL[k]  # 0x72f258: 0, -1, -2, -3
    else:                           # wider: double th up to three times
        k = the least i in 0..2 with 2**(i+1) * th > tw, else 3
        record +0x18 = tw >> k      # the height field takes the shrunk width
        record +0x34 = TAB_WIDE[k]  # 0x72f268: 0, 1, 2, 3
    ans = FUN_0050dd30()            # the perspective query, nstack 0: the dword at
                                    # 0x7c9148, then its +0 when +4 is set, else 0
    record +0x1c = tw * th          # the final stored sizes, int product
    if ans == 0:
        record +0x20 = 0.0
        record +0x24 = float(width / tw)       # the record's input width
        record +0x28 = 1.0 - float(height / th) # the record's input height
        record +0x2c = 1.0
    else:
        record +0x20 = 0.0
        record +0x24 = 1.0
        record +0x28 = 0.0         # the second FSTP pops the FLDZ zero
        record +0x2c = 1.0
    EAX at return = ans

The rig hooks the perspective query and calls the real function with EDI at a
sentinel-filled record block; the observables are the hook log, the six integer
fields (+0x14, +0x18, +0x1c, +0x30, +0x34), the four float fields as raw dwords
(+0x20..+0x2c), the result and ESP. The divisions are by powers of two of
values below 2**21, so the x87 results are exact and the model's float32
rounding matches. `--mutation-check` plants one defect per run in the model; a
mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x50A2D0
NAME = "glide_sprite_texture_setup"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
PERSP = 0x50DD30                   # FUN_0050dd30, the perspective query
TAB_TALL = 0x72F258                # the aspect index table of the taller sprite
TAB_WIDE = 0x72F268                # the aspect index table of the wider sprite
REC_SIZE = 0x40
LIMIT = 100000
KEYS = ("result", "log", "tw", "th", "prod", "f20", "f24", "f28", "f2c",
        "lg", "tab", "esp")


def ladder(x, mutation):
    """The power-of-two ladder 8..256 with signed compares; defects shift it."""
    v = (x & M32) if mutation == "ladder_cmp_unsigned" else x
    if mutation == "ladder_ge_128":
        if v >= 0x80:
            return 0x100
    elif v > 0x80:
        return 0x80 if mutation == "ladder_top_dropped" else 0x100
    if v > 0x40:
        return 0x80
    if v > 0x20:
        return 0x40
    if v > 0x10:
        return 0x20
    if mutation == "ladder_bottom_ge":
        return 16 if v >= 8 else 8
    if mutation == "ladder_floor_16":
        return 16
    return 16 if v > 8 else 8


def log2_of(side, mutation):
    """The larger side's log2 (3..8); defects shift the map or take the smaller."""
    table = {0x100: 8, 0x80: 7, 0x40: 6, 0x20: 5, 0x10: 4, 0x8: 3}
    value = table[side]
    return value + 1 if mutation == "log2_map_off" else value


def shrink_count(small, large, mutation):
    """The doubling count k: the least i in 0..2 with 2**(i+1) * small > large,
    else 3; defects change the cap or the count."""
    cap = 4 if mutation == "k_cap_four" else 3
    k = 0
    side = small
    while True:
        side *= 2
        if side > large:
            return k + 1 if mutation == "k_off_by_one" else k
        k += 1
        if k >= cap:
            return k


def f32(value):
    """The raw dword of a float32, rounding like x87's FSTP."""
    return int.from_bytes(struct.pack("<f", value), "little")


def parse(case, mutation, tab_tall, tab_wide):
    """The model: the six integer fields, the four float fields and the result."""
    w, h, persp = case
    tw = ladder(w, mutation)
    th = ladder(h, mutation)
    big, small = (tw, th) if tw >= th else (th, tw)
    if mutation == "log2_of_min":
        big = small
    lg = log2_of(big, mutation)
    tw_out, th_out, tab = tw, th, 0
    if tw != th:
        if th > tw:                             # the taller sprite
            k = shrink_count(tw, th, mutation)
            if mutation == "tw_unadjusted":
                tab_base = tab_tall
            else:
                tw_out = th >> k
                tab_base = tab_tall if mutation != "tables_swapped" \
                    else tab_wide
            if mutation == "shrink_wrong_side":
                th_out = th >> k
                tw_out = tw
            if mutation == "tab_sign_flip":
                tab = (-tab_base[k]) & M32 if k < len(tab_base) else 0
            else:
                tab = tab_base[k] & M32 if k < len(tab_base) else 0
        else:                                   # the wider sprite
            k = shrink_count(th, tw, mutation)
            if mutation == "th_unadjusted":
                tab_base = tab_wide
            else:
                th_out = tw >> k
                tab_base = tab_wide if mutation != "tables_swapped" \
                    else tab_tall
            if mutation == "shrink_wrong_side":
                tw_out = tw >> k
                th_out = th
            if mutation == "tab_sign_flip":
                tab = (-tab_base[k]) & M32 if k < len(tab_base) else 0
            else:
                tab = tab_base[k] & M32 if k < len(tab_base) else 0
    if mutation == "square_tab_one" and tw == th:
        tab = 1
    prod = (w * h) & M32 if mutation == "prod_uses_inputs" \
        else (tw_out * th_out) & M32
    persp_on = (persp != 0) if mutation != "persp_guard_inverted" else (persp == 0)
    if persp_on:
        f20, f24 = f32(0.0), f32(1.0)
        f28 = f32(1.0) if mutation == "persp_t0_one" else f32(0.0)
        f2c = f32(0.0) if mutation == "persp_t1_zero" else f32(1.0)
    else:
        f20 = f32(1.0) if mutation == "f20_one" else f32(0.0)
        divisor_s = th_out if mutation == "s1_uses_th" else tw_out
        divisor_t = tw_out if mutation == "t_uses_tw" else th_out
        s1 = w / divisor_s
        t0 = h / divisor_t
        if mutation == "t_not_flipped":
            f28 = f32(t0)
        else:
            f28 = f32(1.0 - t0)
        f24 = f32(s1)
        f2c = f32(0.0) if mutation == "f2c_zero" else f32(1.0)
    eax = 0 if mutation == "eax_zeroed" else persp & M32
    return {"result": ("ret", eax), "log": () if mutation == "persp_call_dropped"
            else (("persp",),), "tw": tw_out & M32, "th": th_out & M32,
            "prod": prod, "f20": f20, "f24": f24, "f28": f28, "f2c": f2c,
            "lg": lg, "tab": tab, "esp": None}


class Rig:
    """The emulated game with the perspective query hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.rec = machine.alloc(REC_SIZE)
        machine.mu.mem_write(self.rec, bytes((i * 11 + 5) & 0xFF
                                             for i in range(REC_SIZE)))
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        self.tab_tall = tuple(machine.r32(TAB_TALL + 4 * i) for i in range(4))
        self.tab_wide = tuple(machine.r32(TAB_WIDE + 4 * i) for i in range(4))
        machine.hook(PERSP, self.on_persp, 0)

    def on_persp(self, machine):
        self.events.append(("persp",))
        return self.answers["persp"]

    def run(self, case):
        w, h, persp = case
        machine = self.machine
        self.events = []
        self.answers = {"persp": persp}
        machine.w32(self.rec + 4, w & M32)
        machine.w32(self.rec + 8, h & M32)
        machine.call(FUNC, regs={"edi": self.rec}, limit=LIMIT)
        rec = self.rec
        return {"result": ("ret", machine.mu.reg_read(UC_X86_REG_EAX)),
                "log": tuple(self.events),
                "tw": machine.r32(rec + 0x14), "th": machine.r32(rec + 0x18),
                "prod": machine.r32(rec + 0x1c),
                "f20": machine.r32(rec + 0x20), "f24": machine.r32(rec + 0x24),
                "f28": machine.r32(rec + 0x28), "f2c": machine.r32(rec + 0x2c),
                "lg": machine.r32(rec + 0x30), "tab": machine.r32(rec + 0x34),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(w=64, h=64, persp=0):
    return (w, h, persp)


def fixed_cases():
    """(width, height, perspective answer): the ladder rungs and their edges,
    the square and the k = 1..3 doublings on both sides, the negative inputs
    of the signed compares and the perspective split."""
    return [
        case(),                                   # 64x64 square, no perspective
        case(w=64, h=64, persp=1),                # the square under perspective
        case(w=128, h=64, persp=0),               # wider, k = 1
        case(w=8, h=256, persp=0),                # taller, k = 3
        case(w=64, h=256, persp=0),               # taller, k = 2
        case(w=128, h=256, persp=0),              # taller, k = 1
        case(w=256, h=8, persp=0),                # wider, k = 3
        case(w=200, h=8, persp=0),                # the top ladder rung, k = 3
        case(w=128, h=128, persp=0),              # equal at the 0x80 rung
        case(w=4, h=8, persp=0),                  # the bottom rung: 8x8 square
        case(w=-5, h=64, persp=0),                # negative width, signed ladder
        case(w=8, h=4, persp=0),                  # the bottom rung of both sides
        case(w=17, h=8, persp=1),                 # wider, k = 2, perspective
        case(w=0, h=0, persp=1),                  # zero inputs, perspective
        case(w=256, h=256, persp=0),              # equal at the top rung
        case(w=300, h=17, persp=1),               # taller cut of 300x17, perspective
        case(w=33, h=65, persp=1),                # 64x128 taller, k = 1
        case(w=-200, h=8, persp=0),               # a large negative width
    ]


MUTATIONS = (
    "ladder_ge_128", "ladder_cmp_unsigned", "ladder_top_dropped",
    "ladder_bottom_ge", "ladder_floor_16", "log2_map_off", "log2_of_min",
    "square_tab_one", "k_cap_four", "k_off_by_one", "shrink_wrong_side",
    "tw_unadjusted", "th_unadjusted", "tables_swapped", "tab_sign_flip",
    "persp_guard_inverted", "persp_t0_one", "persp_t1_zero", "t_not_flipped",
    "s1_uses_th", "t_uses_tw", "prod_uses_inputs", "f20_one", "f2c_zero",
    "eax_zeroed", "persp_call_dropped",
)


def random_case(rng):
    """Random widths and heights (mostly within the ladder's range, one run in
    twenty larger) and perspective answers of both kinds."""
    big = rng.randrange(20) == 0
    span = (1 << 21) if big else 700
    w = rng.randrange(-300, span) if big else rng.randrange(-300, 600)
    h = rng.randrange(-300, span) if big else rng.randrange(-300, 600)
    persp = rng.choice([0, 1, 0x7FFFFFFF, -1])
    return case(w=w, h=h, persp=persp)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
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
        want = parse(spec, mutation, rig.tab_tall, rig.tab_wide)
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