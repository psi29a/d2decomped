#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044C890 (client_leave_game_teardown): the client's leave-game teardown.

    cd tools/emu && .venv/bin/python client_leave_game_teardown.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x44c890 0x44c930`, 2026-12-17) is: the
teardown frontier-ring.md names for the client's leave-game path and
act1-end.md names for leaving the game. No arguments, plain `RET`, no
stack words of its own; the body is fifteen calls in a fixed order with
four globals read and two cleared. In order: `client_cels_free`
(`FUN_00472bd0`), `palshift_free` (`FUN_00476fb0`) and the free-units pass
(`FUN_004659c0`, collision.md batch 22); then the act global `DAT_007a0634`
is read and, when set, pushed into the Dungeon act free `FUN_0061afd0` (the
callee pops the word) and the global cleared; `spritecache_async_cancel`
(`FUN_005ff3a0`), `client_end_6093e0` (`FUN_005fe070`) and the cache-end
wrapper `FUN_00457420` with ECX zeroed (the wrapper tails into
`lru_cache_end`, `spritecache_reset` and `FUN_00470290`); the view global
`DAT_007a0640` goes into ECX for `view_free` (`FUN_00475fd0`) and the
global is cleared; the automap save-and-free `FUN_00456d80`, `nop_473cf0`
(`FUN_00473cf0`), `list_7b5668_free` (`FUN_004758d0`) and
`client_end_free3` (`FUN_004723c0`) run with ECX still the old view
pointer; then the word at `DAT_007a0488` is pushed into the heap free
`FUN_00409c80` (cdecl, the word stays for a later `ADD ESP,0x10`), which
also cleans the three words `FUN_00681ef0` (memset) takes — `0x7a0480`,
0, `0x80` — and finally `DAT_007a0638` goes into ECX with the string
`0x6d5d1c` in EDX and the words `0x599`, 0 for the tagged free
`FUN_0040b3c0` (the callee pops both; frontier-ring.md's convention). The
call answers whatever the tagged free answers; ECX holds `DAT_007a0638`'s
value and EDX the string at the `RET`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x44c890 0x44c930 /tmp/d.txt

# gaps-runs: 0044c890

The oracle hooks the fifteen callees as recorders — each logs its address,
the ECX and EDX at the call and the stack words above the return address —
and runs the teardown as game.exe's own code with the four globals set per
case. Each case checks the ordered events, EAX (the tagged free's answer),
ECX and EDX at the `RET`, the two cleared globals, EBX/ESI/EDI (the entry
values), EBP 0, ESP and EIP == RET_MAGIC. Fixed cases cover the act global
set and clear, the view global set and clear, the four combinations of the
two, and an incoming ECX of zero. Thirty-five planted bugs are checked:
each of the fifteen calls dropped, the act free run for a clear global or
skipped for a set one, the first two calls swapped, the cache wrapper's ECX
kept instead of zeroed, the view free's ECX zeroed, the free's word or the
memset's destination or count wrong, the tagged free's ECX, line or string
wrong, the act or view global kept, EAX not the answer, ECX or EDX zero at
the `RET`, EBX/ESI/EDI/EBP left clobbered and the `RET` word off.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44C890
ACT_GLOBAL = 0x7A0634                 # the client's one act
VIEW_GLOBAL = 0x7A0640                # the view pointer
FREE_WORD_GLOBAL = 0x7A0488           # the pointer the heap free takes
TAG_GLOBAL = 0x7A0638                 # the block the tagged free takes
MEMSET_DST = 0x7A0480
MEMSET_COUNT = 0x80
TAG_LINE = 0x599
TAG_STRING = 0x6D5D1C
FREE_WORD_SENTINEL = 0x0BEEF00D
TAG_SENTINEL = 0x0BADF00D
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
CALL_LIMIT = 1000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # entry ESP sits 4 below; bare RET

# the fifteen callees in run order: (address, stack words the callee pops,
# stack words above the return address the recorder logs)
CALS_CELS = 0x472BD0                  # client_cels_free
CALS_PALSHIFT = 0x476FB0              # palshift_free
CALS_UNITS = 0x4659C0                 # the free-units pass (collision.md batch 22)
CALS_ACT = 0x61AFD0                   # the Dungeon act free (pops its word)
CALS_ASYNC = 0x5FF3A0                 # spritecache_async_cancel
CALS_END6093 = 0x5FE070               # client_end_6093e0
CALS_CACHE = 0x457420                 # the cache-end wrapper, ECX 0
CALS_VIEW = 0x475FD0                  # view_free
CALS_AUTOMAP = 0x456D80               # the automap save-and-free
CALS_NOP = 0x473CF0                   # nop_473cf0
CALS_LIST = 0x4758D0                  # list_7b5668_free
CALS_END3 = 0x4723C0                  # client_end_free3
CALS_PTR_FREE = 0x409C80              # the heap free (cdecl, word stays)
CALS_MEMSET = 0x681EF0                # memset (cdecl, three words stay)
CALS_TAG_FREE = 0x40B3C0              # the tagged free (pops both words)
CALLED = ((CALS_CELS, 0, 0), (CALS_PALSHIFT, 0, 0), (CALS_UNITS, 0, 0),
          (CALS_ACT, 1, 1), (CALS_ASYNC, 0, 0), (CALS_END6093, 0, 0),
          (CALS_CACHE, 0, 0), (CALS_VIEW, 0, 0), (CALS_AUTOMAP, 0, 0),
          (CALS_NOP, 0, 0), (CALS_LIST, 0, 0), (CALS_END3, 0, 0),
          (CALS_PTR_FREE, 0, 1), (CALS_MEMSET, 0, 3), (CALS_TAG_FREE, 2, 2))

DROPPED = {
    "cels_free_dropped": CALS_CELS,
    "palshift_free_dropped": CALS_PALSHIFT,
    "free_units_dropped": CALS_UNITS,
    "act_free_skipped": CALS_ACT,
    "async_cancel_dropped": CALS_ASYNC,
    "end_6093_dropped": CALS_END6093,
    "cache_wrapper_dropped": CALS_CACHE,
    "view_free_dropped": CALS_VIEW,
    "automap_dropped": CALS_AUTOMAP,
    "nop_dropped": CALS_NOP,
    "list_free_dropped": CALS_LIST,
    "end_free3_dropped": CALS_END3,
    "ptr_free_dropped": CALS_PTR_FREE,
    "memset_dropped": CALS_MEMSET,
    "tag_free_dropped": CALS_TAG_FREE,
}

CLAIMS = tuple(sorted(DROPPED)) + (
    "act_free_unconditional",
    "first_two_swapped",
    "ecx_zero_dropped",
    "view_ecx_zero",
    "ptr_free_arg_zero",
    "memset_count_wrong",
    "memset_dst_wrong",
    "tag_ecx_zero",
    "tag_line_wrong",
    "tag_string_wrong",
    "act_not_cleared",
    "view_not_cleared",
    "eax_not_answer",
    "ecx_at_ret_zero",
    "edx_at_ret_zero",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
    "ret_word_wrong",
)


class Case:
    """One teardown run: the four globals' values and the incoming registers."""

    def __init__(self, act, view, ret, ecx_in, edx_in, seed):
        self.act = _u32(act)
        self.view = _u32(view)
        self.ret = _u32(ret)
        self.ecx_in = _u32(ecx_in)
        self.edx_in = _u32(edx_in)
        self.seed = seed


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


class World:
    """The globals and the recorder events of one run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.ret = 0
        for addr, nstack, nwords in CALLED:
            machine.hook(addr, self._recorder(addr, nwords), nstack)

    def _recorder(self, addr, nwords):
        def fn(machine):
            ecx = machine.mu.reg_read(UC_X86_REG_ECX)
            edx = machine.mu.reg_read(UC_X86_REG_EDX)
            words = tuple(machine.arg(i) for i in range(nwords))
            self.events.append((addr, ecx, edx, words))
            return self.ret if addr == CALS_TAG_FREE else 0
        return fn

    def reset(self, case):
        self.events = []
        self.ret = case.ret
        m = self.machine
        m.w32(ACT_GLOBAL, case.act)
        m.w32(VIEW_GLOBAL, case.view)
        m.w32(FREE_WORD_GLOBAL, FREE_WORD_SENTINEL)
        m.w32(TAG_GLOBAL, TAG_SENTINEL)


def simulate(case, claim):
    """What must happen, bent by the claim; the events, the RET registers
    and the two cleared globals."""
    ecx_in, edx_in = case.ecx_in, case.edx_in
    act, view = case.act, case.view
    events = []

    def add(addr, ecx, edx, words=()):
        events.append((addr, ecx, edx, words))

    head = [CALS_CELS, CALS_PALSHIFT, CALS_UNITS]
    if claim == "first_two_swapped":
        head = [CALS_PALSHIFT, CALS_CELS, CALS_UNITS]
    for addr in head:
        add(addr, ecx_in, edx_in)
    if act != 0 or claim == "act_free_unconditional":
        add(CALS_ACT, ecx_in, edx_in, (act,))
    add(CALS_ASYNC, ecx_in, edx_in)
    add(CALS_END6093, ecx_in, edx_in)
    add(CALS_CACHE, ecx_in if claim == "ecx_zero_dropped" else 0, edx_in)
    add(CALS_VIEW, 0 if claim == "view_ecx_zero" else view, edx_in)
    add(CALS_AUTOMAP, view, edx_in)
    add(CALS_NOP, view, edx_in)
    add(CALS_LIST, view, edx_in)
    add(CALS_END3, view, edx_in)
    add(CALS_PTR_FREE, view, edx_in,
        (0 if claim == "ptr_free_arg_zero" else FREE_WORD_SENTINEL,))
    add(CALS_MEMSET, view, edx_in,
        (0x7A0484 if claim == "memset_dst_wrong" else MEMSET_DST,
         0, 0x40 if claim == "memset_count_wrong" else MEMSET_COUNT))
    add(CALS_TAG_FREE, 0 if claim == "tag_ecx_zero" else TAG_SENTINEL,
        0x6D5D14 if claim == "tag_string_wrong" else TAG_STRING,
        (0x598 if claim == "tag_line_wrong" else TAG_LINE, 0))
    drop = DROPPED.get(claim)
    if drop is not None:
        events = [e for e in events if e[0] != drop]
    eax = 0 if claim == "eax_not_answer" else case.ret
    ecx = 0 if claim == "ecx_at_ret_zero" else TAG_SENTINEL
    edx = 0 if claim == "edx_at_ret_zero" else TAG_STRING
    act_after = act if claim == "act_not_cleared" else 0
    view_after = view if claim == "view_not_cleared" else 0
    regs = {
        "ebx": 0 if claim == "ebx_clobbered" else EBX_KEEP,
        "esi": 0 if claim == "esi_clobbered" else ESI_KEEP,
        "edi": 0 if claim == "edi_clobbered" else EDI_KEEP,
        "ebp": 0xDEADBEEF if claim == "ebp_clobbered" else 0,
        "esp": FINAL_ESP + 4 if claim == "ret_word_wrong" else FINAL_ESP,
    }
    return events, eax, ecx, edx, act_after, view_after, regs


def verify(machine, world, case, claim):
    """Run the real function and compare against the (bent) model."""
    world.reset(case)
    machine.call(FUNC, ecx=case.ecx_in, edx=case.edx_in,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP},
                 limit=CALL_LIMIT)
    mu = machine.mu
    events, eax, ecx, edx, act_after, view_after, regs = simulate(case, claim)
    diffs = []
    if world.events != events:
        diffs.append(f"the run gave {describe_events(world.events)}, "
                     f"the model says {describe_events(events)}")
    for name, want in (("EAX", eax), ("ECX", ecx), ("EDX", edx)):
        got = getattr(mu, "reg_read")({"EAX": UC_X86_REG_EAX, "ECX": UC_X86_REG_ECX,
                                       "EDX": UC_X86_REG_EDX}[name])
        if got != want:
            diffs.append(f"{name} came back {got:#010x}, want {want:#010x}")
    if machine.r32(ACT_GLOBAL) != act_after:
        diffs.append(f"the act global kept {machine.r32(ACT_GLOBAL):#010x}, "
                     f"want {act_after:#010x}")
    if machine.r32(VIEW_GLOBAL) != view_after:
        diffs.append(f"the view global kept {machine.r32(VIEW_GLOBAL):#010x}, "
                     f"want {view_after:#010x}")
    for name, reg, want in (("EBX", UC_X86_REG_EBX, regs["ebx"]),
                            ("ESI", UC_X86_REG_ESI, regs["esi"]),
                            ("EDI", UC_X86_REG_EDI, regs["edi"]),
                            ("EBP", UC_X86_REG_EBP, regs["ebp"]),
                            ("ESP", UC_X86_REG_ESP, regs["esp"])):
        got = mu.reg_read(reg)
        if got != want:
            diffs.append(f"{name} came back {got:#010x}, want {want:#010x}")
    got_eip = mu.reg_read(UC_X86_REG_EIP)
    if got_eip != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got_eip:#010x}, want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def describe_events(events):
    parts = []
    for addr, ecx, edx, words in events:
        w = " ".join(f"{v:#x}" for v in words)
        parts.append(f"{addr:08x}(ecx {ecx:#010x}, edx {edx:#010x}"
                     + (f", [{w}]" if w else "") + ")")
    return " -> ".join(parts) if parts else "no calls"


def fixed_cases():
    return [
        Case(0x0A0B0C0D, 0x0C0D0E0F, 0x11223344, 0xABCDEF01, 0x76543210, 11),
        Case(0, 0, 0x22334455, 0x23456789, 0x11111111, 12),
        Case(0x0E0F1011, 0, 0x33445566, 0x33333333, 0x22222222, 13),
        Case(0, 0x0D0E0F10, 0x44556677, 0x44444444, 0x33333333, 14),
        Case(0x0A0B0C0D, 0x0D0E0F10, 0x55667788, 0x55555555, 0x44444444, 15),
        Case(0x0E0F1011, 0x0C0D0E0F, 0x66778899, 0, 0, 16),
    ]


def make_case(rng):
    act = rng.choice((0, rng.randrange(1, 0x100000000)))
    view = rng.choice((0, rng.randrange(1, 0x100000000)))
    return Case(act, view, rng.randrange(1, 0x100000000),
                rng.randrange(0, 0x100000000), rng.randrange(0, 0x100000000),
                rng.randrange(0, 0x100000000))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            verify(machine, world, case, None)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} client_leave_game_teardown")

    if not args.mutation_check:
        return

    uncaught = []
    for claim in CLAIMS:
        caught_at = None
        for index, case in enumerate(fixed_cases()):
            try:
                verify(machine, world, case, claim)
            except SystemExit as stop:
                caught_at = f"fixed case {index}: {stop}"
                break
        if caught_at is None:
            uncaught.append(claim)
            print(f"NOT caught {claim}")
        else:
            print(f"caught {claim}: {caught_at}")

    if uncaught:
        raise SystemExit("claims not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()
