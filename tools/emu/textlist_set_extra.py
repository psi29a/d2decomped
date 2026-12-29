# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's textlist_set_extra at FUN_004fb740 against a model of it.

Run: cd tools/emu && ./.venv/bin/python textlist_set_extra.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fb740

    004fb740  PUSH EBP                       ; a frame, so [EBP+8] reads the one stack word
10→    004fb743  TEST ECX,ECX                   ; ECX the control ...
    004fb745  JNZ 0x004fb766                 ; ... and a null one takes the report below
    004fb747  PUSH 0xfa                      ; line 250
    004fb74c  CALL 0x00408090                ; answers the address that call left behind
15→    004fb751  PUSH EAX                       ; ... and that answer is passed on with the string ...
    004fb752  PUSH 0x6cc837                  ; ... to the reporter ...
    004fb757  CALL 0x00408a60                ; ... which pops nothing, as ADD ESP below asks
    004fb75c  ADD ESP,0xc                    ; that line word and those two words go
20→    004fb75f  PUSH -0x1                      ; exit(-1), a call game.exe does not come back from
    004fb761  CALL 0x00681e09
    004fb766  CMP dword ptr [ECX],0x4        ; a control whose kind is not 4 joins that report ...
25→    004fb769  JZ 0x004fb772                  ; ... from here, with line 251 pushed instead
    004fb76b  PUSH 0xfb
    004fb770  JMP 0x004fb74c
30→    004fb772  MOV EAX,dword ptr [EBP + 0x8]  ; the stack word ...
    004fb775  MOV dword ptr [ECX + 0xa4],EAX ; ... lands at +0xa4 ...
    004fb77b  MOV dword ptr [ECX + 0xa0],EDX ; ... and EDX at +0xa0
    004fb781  MOV EAX,0x1
35→    004fb786  POP EBP
    004fb787  RET 0x4                        ; one stack word comes back with it

(`Disasm 004FB740..004FB7C0` and `Disasm 00408090..004080C0`, read on 2026-12-22; the helper at
0x408090 is `MOV EAX,[ESP]; RET`, so it answers 0x4fb751 for both arms of this one, and it runs here
for real. `XrefsTo 004fb740` on that date lists five call sites in four functions: 0x43268e and
004326be in FUN_004325b0, then FUN_00435580 (0x435625), FUN_004380f0 (0x438160) and FUN_00438560
(0x4385f2). The site at 0x4385f2 pushes -5 with EDX set to -1 right before, which is this convention:
ECX the control, EDX one value and one stack word for the other; FUN_004325b0 pushes 0 with a
computed EDX (frontend-mainmenus.md:232 reads that pair as `-(height / 10)` and 0). names.tsv:1692
listed FUN_00431c90 among those callers, and no reference to 0x4fb740 lies inside it, so its row is
corrected with this oracle; src-frontier.md:86 carries the same list. Nothing here is compared
against d2d: no counterpart in components/.)

The claim is that a null control reports line 250, a control whose kind word is not 4 reports line
251 — both through `FUN_00408a60` with the empty string at 0x6cc837 and that same site word, then
`FUN_00681e09(-1)` — and that a kind-4 control takes EDX to +0xa0 and the stack word to +0xa4,
answers 1, and leaves its frame, ECX, EDX and `ESP` (+8 past this call's entry) as they came. The
report is hooked with nothing popped, which the `ADD ESP,0xc` above asks for, and the exit raises here
instead of ending the process. Observables on the store arm: the answer, seven registers, `ESP`, a
window below this call's entry (its saved frame word) and the whole control block. On the report arm:
the two records those hooks take, the line word among them, and the block left untouched; that arm's
`ESP` and registers are mid-call, so they are left unmodelled there. Fixed cases walk a kind-4 store
of the pair its caller pushes, a null control twice and three kinds that are not 4.
`--mutation-check` plants one defect at a time in the model: `null_test_dropped`,
`null_test_inverted`, `null_arm_line_wrong`, `kind_arm_never_runs`, `kind_word_offset_wrong`,
`store_offsets_swapped`, `low_store_dropped`, `high_store_dropped`, `low_slot_takes_the_answer`,
`abort_also_stores`, `arg_word_off_by_one`, `answer_zero`, `ebp_not_restored`, `entry_words_unmodelled`, `report_string_wrong`, `site_word_not_passed_on`,
`exit_code_not_negative_one` and `abort_trio_on_the_store_arm`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL, x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x4FB740                          # ECX the control, EDX one value, one stack word for the other
REPORT = 0x408A60                        # FUN_00408a60: takes that string and site word, pops nothing
EXIT = 0x681E09                          # FUN_00681e09: exit(-1), which does not come back here
REPORT_TEXT = 0x6CC837                   # the empty string both arms hand the reporter
SITE_WORD = 0x4FB751                     # what FUN_00408090 answers for this call site, both arms
NULL_LINE = 0xFA                         # line 250: a null control
KIND_LINE = 0xFB                         # line 251: a control whose kind is not 4
EXIT_CODE = 0xFFFFFFFF                   # the -1 pushed before that exit
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
KIND_OFFSET = 0x0                        # the control's kind word, compared against KIND_WORD
KIND_WORD = 4                           # the only kind that stores
OTHER_KIND_WORD = 6                      # a different kind, planted at +4 for a wrong offset to read
KIND_OTHER_OFFSET = 0x4
LOW_SLOT = 0xA0                          # where EDX lands
HIGH_SLOT = 0xA4                         # where the stack word lands
ANSWER = 1                               # what a stored control answers
BLOCK_SIZE = 0xC0                        # covers both slots and their neighbours
BLOCK_BASE = emu.HEAP + 0x10000          # the spread of blocks these cases plant, one per seed
NULL_BLOCK = 0x0                         # a null control's own page, mapped so a dropped test reads it
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
WORD_COUNT = 2                           # this call's argument word and a decoy behind it
ENTRY_ESP = SP_INIT - 4 * (WORD_COUNT + 1)   # this call's return word, then those two words
ESP_AFTER_RET = ENTRY_ESP + 8            # its `RET 0x4` lifts the return word and its argument
STACK_DEPTH = 0x20                       # a window below the entry: this function writes none of it
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def dword(value):
    return mask(value).to_bytes(4, "little")


def signed(value):
    """That word read as the value its caller passes."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def incoming_of(case):
    """The registers its caller leaves behind: ECX and EDX are the arguments."""
    seed = case["seed"]
    frame = mask(0x7FFE0000 + seed)
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed),
            "ecx": NULL_BLOCK if case["null"] else case["block"], "edx": mask(case["low"]),
            "esi": mask(0x3C000000 + seed), "edi": frame, "ebp": frame}


def word_at(case, offset):
    """One word of that control's planted bytes."""
    return int.from_bytes(case["image"][offset:offset + 4], "little")


def report_line(case, mutation=None):
    """The line this case's arm pushes, or None when the model stores."""
    null = case["null"]
    if mutation == "null_test_dropped":
        null = False
    elif mutation == "null_test_inverted":
        null = not null
    offset = KIND_OTHER_OFFSET if mutation == "kind_word_offset_wrong" else KIND_OFFSET
    if null:
        return KIND_LINE if mutation == "null_arm_line_wrong" else NULL_LINE
    if word_at(case, offset) != KIND_WORD and mutation != "kind_arm_never_runs":
        return NULL_LINE if mutation == "kind_arm_line_wrong" else KIND_LINE
    return None


def slots_of(case, mutation=None):
    """The words a store should leave, each mutant bending one of them."""
    low, high = mask(case["low"]), mask(case["high"])
    if mutation == "arg_word_off_by_one":
        high = mask(case["decoy"])                       # the word behind it, not this call's argument
    wanted = {LOW_SLOT: low, HIGH_SLOT: high}
    if mutation == "store_offsets_swapped":
        wanted = {LOW_SLOT: high, HIGH_SLOT: low}
    elif mutation == "low_slot_takes_the_answer":
        wanted[LOW_SLOT] = ANSWER
    if mutation == "low_store_dropped":
        del wanted[LOW_SLOT]
    if mutation == "high_store_dropped":
        del wanted[HIGH_SLOT]
    return wanted


def answer_of(mutation=None):
    """What a store answers; 0 is the defect."""
    return 0 if mutation == "answer_zero" else ANSWER


def expected_calls(line, mutation=None):
    """The two records the report arm leaves; a mutant bends one of their words."""
    text = 0 if mutation == "report_string_wrong" else REPORT_TEXT
    site = 0 if mutation == "site_word_not_passed_on" else SITE_WORD
    code = 0 if mutation == "exit_code_not_negative_one" else EXIT_CODE
    return [("report", text, site, mask(line)), ("exit", code)]


def registers_of(case, mutation=None):
    """The registers a store leaves: its answer over EAX and the rest as they came."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    outgoing["eax"] = answer_of(mutation)
    if mutation == "ebp_not_restored":
        outgoing["ebp"] = 0                              # the frame word stays where the call put it
    return outgoing


def expected_window(case, mutation=None):
    """The window around this call's entry: its pattern plus what that call leaves in it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_words_unmodelled":
        return bytes(image)
    put(image, STACK_DEPTH - 4, dword(incoming_of(case)["ebp"]))   # the frame word PUSH EBP saves
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))                  # the return word it pops
    put(image, STACK_DEPTH + 4, dword(mask(case["high"])))         # its argument, still in memory
    put(image, STACK_DEPTH + 8, dword(mask(case["decoy"])))        # and the decoy behind it
    return bytes(image)


MUTATIONS = ("null_test_dropped", "null_test_inverted", "null_arm_line_wrong",
             "kind_arm_never_runs", "kind_word_offset_wrong", "store_offsets_swapped",
             "low_store_dropped", "high_store_dropped", "low_slot_takes_the_answer",
             "abort_also_stores", "arg_word_off_by_one", "answer_zero", "ebp_not_restored",
             "entry_words_unmodelled", "report_string_wrong", "site_word_not_passed_on",
             "exit_code_not_negative_one", "abort_trio_on_the_store_arm")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def expected_block(case, written):
    """The block bytes a call should leave: its planted bytes plus whatever landed in them."""
    image = bytearray(case["image"])
    for offset, value in (written or {}).items():
        image[offset:offset + 4] = dword(value)
    return bytes(image)


def expected(case, mutation=None):
    """Every observable that case should leave."""
    null = case["null"]
    line = report_line(case, mutation)
    if line is not None:
        written = slots_of(case, mutation) if mutation == "abort_also_stores" else {}
        return {"calls": expected_calls(line, mutation), "answer": None, "registers": None,
                "block": expected_block(case, written), "window": None, "esp": None}
    calls = (expected_calls(NULL_LINE if null else KIND_LINE, mutation)
             if mutation == "abort_trio_on_the_store_arm" else [])
    return {"calls": calls, "answer": answer_of(mutation), "registers": registers_of(case, mutation),
            "block": expected_block(case, slots_of(case, mutation)),
            "window": expected_window(case, mutation), "esp": ESP_AFTER_RET}


class FatalAbort(Exception):
    """The exit(-1) ran: game.exe does not come back from that call."""


class Rig:
    """One emulator with the reporter and the exit hooked; each case plants its own control."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(EXIT, self.on_exit, 1)
        # A null control reads its own page here: the kind word planted at 0 is what a dropped test
        # would take for a control's.
        self.machine.mu.mem_map(NULL_BLOCK, 0x1000, UC_PROT_ALL)

    def on_report(self, machine):
        """FUN_00408a60(string, site, line): record all three and pop nothing."""
        self.calls.append(("report", mask(machine.arg(0)), mask(machine.arg(1)), mask(machine.arg(2))))
        return 0

    def on_exit(self, machine):
        self.calls.append(("exit", mask(machine.arg(0))))
        raise FatalAbort()

    def plant(self, case):
        """That control's planted bytes at its own base, and the pattern below this call's entry."""
        machine = self.machine
        machine.mu.mem_write(NULL_BLOCK if case["null"] else case["block"], bytes(case["image"]))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))
        self.calls = []

    def run(self, case):
        """Plant the case, call and gather what this function leaves behind."""
        machine = self.machine
        mu = machine.mu
        base = NULL_BLOCK if case["null"] else case["block"]
        self.plant(case)
        try:
            answer = machine.call(FUNC, mask(case["high"]), mask(case["decoy"]), ecx=base,
                                  edx=mask(case["low"]), limit=CALL_LIMIT,
                                  regs={name: incoming_of(case)[name] for name in REGISTERS})
            stopped = None
        except FatalAbort:
            answer, stopped = None, True
        return {"calls": list(self.calls), "answer": answer, "stopped": stopped,
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "block": bytes(mu.mem_read(base, BLOCK_SIZE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, kind=None, low=0, high=0, decoy=0):
    """One control: that kind word at +0 and a different one at +4, plus the two values."""
    image = bytearray(pattern(BLOCK_SIZE, seed))
    image[KIND_OFFSET:KIND_OFFSET + 4] = dword(KIND_WORD if kind is None else kind)
    image[KIND_OTHER_OFFSET:KIND_OTHER_OFFSET + 4] = dword(OTHER_KIND_WORD)
    return {"seed": mask(seed), "null": kind is None, "kind": kind, "low": mask(low),
            "high": mask(high), "decoy": mask(decoy), "image": bytes(image),
            "block": BLOCK_BASE + (mask(seed) % 4096) * BLOCK_SIZE}


def fixed_cases():
    """A kind-4 store of the pair its caller pushes, a null control twice and three other kinds."""
    return (case_of(1, kind=KIND_WORD, low=-1, high=-5, decoy=0x99),   # what 0x4385f2 sends
            case_of(2, kind=None, low=0xAABBCCDD, high=0x7F, decoy=0),
            case_of(3, kind=5, low=-1, high=0x80000000, decoy=7),
            case_of(4, kind=3, low=0x5A5A5A5A, high=-2, decoy=-2),
            case_of(5, kind=KIND_WORD, low=0x7FFFFFFF, high=1, decoy=2),
            case_of(6, kind=None, low=0, high=0, decoy=0))


def random_case(rng):
    """Any kind word or none, with values around the edges of both registers."""
    kind = rng.choice((None, None, 0, 1, 2, 3, KIND_WORD, KIND_WORD, KIND_WORD, 5,
                       OTHER_KIND_WORD, 7, 0xFFFFFFFC))
    pool = (0, 1, -1, 2, -2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.randrange(0, 0x10000))
    low = rng.choice(pool)
    high = rng.choice(pool)
    decoy = high if rng.randrange(2) else rng.choice(pool)
    return case_of(rng.getrandbits(24), kind=kind, low=low, high=high, decoy=decoy)


def describe_case(case):
    """One line naming the case's own inputs."""
    if case["null"]:
        return "a null control"
    return (f"kind={case['kind']} EDX={signed(case['low'])} word={signed(case['high'])} "
            f"decoy={signed(case['decoy'])}")


def show(calls):
    """The recorded calls as one line."""
    return "[" + ", ".join("(" + ", ".join(f"{value:#x}" for value in call[1:]) + ")"
                           for call in calls) + "]"


def first_difference(found, wanted):
    """Where two byte images differ, as one clause."""
    position = next((offset for offset in range(len(wanted)) if found[offset] != wanted[offset]), -1)
    return f"byte {position:#x}: got={found[position]:#02x} want={wanted[position]:#02x}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expected(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={show(got['calls'])} want={show(want['calls'])}"
        if got["block"] != want["block"]:
            return f"{where} block: {first_difference(got['block'], want['block'])}"
        if want["answer"] is None:
            if not got["stopped"]:
                return f"{where} the run returned instead of ending on exit(-1)"
            continue
        if got["stopped"]:
            last = got["calls"][-1][1] if got["calls"] else 0
            return f"{where} the run ended on exit({last:#x}), the model stores"
        for name, wanted in want["registers"].items():
            if got["registers"][name] != wanted:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={wanted:#x}")
        if got["window"] != want["window"]:
            return f"{where} window: {first_difference(got['window'], want['window'])}"
        if got["esp"] != want["esp"]:
            return f"{where} esp: got={got['esp']:#x} want={want['esp']:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} textlist_set_extra "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()