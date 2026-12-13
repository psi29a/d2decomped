# SPDX-License-Identifier: GPL-3.0-or-lent
"""Verify FUN_005087a0 (popup_list_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python popup_list_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005087a0

FUN_005087a0 takes a fastcall object (ECX) and asserts its type word is 0xb — the popup-list
tag documented in d2win-messages.md, whose selected row lives at +0x464. A wrong type dies
through the abort trio with id 0xc6. The dword at +8 must then set bits in BOTH gate masks at
0x6ce270 and 0x6ce268 or the call answers 0 without touching anything else. With a mask that
passes, FUN_004fb180 runs (three constant 0x3f bytes pushed) and its low byte is kept; a
rect block {c-5, d-e-5, f+c+5, d+5} built from the object's +0xc/+0xe/+0x10/+0x14/+0x18
fields goes to FUN_004f62a0 (rect outline) alongside 0xff; the same four values plus the kept
byte and a trailing 2 go to FUN_004f6300 (rect mode); d2d_set_font(1) follows; then, when the
signed count at +0x40 is positive, rows walk from +0x44 in 0x84-byte steps calling
FUN_00502320 per row with ECX=row, EDX=c and stack (d + 20*(i-n+1), flags, 0) where flags are
3 exactly when the row index equals the selected row at +0x464, and 0 otherwise (the SETNZ
writes a 1 for a mismatch that the following SUB-1 turns back into 0). The main path answers
1 either way.

## The oracle

Cases build their own popup object with chosen c/d/e/f fields, mask, count and selected row,
reset both gate masks (mode 1 clears the second one so only the first test passes), preset
what FUN_004fb180 returns and hook each callee inertly while recording its arguments in call
order. Base cases compare that log against a Python model that reads the object fields and
recomputes the derived values, plus the outcome (ret 1, ret 0 or Fatal 0xc6). Modes cover a
wrong type, a one-sided gate failure, single-row happy paths, a negative count, a three-row
walk whose selected row zeroes its flags, a wrap-around pointer offset with d near zero and an
empty count. Mutants `mask_either_gate`, `outline_rect_raw_c_d`, `glyph_ptr_no_scale5` and
`sentinel_ignored` plant an OR-shaped gate test, unoffset rect fields, glyph pointers without
the x5 scale and flags that ignore the selected row; each is caught when a generated case
shows the mutant's expectation disagreeing with the real run.

Harness note: FUN_004fb180 cleans 12 bytes (RET 0xc) even though the caller pushes four slots,
so its hook pops three args to match reality; FUN_00502320 takes one fastcall pair plus three
stack args (RET 0xc).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5087A0
NOTED_AT = 0x408090       # the abort paths' id recorder (assert_caller_address)
PRINT_FATAL = 0x408A60    # inert printer
EXIT_HERE = 0x681E09      # the -1 exit thunk; the hook raises instead of leaving
GEN = 0x4FB180            # three 0x3f bytes in, low byte of the return is kept
OUTLINE = 0x4F62A0        # rect outline: block pointer + 0xff
RECT_MODE = 0x4F6300      # rect mode: c-5, d+5, f+c+5, d-e-5, byte, 2
SET_FONT = 0x502EF0       # d2d_set_font(1)
GLYPH_TOP = 0x502320      # per row: ECX=row pointer, EDX=c, stack (ptr, flags, 0)
GATE_A = 0x6CE270         # first mask test on the +8 dword
GATE_B = 0x6CE268         # second mask test; failing either answers 0
ROW_SIZE = 0x84           # rows start at +0x44 and step 0x84 bytes
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached an abort path instead of returning."""

    def __init__(self, code):
        self.code = code


def u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ids = []             # ids the abort paths pushed into NOTED_AT
        self.log = []             # (name, payload) in real call order
        self._answer = 0          # what GEN returns next

    def set_answer(self, value):
        self._answer = u32(value)

    def install(self):
        m = self.machine

        def noted(e):
            self.ids.append(u32(e.arg(0)))
            return 0

        m.hook(NOTED_AT, noted, 0)

        def print_fatal(e):
            return 0

        m.hook(PRINT_FATAL, print_fatal, 0)

        def die(e):
            raise Fatal(self.ids[-1] if self.ids else -1)

        m.hook(EXIT_HERE, die, 1)

        def gen(e):
            self.log.append(("gen", (u32(e.arg(0)), u32(e.arg(1)), u32(e.arg(2)))))
            return self._answer

        m.hook(GEN, gen, 3)

        def outline(e):
            block = e.arg(0) & 0xFFFFFFFF
            words = tuple(u32(v) for v in struct.unpack("<4I", m.read(block, 16)))
            self.log.append(("outline", (words, u32(e.arg(1)))))
            return 0

        m.hook(OUTLINE, outline, 2)

        def rect_mode(e):
            args = tuple(u32(e.arg(i)) for i in range(6))
            self.log.append(("mode", args))
            return 0

        m.hook(RECT_MODE, rect_mode, 6)

        def set_font(e):
            self.log.append(("font", u32(m.mu.reg_read(UC_X86_REG_ECX))))
            return 0

        m.hook(SET_FONT, set_font, 0)

        def glyph_top(e):
            row = u32(m.mu.reg_read(UC_X86_REG_ECX))
            c = u32(m.mu.reg_read(UC_X86_REG_EDX))
            args = tuple(u32(e.arg(i)) for i in range(3))
            self.log.append(("glyph", (row, c) + args))
            return 0

        m.hook(GLYPH_TOP, glyph_top, 3)


def rect_fields(rng):
    """c/d/e/f values for the case; d stays modest so derived rects stay interesting."""
    return rng.randrange(2, 512), rng.randrange(2, 512), rng.randrange(0, 64), rng.randrange(0, 64)


def build(machine, seed, rig):
    """One case: popup object with chosen fields; returns the observable contract."""
    rng = random.Random(seed)
    mode = seed % 7
    c, d, e, f = rect_fields(rng)

    n_rows = 1 if mode in (2, 6) else (-2 if mode == 3 else rng.randrange(0, 8))
    obj_size = max(0x468, 0x44 + max(n_rows, 0) * ROW_SIZE)
    o = u32(machine.alloc(obj_size, zero=True))
    machine.w32(o, 0xB if mode != 0 else 3)          # the type word; mode 0 breaks it
    mask = rng.randrange(1, 0xFFFF)                  # +8: gates test this dword's bits
    machine.w32(o + 8, mask)
    machine.w32(o + 0xC, c); machine.w32(o + 0x10, d)
    machine.w32(o + 0x14, f); machine.w32(o + 0x18, e)
    machine.w32(o + 0x40, n_rows)                    # signed count at +0x40

    machine.mu.mem_write(GATE_A, struct.pack("<I", 0xFFFFFFFF))
    if mode == 1:                                    # one-sided gate failure
        machine.w32(GATE_B, u32(~mask))              # first test passes, second fails
    else:
        machine.mu.mem_write(GATE_B, struct.pack("<I", 0xFFFFFFFF))

    sentinel = rng.randrange(0, 4)
    if mode == 4:                                    # a three-row walk hits the selected row
        n_rows = 3
        machine.w32(o + 0x40, 3)
        sentinel = rng.randrange(0, 3)
    machine.w32(o + 0x464, sentinel)

    byte = rng.randrange(0, 0x100)                   # GEN's low byte is what the case keeps
    rig.set_answer(byte | (rng.randrange(1, 0xFE0000) & ~0xFF))

    outcome = ("fatal", 0xC6) if mode == 0 else (("ret", 0) if mode == 1 else ("ret", 1))
    cfg = dict(machine=machine, o=o, mask=mask, n=n_rows, sentinel=sentinel, byte=byte & 0xFF,
               c=c, d=d, e=e, f=f, mode=mode, outcome=outcome)
    return cfg


def model_rect_words(cfg):
    """Rect fields recomputed from the case; mutants adjust these."""
    u = lambda v: u32(v)
    return (u(cfg["c"] - 5), u(cfg["d"] - cfg["e"] - 5), u(cfg["f"] + cfg["c"] + 5), u(cfg["d"] + 5))


def model_log(cfg, mutant=None):
    """The expected log for this case; a mutant tweaks one derivation."""
    want = []
    if cfg["mode"] in (0, 1):
        return want
    c, d, e, f = cfg["c"], cfg["d"], cfg["e"], cfg["f"]
    u = lambda v: u32(v)
    words = model_rect_words(cfg)
    if mutant == "outline_rect_raw_c_d":             # no +/-5 offsets and no f in the mix
        words = (u(c), u(d - e), u(f + c), u(d))
    want.append(("gen", (0x3F, 0x3F, 0x3F)))
    want.append(("outline", (words, 0xFF)))
    mode_args = [words[0], u(d + 5), words[2], words[1], cfg["byte"], 2]
    if mutant == "mode_rect_raw":                    # rect mode reads unoffset fields too
        mode_args = [u(c), u(d), u(f + c), u(d - e), cfg["byte"], 2]
    want.append(("mode", tuple(mode_args)))
    want.append(("font", 1))
    if cfg["n"] > 0:
        for i in range(cfg["n"]):
            row = cfg["o"] + 0x44 + i * ROW_SIZE
            scale = 5 if mutant != "glyph_ptr_no_scale5" else 1
            ptr = u32(d + u(i - cfg["n"] + 1) * scale * 4)
            flags = 3 if i == cfg["sentinel"] else 0
            if mutant == "sentinel_ignored":
                flags = 3
            want.append(("glyph", (row, c, ptr, flags, 0)))
    return want


def verify(machine, rig, cfg, claim=None):
    """Base: the real run must match the built contract. With a mutant claim: report whether
    this case shows the mutant's expectation disagreeing with what really happened."""
    rig.ids.clear()
    rig.log.clear()

    try:
        got = u32(machine.call(FUNC, ecx=cfg["o"], limit=CALL_LIMIT))
        outcome = ("ret", got)
    except Fatal as err:
        outcome = ("fatal", err.code)

    true_outcome = cfg["outcome"]
    if claim is None:
        want = model_log(cfg)
        if outcome != true_outcome or rig.log != want:
            raise CaseFailure(
                f"run gave {outcome} log={rig.log[:6]}, contract says {true_outcome} "
                f"log={want[:6]}") from None
        if outcome[0] == "fatal" and not rig.ids:
            raise CaseFailure("the abort path recorded no id before dying") from None
        return False

    # the mutant's prediction; anything outside its modes keeps the real answer
    if claim == "mask_either_gate":                  # an OR-shaped test would pass one-sided masks
        return cfg["mode"] == 1                      # true on the mode whose gate fails for real
    if claim in ("outline_rect_raw_c_d", "glyph_ptr_no_scale5", "sentinel_ignored"):
        want = model_log(cfg, mutant=claim)          # these mutants keep the outcome but shift arguments
        return rig.log != want
    raise ValueError(f"unknown claim {claim!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261410)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made, rig)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}, mode {(seed+made)%7}): "
                             f"{err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005087a0 popup_list_draw")

    if args.mutation_check:
        claims = ("mask_either_gate", "outline_rect_raw_c_d", "glyph_ptr_no_scale5",
                  "sentinel_ignored")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 42:       # each mode recurs within seven seeds
                cfg = build(machine, args.seed + 9100 + probe, rig)
                try:
                    caught = verify(machine, rig, cfg, claim=claim)
                except CaseFailure as err:
                    raise SystemExit(f"mutant {claim} broke the harness on seed "
                                     f"{args.seed + 9100 + probe}: {err}") from None
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005087a0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()