# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's hover flag store, FUN_004898d0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u hover_flag_store_and_clear.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004898d0

ECX the flag, EAX unused. DAT_00721e34 takes ECX on the way in, and that flag
gates the char-panel box-table walk FUN_004873a0 (units.md: the hover state).
With the flag clear the hover block goes with it: the six highlight dwords
0x721e3c..0x721e50 take -1 ("or eax,-1") and the four hover dwords
0x7bcbe4, 0x7bcbe8, 0x7bcbf4 and 0x7bcbf8 take 0, the same ten dwords
clear_hover_state (FUN_004879d0) resets. A nonzero flag stores itself and leaves
the ten dwords alone. The call is void at the call sites: d2d_dialog_open
(FUN_004b7cd0) and FUN_004b7eb0 pass 0, FUN_004b8020 passes 1.

The oracle seeds the fifteen dwords with random values before each call, runs
the function and compares them against a model computed from those seeds, so a
skipped dword, a wrong value or a write outside the two blocks shows up as an
observed difference. Five dwords outside the blocks are watched as guards:
0x721e38, 0x721e54, 0x7bcbec, 0x7bcbf0 (the panel mode menu.md describes) and
0x7bcbfc. It also checks the returned EAX, the preserved EBX/ESI/EDI/EBP/ECX,
`ESP` after the plain `RET` and the stop at RET_MAGIC.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4898D0
FLAG = 0x721E34                            # DAT_00721e34: ECX lands here, FUN_004873a0 gates on it
HIGHLIGHT_BASE = 0x721E3C                  # six dwords 0x721e3c..0x721e50, -1 on a clear
HIGHLIGHT_COUNT = 6
HOVER_BASE = 0x7BCBE4                      # four dwords 0x7bcbe4/e8/f4/f8, 0 on a clear
HOVER_OFFSETS = (0x0, 0x4, 0x10, 0x14)
GUARDS = (0x721E38, 0x721E54, 0x7BCBEC, 0x7BCBF0, 0x7BCBFC)   # kept, one of them the panel mode
HIGHLIGHT_CLEAR = 0xFFFFFFFF               # -1 as an unsigned dword
HOVER_CLEAR = 0
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 200


class CaseFailure(Exception):
    pass


class Case:
    """One call: the flag in ECX, the EAX the caller held, and a clean block option."""

    def __init__(self, flag, eax, clean=False):
        self.flag = flag
        self.eax = eax
        self.clean = clean
        self.seeds = {}


def watched():
    """The fifteen dwords the body may write, in address order."""
    addrs = [FLAG]
    addrs += [HIGHLIGHT_BASE + 4 * i for i in range(HIGHLIGHT_COUNT)]
    addrs += [HOVER_BASE + off for off in HOVER_OFFSETS]
    return addrs + list(GUARDS)


def seed_case(machine, case, rng):
    """Starting values for the fifteen dwords; the model reads them back from here."""
    for addr in watched():
        if case.clean and addr in (HIGHLIGHT_BASE + 4 * i for i in range(HIGHLIGHT_COUNT)):
            value = HIGHLIGHT_CLEAR
        elif case.clean and addr in (HOVER_BASE + off for off in HOVER_OFFSETS):
            value = HOVER_CLEAR
        elif case.clean and addr == FLAG:
            value = 0x77
        else:
            value = rng.getrandbits(32)
        machine.w32(addr, value)
        case.seeds[addr] = value


def clears(flag):
    """The reset block runs when the stored flag is clear."""
    return (flag & 0xFFFFFFFF) == 0


def model(case, claim=None):
    """(the dwords after the call, the returned EAX) from the case alone."""
    flag = case.flag & 0xFFFFFFFF
    if claim == "gate_inverted":
        run = flag != 0
    elif claim == "clear_on_every_call":
        run = True
    else:
        run = clears(flag)
    final = dict(case.seeds)
    if claim == "flag_not_stored":
        pass
    else:
        final[FLAG] = flag
    if run:
        count = HIGHLIGHT_COUNT - 1 if claim == "highlight_short_by_one" else HIGHLIGHT_COUNT
        base = HIGHLIGHT_BASE + 4 if claim == "highlight_base_off" else HIGHLIGHT_BASE
        span = HIGHLIGHT_COUNT + 1 if claim == "highlight_covers_seventh" else count
        value = 0 if claim == "highlight_value_zero" else HIGHLIGHT_CLEAR
        for i in range(span):
            final[base + 4 * i] = value
        offsets = list(HOVER_OFFSETS)
        if claim == "hover_short_by_one":
            offsets = offsets[:-1]
        elif claim == "hover_contiguous_range":
            offsets = [0x0, 0x4, 0x8, 0xC]
        for off in offsets:
            final[HOVER_BASE + off] = HOVER_CLEAR if claim != "hover_value_one" else 1
        if claim == "hover_dwords_kept":
            for off in HOVER_OFFSETS:
                final[HOVER_BASE + off] = case.seeds[HOVER_BASE + off]
    answer = case.eax & 0xFFFFFFFF
    if run and claim != "eax_result_not_forced":
        answer = HIGHLIGHT_CLEAR
    return final, answer


CLAIMS = (
    "flag_not_stored",
    "gate_inverted",
    "clear_on_every_call",
    "highlight_value_zero",
    "highlight_short_by_one",
    "highlight_base_off",
    "highlight_covers_seventh",
    "hover_value_one",
    "hover_short_by_one",
    "hover_contiguous_range",
    "hover_dwords_kept",
    "eax_result_not_forced",
)


def fixed_cases():
    """(name, Case): clears from a dirty block and a clean one, flag stores, EAX of -1."""
    return [
        ("clear_from_dirty_state", Case(0, 0x1234)),
        ("flag_one", Case(1, 0xABCD)),
        ("flag_large", Case(0x7FFFFFFF, 0)),
        ("clear_with_eax_minus_one", Case(0, 0xFFFFFFFF)),
        ("clear_with_eax_zero", Case(0, 0)),
        ("flag_two", Case(2, 0x5555AAAA)),
        ("clear_of_a_clean_block", Case(0, 0x9999, clean=True)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        flag = rng.choice([0, 0, 1, 2, rng.getrandbits(32)])
        cases.append(("random", Case(flag, rng.getrandbits(32))))
    return cases


def describe(case):
    return f"flag={case.flag:#x} eax={case.eax:#x}"


def verify(machine, case, claim=None, rng=None):
    """One real call against the model, or against a bent model when a claim is given."""
    seed_case(machine, case, rng)
    want, want_answer = model(case, claim)
    sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
    answer = machine.call(ADDR, ecx=case.flag, limit=CALL_LIMIT,
                          regs={"eax": case.eax, "ebx": EBX_IN, "esi": ESI_IN,
                                "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    for addr, want_value in want.items():
        got = machine.r32(addr)
        if got != (want_value & 0xFFFFFFFF):
            diffs.append(f"dword {addr:#x}: got {got:#x}, the model wants "
                         f"{want_value & 0xFFFFFFFF:#x}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"EAX came back {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != sp + 4:
        diffs.append(f"ESP left at {machine.mu.reg_read(UC_X86_REG_ESP):#x}, the plain RET wants "
                     f"{sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                                 (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN),
                                 (UC_X86_REG_ECX, case.flag & 0xFFFFFFFF)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the hover flag store of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, case, rng=rng)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_004898d0 hover_flag_store_and_clear")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, case, claim, rng=rng)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_004898d0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()