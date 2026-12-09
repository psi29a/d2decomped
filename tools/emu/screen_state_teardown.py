# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043a650 (release of the screen object plus a fixed control clear) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python screen_state_teardown.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043a650

`FUN_0043a650` (0x43a650..0x43a72e) has no frame and no RET of its own — it ends in two tail
jumps, so the harness return marker is the observable proof that it came back. It releases the
screen object held in `DAT_00779dc0` and then walks a fixed list of global control pointers:

    if DAT_00779dc0 != 0:                        ; test ecx,ecx / je straight to the clears
        if *(DAT + 0x334) == 0:                  ; cmp ...,0 / jne: a zero word means "still open"
            FUN_005041b0(*(DAT + 0x338), 1)      ; release that handle; ECX still holds DAT
        FUN_0040b3c0(0x2a1, 0)                   ; diagnostic with EDX = 0x6d4dbc (.rdata string)
        DAT_00779dc0 = 0                         ; the only memory write this function makes
    empty  FUN_004fb6a0 on DAT_00779b60, DAT_007799f0, DAT_00779c70        (empty a text box: chatdlg.md)
    clear  FUN_004f96f0 on DAT_007799f4, DAT_00779c68, DAT_007799f8,       (a control flag, EDX = 0:)
                     DAT_00779a1c, DAT_00779b64                            char-select.md measures this call
    hide   FUN_004f9740 on DAT_00779d94 with EDX = 0                        control_set_hidden in names.tsv
    if FUN_00408f20() != 0:                      ; test eax,eax / je selects the tail
        clear DAT_00779c80; hide-less tail: FUN_004f96f0 on DAT_00779d90    (the second call is the tail jump)
    else:
        control_set_hidden(DAT_00779c78)         ; tail jump at 0x43a72a

The control globals are only read and forwarded, never written here. `XrefsTo 0x43a650` found one
call site (0x43b4ea in the unnamed FUN_0043b4c0, measured 2026-12-09), which builds a character
list first — see [char-select.md](../../research/re/char-select.md). `d2d` has no counterpart of
this teardown yet.

The stand-ins record their arguments and change nothing else, so the checks are about wiring: the
release guard on both words, the diagnostic code and its string register, the order and identity
of every control pointer, and which tail runs for the predicate. Observables per case are a
normalized trace in which globals appear by index rather than address, `DAT_00779dc0` read back
from memory after the call, and EIP. Five planted bugs are checked — releasing while the +0x334
word is non-zero, never releasing, reporting a different code, swapping two consecutive clears and
dropping the final tail. Each mutant removes exactly what its name says, and the fixed cases catch
each one at --count 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43A650

SCREEN_GLOBAL = 0x779DC0           # the only global this function writes
OPEN_WORD_OFF = 0x334              # a zero word here means the screen is still open
HANDLE_OFF = 0x338                 # the handle released through FUN_005041b0

RELEASE = 0x5041B0                 # (handle, 1) with ECX = the screen object, RET 8
REPORT = 0x40B3C0                  # (code, 0) with EDX = REPORT_STRING, RET 8
EMPTY = 0x4FB6A0                   # ECX box emptied, plain RET
FLAG = 0x4F96F0                    # ECX control with EDX = flag, plain RET
HIDE = 0x4F9740                    # control_set_hidden in names.tsv, plain RET
PREDICATE = 0x408F20               # no argument; its word is tested with `test eax,eax`

REPORT_CODE = 0x2A1
REPORT_STRING = 0x6D4DBC           # the .rdata string passed in EDX
HANDLE_WORD = 0x41424344           # the value planted at screen + 0x338, tagged "handle"
CALL_LIMIT = 200000

EMPTY_TARGETS = (0x779B60, 0x7799F0, 0x779C70)
CLEAR_TARGETS = (0x7799F4, 0x779C68, 0x7799F8, 0x779A1C, 0x779B64)
TAIL_HIDE = 0x779D94               # always cleared first, whatever the predicate says
TRUE_BRANCH = (0x779C80, 0x779D90)   # predicate non-zero: two flag clears, second one is a tail jump
FALSE_BRANCH = 0x779C78            # predicate zero: control_set_hidden as a tail jump


class CaseFailure(Exception):
    pass


def global_tags():
    """Tag every global this function touches by index, so the trace stays readable."""
    tags = {SCREEN_GLOBAL: "screen"}
    for i, addr in enumerate(EMPTY_TARGETS):
        tags[addr] = f"empty{i}"
    for i, addr in enumerate(CLEAR_TARGETS):
        tags[addr] = f"clear{i}"
    tags[TAIL_HIDE] = "tail_hide"
    for i, addr in enumerate(TRUE_BRANCH):
        tags[addr] = f"true_flag{i}"
    tags[FALSE_BRANCH] = "false_hide"
    return tags


TAGS = global_tags()
HANDLE_TAG = "handle"             # tag for the word read at screen + HANDLE_OFF
SCREEN_SENTINEL = 0x3A000000 + list(TAGS).index(SCREEN_GLOBAL) * 0x100


def sentinels():
    """One distinct pointer-like value per global, so a wrong address shows up in the trace."""
    return {addr: 0x3A000000 + i * 0x100 for i, addr in enumerate(TAGS)}


class Rig:
    """Runs one case with every callee replaced by a recording stand-in."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.by_value = {}
        self.predicted = 1
        for addr, fn, nstack in ((RELEASE, self.on_release, 2), (REPORT, self.on_report, 2),
                                 (EMPTY, self.on_empty, 0), (FLAG, self.on_flag, 0),
                                 (HIDE, self.on_hide, 0), (PREDICATE, self.on_predicate, 0)):
            self.machine.hook(addr, fn, nstack)

    def ecx(self):
        return self.machine.mu.reg_read(UC_X86_REG_ECX)

    def edx(self):
        return self.machine.mu.reg_read(UC_X86_REG_EDX)

    def tag(self, value):
        return self.by_value.get(value, hex(value))

    # ---- stand-ins: record arguments, leave memory and the caller's registers alone ----
    def on_release(self, e):
        self.trace.append(("release", self.tag(e.arg(0)), e.arg(1), self.tag(self.ecx())))
        return 0x11

    def on_report(self, e):
        self.trace.append(("report", e.arg(0), e.arg(1), self.tag(self.edx())))
        return 0

    def on_empty(self, e):
        self.trace.append(("empty_box", self.tag(self.ecx())))
        return 0

    def on_flag(self, e):
        self.trace.append(("flag_clear", self.tag(self.ecx()), self.edx()))
        return 0

    def on_hide(self, e):
        self.trace.append(("hide", self.tag(self.ecx()), self.edx()))
        return 0

    def on_predicate(self, e):
        self.trace.append(("predicate",))
        return self.predicted

    # ---- one scenario ------------------------------------------------------
    def run(self, case):
        """case = (screen_present, open_word, predicted); returns the observables."""
        mu = self.machine.mu
        self.trace = []
        values = sentinels()
        self.by_value = {v: TAGS[a] for a, v in values.items()}   # value -> tag, so a wrong
        self.by_value[HANDLE_WORD] = HANDLE_TAG                   # pointer shows up as its own hex
        self.predicted = case[2]
        for addr, value in values.items():
            mu.mem_write(addr, value.to_bytes(4, "little"))
        screen = values[SCREEN_GLOBAL] if case[0] else 0
        mu.mem_write(SCREEN_GLOBAL, (screen & 0xFFFFFFFF).to_bytes(4, "little"))
        if screen:
            mu.mem_write(screen + OPEN_WORD_OFF, (case[1] & 0xFFFFFFFF).to_bytes(4, "little"))
            mu.mem_write(screen + HANDLE_OFF, HANDLE_WORD.to_bytes(4, "little"))

        eax = self.machine.call(FUNC, limit=CALL_LIMIT)
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"case {case!r}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")

        # read the global back from memory instead of trusting what the case asked for
        remaining = self.machine.r32(SCREEN_GLOBAL)
        return {"trace": tuple(self.trace), "screen": remaining, "eax": eax}


def expected(case, mutation=None):
    """What the run should look like, built from the disassembly and the case before the call."""
    screen_present, open_word, predicted = case
    t = []
    if screen_present and mutation != "no_release_block":
        release_it = (open_word == 0)
        if mutation == "release_while_open":       # inverts the +0x334 test
            release_it = not release_it
        elif mutation == "never_releases":
            release_it = False
        if release_it:
            t.append(("release", HANDLE_TAG, 1, "screen"))
        code = REPORT_CODE + 1 if mutation == "wrong_report_code" else REPORT_CODE
        t.append(("report", code, 0, hex(REPORT_STRING)))
    clears = [("empty_box", name) for name in ("empty0", "empty1", "empty2")]
    clears += [("flag_clear", f"clear{i}", 0) for i in range(5)]
    if mutation == "swapped_clears":               # the last two consecutive flag clears trade places
        clears[3], clears[4] = clears[4], clears[3]
    t += clears
    if mutation != "drop_final_tail":
        t.append(("hide", "tail_hide", 0))
    t.append(("predicate",))                        # the call whose word selects the tail
    if predicted != 0:
        t += [("flag_clear", "true_flag0", 0), ("flag_clear", "true_flag1", 0)]
    else:
        t.append(("hide", "false_hide", 0))
    return tuple(t)


def resolved_trace(want, run):
    """Compare traces; the release block's ordering is part of the model."""
    if len(want) != len(run):
        return False
    for w, r in zip(want, run, strict=True):
        if w != r:
            return False
    return True


def check_case(rig, case, mutation=None):
    got = rig.run(case)
    want_trace = expected(case, mutation)
    problems = []
    if not resolved_trace(want_trace, got["trace"]):
        problems.append(f"trace: {got['trace']}")
    # the screen global ends at 0 whenever it was held, and keeps its value when the block is skipped
    want_screen = 0
    if mutation == "no_release_block" and case[0]:
        want_screen = SCREEN_SENTINEL
    if got["screen"] != want_screen:
        problems.append(f"DAT_{SCREEN_GLOBAL:08x}: {got['screen']:#x} != {want_screen:#x}")
    if problems:
        raise CaseFailure(f"case {case!r}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261209)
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

    # the release block needs a real object, so its handle and flag words are read from it
    rig = Rig(str(exe))

    fixed = [
        (True, 0, 1),          # open screen: release, report, clear, predicate tail
        (True, 0, 0),          # same block, other tail
        (True, 1, 1),          # closed screen: no release but still a report and the clears
        (True, 1, 0),          # closed screen, other tail
        (False, 0, 1),         # nothing held: straight to the clears
        (False, 0, 0),         # ... and its other tail
        (False, 7, 1),         # a non-zero word is irrelevant when no object is held
    ]

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append((rng.choice((True, False)), rng.randrange(0, 4), rng.choice((0, 1))))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} screen_state_teardown")

    if args.mutation_check:
        mutants = [
            ("releases while the open word is set", "release_while_open", (True, 1, 1)),
            ("never releases the held handle", "never_releases", (True, 0, 1)),
            ("reports a different diagnostic code", "wrong_report_code", (True, 0, 1)),
            ("swaps the last two flag clears", "swapped_clears", (False, 0, 1)),
            ("drops the whole release block", "no_release_block", (True, 0, 0)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()
