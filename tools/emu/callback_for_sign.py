# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004693b0 (callback_for_sign) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python callback_for_sign.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004693b0

FUN_004693b0 (0x4693b0..0x469413) takes one signed value in ECX and no stack
argument, and ends in a plain `ret`. It picks one of two callback slots by that
value's sign, checks the pointer with IsBadCodePtr and tail-jumps into it:

    if (ecx > 0)  p = DAT_0x7a7404;            ; test ecx,ecx / jle 0x4693ed
    else if (ecx < 0) p = DAT_0x7a7408;        ; jge 0x469410 takes ecx == 0 to the ret
    else return;
    if (p == 0) return;
    if (IsBadCodePtr(p)) {                     ; call dword ptr [0x6cc34c], stdcall
        FUN_00408090(0x383 or 0x38b);          ; the source line of this site
        FUN_00408a60(&DAT_0x6cc837, <that address>, <the line>);
        FUN_00681e09(-1);                      ; crt_exit, it does not come back
    }
    jmp dword ptr [slot]

The two slots belong to the key-control table: FUN_004694a0 zeroes both on the
key-config reset and d2d_keyconfig_assign (0x469c20) writes DAT_0x7a7408. The
sibling dispatchers press_callback_dispatch (0x44c4d0) and
release_callback_dispatch (0x44c520) reach the same shape through other slots.
The one caller in the image is cursor_step_by_record_delta (0x44c400), which
hands it the cursor divided by six once the cursor passes 0x78
(cursor-step-by-record-delta.md).

The report is the internal-error path of runtime-support.md: the helper
FUN_00408090 is `mov eax,[esp]; ret`, so it hands back its caller's return
address and pops nothing, and the caller pops the three words after the report.

The oracle puts a stand-in at each slot and calls the real code. Each stand-in
returns its own value, so the answer says which slot the tail jump went through;
the null slots, the zero argument and both error arms are cases of their own.
IsBadCodePtr, the assert helper, the report and the exit are replaced too, and
the exit stand-in raises, which is what game.exe's crt_exit does. Fixed cases
cover both signs, the zero argument, a null slot on each side and a bad pointer
on each side; the planted bugs are a sign test read unsigned, the zero argument
taking the positive slot, the two slots traded, a dropped null check, an
inverted IsBadCodePtr result, a wrong tag or line in the report, a dropped
report, a wrong exit value, a dropped exit and the wrong stand-in reached.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4693B0
POS_SLOT = 0x7A7404            # DAT_0x7a7404, the slot a positive argument takes
NEG_SLOT = 0x7A7408            # DAT_0x7a7408, the slot a negative argument takes
BAD_PTR = 0x6CC34C             # the IsBadCodePtr import slot (stdcall)
ASSERT = 0x408090              # assert_caller_address: mov eax,[esp]; ret
REPORT = 0x408A60              # the internal-error report; the caller pops 0xc
EXIT = 0x681E09                # crt_exit's caller; it does not come back
TAG = 0x6CC837                 # &DAT_0x6cc837, the report's first word
OTHER_TAG = 0x6CC830           # the dword below it, for a planted wrong tag
LINE_POS = 0x383               # the line of this site on the positive side
LINE_NEG = 0x38B               # the line of this site on the negative side
LINE_OFF = 0x384               # a planted wrong line
TAIL_POS = 0x11110001          # what the positive slot's stand-in returns
TAIL_NEG = 0x22220002          # what the negative slot's stand-in returns
LIMIT = 200_000

MUTATIONS = (
    "sign_test_unsigned",       # the sign test reads ECX as unsigned
    "zero_takes_positive",      # ecx == 0 runs the positive slot
    "slots_swapped",            # the two slots trade places
    "null_check_dropped",       # a null slot still reaches IsBadCodePtr
    "bad_result_inverted",      # a good pointer is treated as bad
    "tag_wrong",                # the report gets the dword below the tag
    "assert_line_wrong",        # the report's line is 0x384
    "report_dropped",           # the report does not run
    "exit_value_wrong",         # crt_exit is called with 0
    "exit_dropped",             # the exit does not run
    "tail_target_wrong",        # the jump reaches the other stand-in
)

Case = namedtuple("Case", "ecx pos neg bad")


class FatalPath(RuntimeError):
    """The internal-error exit was reached, which game.exe never returns from."""


class Rig:
    """Runs one case against the real code with the five callees replaced."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.tail_pos = self.tail(TAIL_POS)
        self.tail_neg = self.tail(TAIL_NEG)
        slot = machine.r32(BAD_PTR)
        name, _ = machine.slots[slot]
        machine.slots[slot] = (name, self.on_bad)
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def tail(self, value):
        """A stand-in the tail jump can land on, returning `value`."""
        machine = self.machine
        addr = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[addr] = (f"tail_{value:x}", lambda e: (value, 0))
        return addr

    def on_bad(self, current):
        self.events.append(("bad", current.arg(0)))
        return self.case.bad, 1

    def on_assert(self, current):
        self.events.append(("assert", current.arg(0)))
        return 0x4693D2                       # the address after the call site

    def on_report(self, current):
        self.events.append(("report", current.arg(0), current.arg(1), current.arg(2)))
        return 0

    def on_exit(self, current):
        self.events.append(("exit", current.arg(0)))
        raise FatalPath("crt_exit ran")

    def run(self, case):
        machine = self.machine
        machine.w32(POS_SLOT, case.pos)
        machine.w32(NEG_SLOT, case.neg)
        self.events = []
        self.case = case
        try:
            answer = machine.call(ADDR, ecx=case.ecx & 0xFFFFFFFF, limit=LIMIT)
        except FatalPath:
            return None, list(self.events), True
        return answer, list(self.events), False


def model(case, mutation):
    """What the call leaves, from the case's inputs alone."""
    events = []
    if mutation == "sign_test_unsigned":
        side = "pos" if (case.ecx & 0xFFFFFFFF) > 0 else "none"
    elif case.ecx > 0:
        side = "pos"
    elif case.ecx < 0:
        side = "neg"
    else:
        side = "none"
    if mutation == "zero_takes_positive" and side == "none":
        side = "pos"
    if mutation == "slots_swapped":
        side = {"pos": "neg", "neg": "pos"}.get(side, side)
    if side == "none":
        return 0, events, False
    slot = POS_SLOT if side == "pos" else NEG_SLOT
    line = LINE_POS if side == "pos" else LINE_NEG
    pointer = case.pos if slot == POS_SLOT else case.neg
    other = case.neg if slot == POS_SLOT else case.pos
    if pointer == 0 and mutation != "null_check_dropped":
        return 0, events, False
    if pointer == 0:
        # the planted bug drops the null check; the jump it would make is not
        # modelled, so the extra call is all it shows
        return 0, events + [("bad", 0)], False
    events.append(("bad", pointer))
    bad = case.bad
    if mutation == "bad_result_inverted":
        bad = 0 if bad else 1
    if bad == 0:
        # the jump lands on whichever stand-in the slot holds; a planted bug
        # sends it to the stand-in of the other slot instead
        if mutation == "tail_target_wrong" and other in model.answers:
            return model.answers[other], events, False
        return model.answers[pointer], events, False
    line_word = LINE_OFF if mutation == "assert_line_wrong" else line
    events.append(("assert", line_word))
    if mutation != "report_dropped":
        tag = OTHER_TAG if mutation == "tag_wrong" else TAG
        events.append(("report", tag, 0x4693D2, line_word))
    if mutation != "exit_dropped":
        events.append(("exit", 0 if mutation == "exit_value_wrong" else 0xFFFFFFFF))
    return None, events, True


model.answers = {}          # stand-in address -> the value it returns, set in main
model.pos = model.neg = 0   # the two stand-in addresses, set in main


def compare(number, case, got, want):
    """got is (answer, events, fatal) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number} ecx={case.ecx:#x}: call log {got[1]}, want {want[1]}")
    if got[2] != want[2]:
        raise SystemExit(f"case {number} ecx={case.ecx:#x}: exit reached {got[2]}, want {want[2]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number} ecx={case.ecx:#x}: answer "
                         f"{got[0] if got[0] is None else hex(got[0])}, want "
                         f"{want[0] if want[0] is None else hex(want[0])}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    pos, neg = model.pos, model.neg
    return [
        Case(1, pos, neg, 0),               # a positive argument, a good pointer
        Case(-1, pos, neg, 0),               # a negative argument, a good pointer
        Case(0, pos, neg, 0),               # zero reaches neither slot
        Case(0x7FFF, 0, neg, 0),             # the positive slot is empty
        Case(-7, pos, 0, 0),                 # the negative slot is empty
        Case(3, pos, neg, 1),               # a bad pointer on the positive side
        Case(-3, pos, neg, 1),               # a bad pointer on the negative side
    ]


def signed(value):
    """A random dword read the way the code's `jle` reads it."""
    return value - (1 << 32) if value >= (1 << 31) else value


def random_cases(rng, n):
    """Random arguments, slots that are empty or hold a stand-in, and a random
    IsBadCodePtr answer, so both arms of the check run often."""
    return [Case(signed(rng.getrandbits(32)),
                 rng.choice((0, model.pos, model.neg)),
                 rng.choice((0, model.pos, model.neg)),
                 rng.getrandbits(1)) for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    model.pos, model.neg = rig.tail_pos, rig.tail_neg
    model.answers = {rig.tail_pos: TAIL_POS, rig.tail_neg: TAIL_NEG}
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (callback_for_sign)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()
