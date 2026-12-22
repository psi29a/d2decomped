# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's view_scroll_reset at FUN_00476140 against a model of it.

Run: cd tools/emu && ./.venv/bin/python view_scroll_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00476140

    00476140  PUSH ESI                       ; both saved registers, then ECX the view ...
10→    00476141  MOV ESI,ECX                    ; ... and EDX its one value
    00476145  PUSH EDI
    00476146  MOV EDI,EDX
    00476148  JNZ 0x00476169                 ; a null view takes the report below ...
    0047614a  PUSH 0x1dd                     ; ... with line 477
    0047614f  CALL 0x00408090                ; answers the address that call left behind
15→    00476154  PUSH EAX                       ; ... and that answer is passed on with the string ...
    00476155  PUSH 0x6cc837                  ; ... to the reporter ...
    0047615a  CALL 0x00408a60                ; ... which pops nothing, as ADD ESP below asks
    0047615f  ADD ESP,0xc                    ; that line word and those two words go
20→    00476162  PUSH -0x1                      ; exit(-1), a call game.exe does not come back from
    00476164  CALL 0x00681e09
    00476169  CMP dword ptr [ESI + 0xc],0x0  ; the view's first of those two words ...
25→    0047616d  JNZ 0x00476175                 ; ... and its second when that one is zero ...
    0047616f  CMP dword ptr [ESI + 0x10],0x0
    00476173  JZ 0x0047618b                  ; both zero leaves the function, flag and all
30→    00476175  CALL 0x0045ae90                ; the panel state at 0x7a5210 (char-panel.md:369)
    0047617a  CMP EAX,0x3                    ; with both panels open nothing is moved ...
    0047617d  JZ 0x00476188                  ; ... and the code jumps past this call
35→    0047617f  MOV EDX,EDI                    ; otherwise that value ...
    00476181  MOV ECX,ESI                    ; ... goes to 0x4ddb70 with the view
    00476183  CALL 0x004ddb70
    00476188  AND dword ptr [ESI],0xfffffffe ; bit 0 of the view's first word goes
40→    0047618b  POP EDI
    0047618c  POP ESI
    0047618d  RET                            ; plain, and no stack word of this function's own

(`Disasm 00476140..004761A0`, `Disasm 0045AE90..0045AEC0` and `Disasm 0044CA30..0044CA80`, read on
2026-12-22. The panel-state accessor at 0x45ae90 is `MOV EAX,[0x7a5210]; RET` and runs here for real,
so each case plants that word; menu.md:58 says `FUN_0045aea0(state)` keeps that state there and
char-panel.md:369 reads 1 right open, 2 left and 3 both. `XrefsTo 00476140` on that date lists one
call site, 0x44ca59 in `FUN_0044c990`, which loads ECX from `DAT_007a0640` and zeroes EDX first, so
the value this function passes on is 0 there. The two words at +0xc and +0x10 are the view's own;
automap.md:452 reads 0x7a5210 as the side-panel state and game-frontier.md:56 carries this row.)

The claim is that a null view reports line 477 through `FUN_00408a60` with the empty string at
0x6cc837 and the site word 0x476154 that `FUN_00408090` answers, then `FUN_00681e09(-1)`; that with
either view word set and the panel state not 3, 0x4ddb70 takes the view in ECX and that value in EDX;
that bit 0 of the view's first word is cleared whenever those words are not both zero, including when
the state is 3; and that with both zero nothing happens at all. The reporter is hooked with nothing
popped, which the `ADD ESP,0xc` above asks for, and the exit raises here instead of ending the
process. Observables: the call this function makes with its two arguments, the answer that leaves EAX,
the whole view block, seven registers, `ESP` and a window below the entry holding the two saved
registers. Fixed cases walk both view words alone and together, a null view, the state 3 and 2, and a
call whose value is 0 as its only caller sends. `--mutation-check` plants one defect at a time in the
model: `null_test_dropped`, `null_test_inverted`, `null_line_wrong`, `first_word_test_only`,
`both_words_required`, `flag_clear_when_both_zero`, `mode_three_never_skips`,
`mode_test_against_two`, `mode_word_wrong_offset`, `centre_call_dropped`, `argument_order_swapped`,
`second_argument_lost`, `bit_one_also_cleared`, `flag_clear_skipped`,
`eax_holds_the_view`, `entry_words_unmodelled`, `callee_cleans_a_word`,
`report_string_wrong`, `site_word_not_passed_on` and
`exit_code_not_negative_one`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL, x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x476140                          # ECX the view, EDX a value passed on to 0x4ddb70
CENTRE = 0x4DDB70                        # the function it calls with that pair
CENTRE_ANSWER = 0x4D5CA031               # what its hook answers, and so what EAX keeps
MODE_WORD = 0x7A5210                     # the panel state FUN_0045ae90 answers (planted per case)
MODE_OTHER_OFFSET = 0x7A5214             # the neighbour a wrong offset would read
MODE_SKIP = 3                            # both panels open: nothing is moved then
REPORT = 0x408A60                        # FUN_00408a60: takes that string and site word, pops nothing
EXIT = 0x681E09                          # FUN_00681e09: exit(-1), which does not come back here
REPORT_TEXT = 0x6CC837                   # the empty string this report hands it
SITE_WORD = 0x476154                     # what FUN_00408090 answers for this call site
ACCESSOR_RETURN_WORD = 0x47617A          # what the accessor's CALL at 0x476175 leaves there
CALL_RETURN_WORD = 0x476188              # and what the call to 0x4ddb70 overwrites it with
NULL_LINE = 0x1DD                        # line 477: a null view
EXIT_CODE = 0xFFFFFFFF                   # the -1 pushed before that exit
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
BLOCK_SIZE = 0x30                        # the view words this function reads and clears
TOP_OFFSET = 0xC                         # the first of the two view words it compares
SIDE_OFFSET = 0x10                       # the second one
FLAG_WORD = 0x0                          # its first word, whose bit 0 goes
FLAG_CLEAR = 0xFFFFFFFE                  # the mask `AND` uses
MODE_PLANTED_OTHER = 1                   # a state at that neighbour which differs from this case's
NULL_BLOCK = 0x0                         # a null view's own page, mapped so a dropped test reads it
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # this call's return word and no argument of its own
ESP_AFTER_RET = ENTRY_ESP + 4            # its plain `RET` lifts that word only
STACK_DEPTH = 0x20                       # a window below the entry: the two saved registers sit there
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def signed(value):
    """That word read as the value its caller passes."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def incoming_of(case):
    """The registers its caller leaves behind: ECX the view and EDX that value."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed),
            "ecx": NULL_BLOCK if case["null"] else case["block"], "edx": mask(case["value"]),
            "esi": mask(0x3C000000 + seed), "edi": mask(0x60000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def word_at(case, offset):
    """One word of that view's planted bytes."""
    return int.from_bytes(case["image"][offset:offset + 4], "little")


def mode_of(case, mutation=None):
    """The panel state this case plants; a mutant reads the neighbour behind it."""
    index = (MODE_OTHER_OFFSET if mutation == "mode_word_wrong_offset" else MODE_WORD) - MODE_WORD
    return int.from_bytes(case["planted"][index:index + 4], "little")


def outcome(case, mutation=None):
    """("report", line) or ("run", the calls it makes, whether the flag word goes)."""
    null = case["null"]
    if mutation == "null_test_dropped":
        null = False
    elif mutation == "null_test_inverted":
        null = not null
    if null:
        return ("report", 0x1DE if mutation == "null_line_wrong" else NULL_LINE)
    top, side = word_at(case, TOP_OFFSET), word_at(case, SIDE_OFFSET)
    if mutation == "first_word_test_only":
        proceeds = top != 0
    elif mutation == "both_words_required":
        proceeds = top != 0 and side != 0
    else:
        proceeds = top != 0 or side != 0
    if not proceeds:
        return ("run", [], mutation == "flag_clear_when_both_zero")
    state = mode_of(case, mutation)
    if mutation == "mode_three_never_skips":
        skips = False
    elif mutation == "mode_test_against_two":
        skips = state == 2
    else:
        skips = state == MODE_SKIP
    view = NULL_BLOCK if case["null"] else case["block"]
    value = mask(case["value"])
    if skips:
        calls = []
    elif mutation == "centre_call_dropped":
        calls = []
    elif mutation == "argument_order_swapped":
        calls = [(value, view)]
    elif mutation == "second_argument_lost":
        calls = [(view, 0)]
    else:
        calls = [(view, value)]
    return ("run", calls, True if mutation != "flag_clear_skipped" else False)


def answer_of(case, mutation=None):
    """What lands in EAX: that call's answer when it runs, the state word after the accessor."""
    if word_at(case, TOP_OFFSET) == 0 and word_at(case, SIDE_OFFSET) == 0:
        return incoming_of(case)["eax"]                  # neither test ran the accessor
    state = mode_of(case)
    if state == MODE_SKIP:
        return state                                     # FUN_0045ae90's answer stays in EAX
    return case["block"] if mutation == "eax_holds_the_view" else CENTRE_ANSWER


def registers_of(case, mutation=None):
    """The registers it leaves, its EAX over the ones as they came."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    outgoing["eax"] = answer_of(case, mutation)
    return outgoing


def expected_window(case, mutation=None):
    """The window below this call's entry: its pattern plus the words those calls leave."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_words_unmodelled":
        return bytes(image)
    incoming = incoming_of(case)
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))            # this call's own return word
    put(image, STACK_DEPTH - 4, dword(incoming["esi"]))      # PUSH ESI's word
    put(image, STACK_DEPTH - 8, dword(incoming["edi"]))      # then PUSH EDI's
    if word_at(case, TOP_OFFSET) != 0 or word_at(case, SIDE_OFFSET) != 0:
        leave = CALL_RETURN_WORD if mode_of(case) != MODE_SKIP else ACCESSOR_RETURN_WORD
        put(image, STACK_DEPTH - 0xC, dword(leave))          # the last CALL that ran from there
    return bytes(image)


def expected_block(case, clears, mutation=None):
    """The view block a run should leave: its planted bytes and the flag word with or without bit 0."""
    image = bytearray(case["image"])
    if clears:
        keep = 0xFFFFFFFD if mutation == "bit_one_also_cleared" else FLAG_CLEAR
        put(image, FLAG_WORD, dword(word_at(case, FLAG_WORD) & keep))
    return bytes(image)


def expected_calls(line, mutation=None):
    """The two records the report arm leaves; a mutant bends one of their words."""
    text = 0 if mutation == "report_string_wrong" else REPORT_TEXT
    site = 0 if mutation == "site_word_not_passed_on" else SITE_WORD
    code = 0 if mutation == "exit_code_not_negative_one" else EXIT_CODE
    return [("report", text, site, mask(line)), ("exit", code)]


def expected(case, mutation=None):
    """Every observable that case should leave."""
    kind = outcome(case, mutation)
    if kind[0] == "report":
        return {"calls": expected_calls(kind[1], mutation), "registers": None,
                "block": bytes(case["image"]), "window": None, "esp": None}
    calls, clears = kind[1], kind[2]
    esp = ESP_AFTER_RET if mutation != "callee_cleans_a_word" else ENTRY_ESP + 8
    return {"calls": [("centre", view, value) for view, value in calls],
            "registers": registers_of(case, mutation),
            "block": expected_block(case, clears, mutation),
            "window": expected_window(case, mutation), "esp": esp}


MUTATIONS = ("null_test_dropped", "null_test_inverted", "null_line_wrong", "first_word_test_only",
             "both_words_required", "flag_clear_when_both_zero", "mode_three_never_skips",
             "mode_test_against_two", "mode_word_wrong_offset", "centre_call_dropped",
             "argument_order_swapped", "second_argument_lost", "bit_one_also_cleared",
             "flag_clear_skipped", "eax_holds_the_view", "entry_words_unmodelled",
             "callee_cleans_a_word", "report_string_wrong", "site_word_not_passed_on",
             "exit_code_not_negative_one")


class FatalAbort(Exception):
    """The exit(-1) ran: game.exe does not come back from that call."""


class Rig:
    """One emulator with the reporter, the exit and 0x4ddb70 hooked; each case plants its own view."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(EXIT, self.on_exit, 1)
        self.machine.hook(CENTRE, self.on_centre, 0)
        # A null view reads its own page here: both of its words planted at zero is what a dropped
        # test would take for a view with nothing set.
        self.machine.mu.mem_map(NULL_BLOCK, 0x1000, UC_PROT_ALL)

    def on_report(self, machine):
        """FUN_00408a60(string, site, line): record all three and pop nothing."""
        self.calls.append(("report", mask(machine.arg(0)), mask(machine.arg(1)), mask(machine.arg(2))))
        return 0

    def on_exit(self, machine):
        self.calls.append(("exit", mask(machine.arg(0))))
        raise FatalAbort()

    def on_centre(self, machine):
        """The call at 0x476183: the view in ECX and that value in EDX."""
        self.calls.append(("centre", mask(machine.mu.reg_read(x86_const.UC_X86_REG_ECX)),
                           mask(machine.mu.reg_read(x86_const.UC_X86_REG_EDX))))
        return CENTRE_ANSWER

    def plant(self, case):
        """That view's planted bytes at its own base and the state word beside them."""
        machine = self.machine
        machine.mu.mem_write(NULL_BLOCK if case["null"] else case["block"], bytes(case["image"]))
        machine.mu.mem_write(MODE_WORD, bytes(case["planted"]))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))
        self.calls = []

    def run(self, case):
        """Plant the case, call and gather what this function leaves behind."""
        machine = self.machine
        mu = machine.mu
        base = NULL_BLOCK if case["null"] else case["block"]
        self.plant(case)
        try:
            machine.call(FUNC, limit=CALL_LIMIT,
                         ecx=NULL_BLOCK if case["null"] else case["block"], edx=mask(case["value"]),
                         regs={name: incoming_of(case)[name] for name in REGISTERS})
            stopped = None
        except FatalAbort:
            stopped = True
        return {"calls": list(self.calls), "stopped": stopped,
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "block": bytes(mu.mem_read(base, BLOCK_SIZE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, top=0, side=0, state=0, value=0, null=False):
    """One view: those two words, a planted panel state and the value it would pass on."""
    image = bytearray(pattern(BLOCK_SIZE, seed))
    put(image, TOP_OFFSET, dword(mask(top)))
    put(image, SIDE_OFFSET, dword(mask(side)))
    plant = bytearray(pattern(MODE_OTHER_OFFSET + 4 - MODE_WORD, mask(seed + 1)))
    put(plant, 0, dword(mask(state)))                     # the state this case plants ...
    put(plant, MODE_OTHER_OFFSET - MODE_WORD, dword(MODE_PLANTED_OTHER))   # ... and a neighbour that differs
    return {"seed": mask(seed), "null": null, "top": mask(top), "side": mask(side),
            "state": mask(state), "value": mask(value), "image": bytes(image),
            "planted": bytes(plant),
            "block": emu.HEAP + 0x10000 + (mask(seed) % 4096) * BLOCK_SIZE}


def fixed_cases():
    """Either view word alone and both, a null view, the state 3 and 2 and a value of 0."""
    return (case_of(1, top=0x11, side=0, state=0, value=-7),
            case_of(2, top=0, side=0x22, state=1, value=0x33),
            case_of(3, top=0, side=0, state=MODE_SKIP, value=4),
            case_of(4, top=0x11, side=0x22, state=0, null=True),
            case_of(5, top=0x11, side=0, state=MODE_SKIP, value=-1),
            case_of(6, top=0x11, side=0, state=2, value=0x40),
            case_of(7, top=0, side=0x55, state=0, value=0),
            case_of(8, top=0x11, side=0x22, state=5, value=2))


def random_case(rng):
    """Any pair of view words, any panel state and a value around the edges."""
    pool = (0, 1, -1, 2, 0x7FFFFFFF, 0x80000000, rng.randrange(0, 0x40))
    return case_of(rng.getrandbits(24), top=rng.choice(pool), side=rng.choice(pool),
                   state=rng.choice((0, 1, 2, MODE_SKIP, 3, 4, rng.randrange(0, 8))),
                   value=rng.choice(pool))


def describe_case(case):
    """One line naming the case's own inputs."""
    if case["null"]:
        return "a null view"
    return (f"+{TOP_OFFSET:#x}={signed(case['top'])} +{SIDE_OFFSET:#x}={signed(case['side'])} "
            f"state={case['state']} value={signed(case['value'])} word0={word_at(case, FLAG_WORD):#x}")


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
        if want["registers"] is None:
            if not got["stopped"]:
                return f"{where} the run returned instead of ending on exit(-1)"
            continue
        if got["stopped"]:
            last = got["calls"][-1][1] if got["calls"] else 0
            return f"{where} the run ended on exit({last:#x}), the model returns"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} view_scroll_reset "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()