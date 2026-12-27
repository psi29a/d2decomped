# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the unit layer box FUN_004640a0 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gfx_unit_layer_box.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004640a0

FUN_004640a0 (`0x4640a0..0x464208`, `RET 4`) answers "is this unit's composite
layer ready, and what box does it cover", writing four words to the record ESI
points at. Its three incoming registers are a layer index in EAX (the caller
FUN_00466870 loops it from 0 under `cmp eax,0x10` at 0x466c2a and hands 1 for a
unit without layers), the unit in EDI and the record pointer in ESI; one stack
word travels with them (the caller's own `[ebp-0x18]`, filled by FUN_00621810).

    004640a9  mov edx,ebx / mov ecx,edi / call 0x4dae60   ; cof_has_layer: no such layer answers here
             test eax,eax / je done
    004640ba..004640c7   a 0x48-byte record is memset to zero by the CRT's own (left running)
    004640cd  push -1 / push ebx / lea ecx,[ebp-8] / push ecx / push edx / push edi
    004640d6  call 0x620100                               ; the unit's flag test; it pops one word (RET 4)
    004640de  push eax / push 0                            ; and the block is then reused ...
    004640e6  call 0x4dbb50                               ; ... by this one, which reads six words:
             test eax,eax / je done                       ; 0, the flag byte, the stack word, the frame
    004640f3  push 1 / push 0 / lea ecx,[ebp-0x50] / push ecx   slot, the layer index and -1 (RET 0x18)
    004640fb  call 0x6001f0                               ; the record's resolve
             test eax,eax / je done
    00464108  mov ebx,[ebp-0x14]                          ; what it resolved: the record's +0x3c
             test ebx,ebx / mov [ebp-4],ebx / je done     ; an empty one answers here
    00464116  mov edx,[ebp+8] / cmp edx,[ebp-0x20] / jbe   ; the stack word over the record's +0x30
             ...                                          ; runs the diagnostic of line 0x5df and does not return
    0046413d  call 0x601920 / add eax,-0xc                ; [desc+0xc] - 0xc ...
    0046414a  call 0x620650                               ; ... plus the unit's own x: the record +0
             call 0x6018c0 / lea edx,[eax+ecx+0x18]       ; [desc+4] + that + 0x18: the record +8
    00464164  call 0x601950 / call 0x6206b0               ; [desc+0x10] + the unit's y + 0xc: the +4
             mov ecx,[ebp-4] / call 0x6018f0              ; less [desc+8] less 0x18: the record +0xc
    00464191  cmp eax,0x20 / jge                          ; both spans are grown to 0x20 when they are
    004641b8  cmp ecx,0x20 / jge                          ; under it, each edge by half the shortfall
    004641cf  call 0x4da0b0 / 004da0d0 / 004da0f0          ; the unit's motion record +0x34/+0x38/+0x3c:
             add [esi],eax / add [esi+8],eax              ; its x to both x words, y+z to both y words
             mov eax,1                                     ; and 1 back

The record's fields read from the caller side (cursor-units.md "The hit test
after the selectable test"): +0 against +8 are the x pair and +4 against +0xc
the y pair, the point test comparing them at 0x466c0a..0x466c1f.

## The oracle

Every helper is answered from the case: the layer gate, the unit's flag test,
the record fill and the resolve each answer with this case's word, and the
resolve plants both the resolved descriptor pointer (the record's +0x3c) and
its +0x30 bound, which nothing in this chain writes. The four descriptor fields
and the unit's own x/y words are planted too; the descriptor accessors
(0x6018c0/0f0/920/950), the motion record helpers and the CRT `memset` run for
real, and the diagnostic trio of 0x408090 / 0x408a60 / 0x681e09 is hooked so
the assert line can be read and exit(-1) stops the run as it does in game.exe.
The model derives the same rows in the same order and the same four record
words, then diffs both against the run.

`--mutation-check` bends the model one defect at a time and requires each to
fail; the fixed cases go first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4640A0
STOCK = bytes.fromhex("558bec83ec50")     # push ebp; mov ebp,esp; sub esp,0x50
assert len(STOCK) == 6, f"STOCK is {len(STOCK)} bytes"

LAYER_GATE = 0x4DAE60          # cof_has_layer (names.tsv): ECX the unit, EDX a layer index
UNIT_FLAG = 0x620100           # the unit's own flag test: reads its first word, RET 4
RECORD_FILL = 0x4DBB50         # fills the local record from six words, RET 0x18
RECORD_RESOLVE = 0x6001F0      # resolves the record and answers 1 when it can, RET 0xC
UNIT_X = 0x620650              # the unit's x for its box, RET 4
UNIT_Y = 0x6206B0              # and its y, RET 4
MOTION_X = 0x4DA0B0            # gfx_motion (names.tsv) +0x34
MOTION_Y = 0x4DA0D0             # ... +0x38
MOTION_Z = 0x4DA0F0             # ... +0x3c
ASSERT_LINE = 0x408090          # assert_caller_address (names.tsv): its pushed line is the evidence
REPORT = 0x408A60               # the diagnostic printer; its caller cleans three words
FATAL_EXIT = 0x681E09           # exit(-1) with one word; it never returns to its caller
LEFT_WORD = 0x0C                # FUN_00601920 reads [desc+0xc] ...
WIDTH_WORD = 0x04               # ... FUN_006018c0 reads [desc+4], FUN_00601950 [desc+0x10] and
TOP_WORD = 0x10                 # ... FUN_006018f0 [desc+8]; the four accessors run for real
HEIGHT_WORD = 0x08
LEFT_INSET = 0xC                # the -0xc on [desc+0xc] (0x464143)
WIDTH_STEP = 0x18               # and the +0x18 that closes the right edge (0x46415c)
TOP_STEP = 0xC                  # the +0xc on the unit's y (0x464174)
BOTTOM_INSET = 0x18             # the -0x18 that closes the bottom edge (0x46418c)
MIN_SPAN = 0x20                 # the smallest span either axis is grown to (0x464191, 0x4641b8)
BOUND_OFFSET = 0x30             # the record's bound word, compared against the stack word
RESOLVED_OFFSET = 0x3C          # and the resolved descriptor it keeps at +0x3c
SENTINEL = 0xDEADBEEF           # what the record holds before a call that bails
WORD_MINUS_ONE = 0xFFFF_FFFF    # the -1 both helpers are handed, as a dword
CALL_SITE = 0x464128            # what assert_caller_address hands back at this site (names.tsv)
REPORT_NAME = ""                # the string at 0x6cc837 the diagnostic is handed: it is empty

MASK = 0xFFFFFFFF


def word(event, index):
    """A stack word as a dword; -1 is handed round as 0xffffffff."""
    return event.arg(index) & MASK


def wrap(value):
    """A dword result, as the CPU would leave it."""
    return value & MASK


def signed(value):
    """The same dword read as a signed word, for the two span compares."""
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The call reached exit(-1) and never returned to its caller."""


class World:
    """One emulator's hooks: every helper answers from the case and records what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.gate_answer = 1
        self.flag_byte = 0
        self.accept = 1
        self.resolve_answer = 1
        self.record_pointer = 0
        self.bound = 0
        self.unit_x = 0
        self.unit_y = 0
        self.motion = (0, 0, 0)
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        machine.hook(LAYER_GATE, self._gate, 0)
        machine.hook(UNIT_FLAG, self._flag, 1)
        machine.hook(RECORD_FILL, self._fill, 6)
        machine.hook(RECORD_RESOLVE, self._resolve, 3)
        machine.hook(UNIT_X, self._unit_x, 1)
        machine.hook(UNIT_Y, self._unit_y, 1)
        machine.hook(MOTION_X, lambda event: self.motion[0], 1)
        machine.hook(MOTION_Y, lambda event: self.motion[1], 1)
        machine.hook(MOTION_Z, lambda event: self.motion[2], 1)
        machine.hook(ASSERT_LINE, self._line, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(FATAL_EXIT, self._fatal, 1)

    def _gate(self, event):
        """cof_has_layer: the unit and the layer index it was asked about."""
        registers = event.mu
        self.log.append(("gate", registers.reg_read(emu.UC_X86_REG_ECX),
                         registers.reg_read(emu.UC_X86_REG_EDX)))
        return self.gate_answer

    def _flag(self, event):
        """The unit's flag test: its popped word and three of the words the block carries."""
        self.log.append(("flag", word(event, 0), word(event, 1), word(event, 3), word(event, 4)))
        return self.flag_byte

    def _fill(self, event):
        """The record fill: five of the six words it reads out of the reused block."""
        self.log.append(("fill", word(event, 0), word(event, 1), word(event, 2), word(event, 4),
                         word(event, 5)))
        return self.accept

    def _resolve(self, event):
        """The resolve: its two constant words, then the record's pointer and bound."""
        machine = self.machine
        self.log.append(("resolve", word(event, 1), word(event, 2)))
        machine.w32(event.arg(0) + RESOLVED_OFFSET, self.record_pointer)
        machine.w32(event.arg(0) + BOUND_OFFSET, self.bound)
        return self.resolve_answer

    def _unit_x(self, event):
        """The unit's own x for the box."""
        return self.unit_x

    def _unit_y(self, event):
        """The unit's own y for the box."""
        return self.unit_y

    def _line(self, event):
        """The assert line this path pushed; game.exe hands it back as its call site."""
        self.log.append(("line", word(event, 0)))
        return 0x464128            # the instruction after the call at 0x464123

    def _report(self, event):
        """The diagnostic: the file name, this site's call address and the line it kept over."""
        self.log.append(("report", event.cstr(event.arg(0)), word(event, 1), word(event, 2)))
        return 0

    def _fatal(self, event):
        """exit(-1): its one word, and the run stops here because the exit does not return."""
        self.log.append(("fatal", word(event, 0)))
        raise Fatal


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def box(case, claim=None):
    """The four edges game.exe derives from the descriptor and the unit's own numbers."""
    left_word = case["desc_top"] if claim_on(case, "descriptor_field_misread") else case["desc_left"]
    inset = 0 if claim_on(case, "left_inset_dropped") else LEFT_INSET
    left = wrap(case["unit_x"] + left_word - inset)
    step = 0 if claim_on(case, "width_step_dropped") else WIDTH_STEP
    right = wrap(case["desc_width"] + left + step)
    top_step = 0 if claim_on(case, "top_step_dropped") else TOP_STEP
    top = wrap(case["desc_top"] + case["unit_y"] + top_step)
    bottom_inset = 0 if claim_on(case, "bottom_inset_dropped") else BOTTOM_INSET
    bottom = wrap(top - case["desc_height"] - bottom_inset)
    minimum = 0x18 if claim_on(case, "minimum_span_misread") else MIN_SPAN
    double = claim_on(case, "shortfall_not_halved")
    span = signed(wrap(right - left))
    if span < minimum:
        half = signed(wrap(minimum - span)) >> 1
        if double:
            half *= 2
        if not claim_on(case, "left_edge_not_widened"):
            left = wrap(left - half)
        if not claim_on(case, "right_edge_not_widened"):
            right = wrap(right + half)
    span = signed(wrap(top - bottom))
    if span < minimum:
        half = signed(wrap(minimum - span)) >> 1
        if double:
            half *= 2
        if not claim_on(case, "top_edge_not_widened"):
            top = wrap(top + half)
        if not claim_on(case, "bottom_edge_not_widened"):
            bottom = wrap(bottom - half)
    motion_x, motion_y, motion_z = case["motion_x"], case["motion_y"], case["motion_z"]
    if claim_on(case, "motion_offsets_dropped"):
        return left, right, top, bottom
    shift_x = wrap(motion_y + motion_z) if claim_on(case, "motion_axes_swapped") else motion_x
    shift_y = motion_x if claim_on(case, "motion_axes_swapped") else wrap(motion_y + motion_z)
    left = wrap(left + shift_x)
    right = wrap(right + shift_x)
    top = wrap(top + shift_y)
    bottom = wrap(bottom + shift_y)
    return left, right, top, bottom


def expected(case):
    """The rows one case should record, then its answer and the four words it writes.

    The answer and words are 0 and None while the call bails, and None and None when
    exit(-1) ends the call through the fatal branch.
    """
    claim = case.get("claim")
    rows = [("gate", case["unit"], case["layer"])]
    if not case["gate"] and not claim_on(case, "layer_gate_ignored"):
        return rows, 0, None
    rows.append(("flag", case["unit"], case["word"], case["layer"], WORD_MINUS_ONE))
    flag_byte = 0 if claim_on(case, "unit_flag_dropped") else case["flag_byte"]
    shared_word = 0 if claim_on(case, "shared_word_zeroed") else case["word"]
    layer_word = 0 if claim_on(case, "layer_word_not_carried") else case["layer"]
    rows.append(("fill", 0, flag_byte, shared_word, layer_word, WORD_MINUS_ONE))
    if not case["accept"] and not claim_on(case, "fill_rejection_ignored"):
        return rows, 0, None
    rows.append(("resolve", 0, 1))
    empty = not case["record_pointer"]
    if (empty and not claim_on(case, "empty_record_accepted")) or \
            (not case["resolve_answer"] and not claim_on(case, "resolve_failure_ignored")):
        return rows, 0, None
    over = case["word"] > case["bound"]
    if claim_on(case, "bound_check_signed"):
        over = signed(case["word"]) > signed(case["bound"])
    elif claim_on(case, "bound_check_never"):
        over = False
    elif claim_on(case, "bound_check_off_by_one"):
        over = wrap(case["word"] - 1) > case["bound"]
    if over:
        rows.append(("line", 0x5DF))
        rows.append(("report", REPORT_NAME, CALL_SITE, 0x5DF))
        rows.append(("fatal", WORD_MINUS_ONE))
        return rows, None, None
    left, right, top, bottom = box(case, claim)
    return rows, 1, (left, top, right, bottom)


def verify(machine, world, case, claim=None):
    """Run the call and diff its rows, its answer and its record against the model."""
    planted = dict(case)
    planted["claim"] = claim
    world.gate_answer = case["gate"]
    world.flag_byte = case["flag_byte"]
    world.accept = case["accept"]
    world.resolve_answer = case["resolve_answer"]
    world.record_pointer = case["record_pointer"]
    world.bound = case["bound"]
    world.unit_x = case["unit_x"]
    world.unit_y = case["unit_y"]
    world.motion = (case["motion_x"], case["motion_y"], case["motion_z"])
    world.log.clear()
    for index in range(4):
        machine.w32(case["record"] + 4 * index, SENTINEL)
    if case["record_pointer"]:
        # the four descriptor words the accessors (0x6018c0/0f0/920/950) read for real
        machine.w32(case["record_pointer"] + WIDTH_WORD, case["desc_width"])
        machine.w32(case["record_pointer"] + HEIGHT_WORD, case["desc_height"])
        machine.w32(case["record_pointer"] + LEFT_WORD, case["desc_left"])
        machine.w32(case["record_pointer"] + TOP_WORD, case["desc_top"])
    fatal = False
    answer = None
    try:
        answer = machine.call(FUNC, case["word"], limit=80_000,
                              regs={"EAX": case["layer"], "EDI": case["unit"], "ESI": case["record"]})
    except Fatal:
        fatal = True
    want_rows, want_answer, want_words = expected(planted)
    if world.log != want_rows:
        raise CaseFailure(diff(world.log, want_rows))
    if fatal != (want_answer is None):
        raise CaseFailure("the call stopped at exit(-1)" if fatal
                          else "the model stops at exit(-1) but the call returned")
    if not fatal and answer != want_answer:
        raise CaseFailure(f"the answer: got {answer:#x} want {want_answer}")
    got = tuple(machine.r32(case["record"] + 4 * index) for index in range(4))
    asked = (SENTINEL, SENTINEL, SENTINEL, SENTINEL) if want_words is None else want_words
    if got != asked:
        raise CaseFailure(f"the record: got {tuple(hex(w) for w in got)} "
                          f"want {tuple(hex(w) for w in asked)}")
    return case


def diff(rows, want):
    """The first entry that disagrees, for the failure text."""
    for index in range(max(len(rows), len(want))):
        got = rows[index] if index < len(rows) else None
        asked = want[index] if index < len(want) else None
        if got != asked:
            return f"entry {index}: got {got} want {asked}"
    return "the run and the model differ past their last entry"


def make(seed, **overrides):
    """A case: gate answers, planted record words and the unit's own numbers."""
    rng = random.Random(seed)

    def spread(low, high):
        """A descriptor word: most of them wide, some narrow enough to trip the minimum."""
        if rng.randrange(3):
            return wrap(rng.randrange(low, high))
        return wrap(rng.randrange(-0x100, 0x20))

    case = {"seed": seed, "unit": None, "layer": rng.randrange(16), "word": rng.randrange(8),
            "gate": 1, "flag_byte": rng.choice((0, 1)), "accept": 1, "resolve_answer": 1,
            "record_pointer": None, "bound": rng.choice((0, 2, 0x40, wrap(-1), wrap(0xC000_0000))), "desc_left": spread(-0x400, 0x900),
            "desc_width": spread(-0x400, 0x40), "desc_top": spread(-0x400, 0x900),
            "desc_height": spread(-0x400, 0x40), "unit_x": wrap(rng.randrange(-0x200, 0x400)),
            "unit_y": wrap(rng.randrange(-0x200, 0x400)), "motion_x": wrap(rng.randrange(-0x80, 0x80)),
            "motion_y": wrap(rng.randrange(-0x80, 0x80)), "motion_z": wrap(rng.randrange(-0x80, 0x80)),
            "claim": None}
    case.update(overrides)
    return case


FIXED = (
    ("a_wide_layer_box", {"layer": 3, "word": 0, "bound": 2}),
    ("the_layer_gate_refuses", {"gate": 0}),
    ("a_unit_without_the_flag", {"flag_byte": 0}),
    ("a_rejected_record", {"accept": 0}),
    ("a_resolve_that_fails", {"resolve_answer": 0}),
    ("an_empty_record", {"record_pointer": 0}),
    ("the_word_over_the_bound", {"word": 6, "bound": 2}),
    ("spans_under_the_minimum", {"desc_width": -0x30, "desc_height": -0x10}),
)

CLAIMS = ("layer_gate_ignored", "unit_flag_dropped", "shared_word_zeroed", "layer_word_not_carried",
          "fill_rejection_ignored", "resolve_failure_ignored", "empty_record_accepted",
          "bound_check_signed", "bound_check_never", "bound_check_off_by_one",
          "descriptor_field_misread", "left_inset_dropped", "width_step_dropped",
          "top_step_dropped", "bottom_inset_dropped", "minimum_span_misread",
          "shortfall_not_halved", "left_edge_not_widened", "right_edge_not_widened",
          "top_edge_not_widened", "bottom_edge_not_widened", "motion_offsets_dropped",
          "motion_axes_swapped")


def prepare(machine, case):
    """Give a case its unit, record and descriptor in the harness's own memory."""
    case["record"] = machine.alloc(0x40)
    if case["record_pointer"] is None:
        case["record_pointer"] = machine.alloc(0x80)
    case["unit"] = machine.alloc(0x40)


def baseline(machine, world, case, label):
    """The model and the run agree before any defect is planted."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"baseline probe failed ({label}): {err}") from None


def run_case(machine, world, case):
    """One case, with the seed in the failure text."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"case failed (seed {case['seed']}): {err}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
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
    world = World(machine)

    fixed = []
    for index, (name, overrides) in enumerate(FIXED):
        case = make(640_000 + index * 57, **overrides)
        prepare(machine, case)
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(seed + made)
        prepare(machine, case)
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} gfx_unit_layer_box ({len(fixed)} of them fixed)")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(step)
                    prepare(machine, case)
                    label = f"seed {step}"
                baseline(machine, world, case, label)
                try:
                    verify(machine, world, case, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()