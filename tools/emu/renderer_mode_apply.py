# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f9060 (renderer_mode_apply) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_mode_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f9060

FUN_004f9060 takes one stack word — a mode — and `ret 4`s. It stores the mode
in DAT_0x7d55b8. With the mode 1 it first calls spritecache_reset
(FUN_005ffe30, the mode as its argument), then renderer_after_cutscene
(FUN_004f6080, frontier-ring.md: it asserts DAT_0x7c8cc0, runs
d2d_renderer_activate and the palette reset), and after that call the gfx
cache pass FUN_005ffd40(0, 0x800000, 0x7d000, 0) — the function whose callees
include gfxhash_clear and celdatahash_clear (frontier-ring.md). Any other
mode runs renderer_after_cutscene only. XrefsTo found six unconditional call
sites, three functions (measured 2026-12-16): d2d_cinematic_play
(FUN_00431870) at 0x4318ec with 1 (video-drivers.md "pass 1"), FUN_00435230
at 0x4352ed and 0x435314, and FUN_00482ef0 at 0x483155, 0x483195 and
0x48326f.

## The oracle

The three callees are hooked (nstack 1, 1 and 4, matching their `ret 4` and
`ret 0x10` shapes): the handlers record each call with its arguments. Each
case presets DAT_0x7d55b8 with a sentinel, calls the entry with the mode and
compares the trace against the model, the stored global, the kept
EBX/ESI/EDI sentinels, EIP and the stack pointer (the entry's `ret 4` pops
the mode word, leaving ESP at the stack top). Fixed cases run the modes 1,
0, 2 and 0xFFFFFFFF. Mutants
`no_spritecache_reset`, `spritecache_reset_unconditional`,
`no_after_cutscene`, `mode_arg_not_stored`, `after_cutscene_arg_wrong`,
`gfx_limit_wrong` and `gfx_called_when_mode_zero` plant model faults; each is
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F9060
MODE_GLOBAL = 0x7D55B8
SPRITECACHE_RESET = 0x5FFE30     # ret 4: the mode
AFTER_CUTSCENE = 0x4F6080        # ret 4: the mode
GFX_PASS = 0x5FFD40              # ret 0x10: (0, 0x800000, 0x7d000, 0) on the mode-1 path
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 400
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
FIXED = (1, 0, 2, 0xFFFFFFFF)


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.trace = []

    def install(self):
        def spritecache(e):
            self.trace.append(("spritecache_reset", e.arg(0)))
            return 0

        def after(e):
            self.trace.append(("after_cutscene", e.arg(0)))
            return 0

        def gfx(e):
            self.trace.append(("gfx_pass", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return 0

        self.m.hook(SPRITECACHE_RESET, spritecache, 1)
        self.m.hook(AFTER_CUTSCENE, after, 1)
        self.m.hook(GFX_PASS, gfx, 4)


def model(mode, claim=None):
    """The (trace, stored global) the entry must leave; a claim plants a fault."""
    trace = []
    want_reset = (mode == 1) or claim == "spritecache_reset_unconditional"
    if want_reset and claim != "no_spritecache_reset":
        trace.append(("spritecache_reset", mode))
    if claim != "no_after_cutscene":
        trace.append(("after_cutscene", 0 if claim == "after_cutscene_arg_wrong" else mode))
    if claim == "gfx_called_when_mode_zero":
        trace.append(("gfx_pass", 0, 0x800000, 0x7D000, 0))    # the plant: even off mode 1
    elif mode == 1:
        limit = 0x700000 if claim == "gfx_limit_wrong" else 0x800000
        trace.append(("gfx_pass", 0, limit, 0x7D000, 0))
    stored = SENTINEL if claim == "mode_arg_not_stored" else mode
    return trace, stored


def verify(machine, rig, mode, claim=None):
    machine.w32(MODE_GLOBAL, SENTINEL)
    rig.trace.clear()
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8    # one stack word
    machine.call(FUNC, mode & 0xFFFFFFFF, limit=CALL_LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    want_trace, want_stored = model(mode, claim)
    if rig.trace != want_trace:
        raise CaseFailure(f"trace {rig.trace} want {want_trace} (mode {mode})")
    if machine.r32(MODE_GLOBAL) != want_stored:
        raise CaseFailure(f"DAT_0x7d55b8 = 0x{machine.r32(MODE_GLOBAL):08x} want 0x{want_stored:08x}")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 8:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261248)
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
        if made < len(FIXED):
            mode = FIXED[made]
        else:
            mode = random.Random(seed + made).choice(
                (0, 1, 1, 2, 3, 0x7FFFFFFF, 0xFFFFFFFF))
        try:
            verify(machine, rig, mode)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (mode {mode}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004f9060 renderer_mode_apply")

    if args.mutation_check:
        claims = ("no_spritecache_reset", "spritecache_reset_unconditional",
                  "no_after_cutscene", "mode_arg_not_stored", "after_cutscene_arg_wrong",
                  "gfx_limit_wrong", "gfx_called_when_mode_zero")
        for claim in claims:
            caught = False
            for mode in FIXED:
                try:
                    verify(machine, rig, mode, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004f9060.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()