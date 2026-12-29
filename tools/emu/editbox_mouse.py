# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4ffbf0 edit-box mouse handler of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python editbox_mouse.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ffbf0

`FUN_004ffbf0` (0x4ffbf0..0x4ffe0b, `RET 4`) takes one stack word, an event record whose first word is the
control and whose second is a message id. The cursor is not passed: this body reads two globals itself, and
the control's fields are the same ones editbox-caret-at-point.md names for its sibling.

    004ffbfa  MOV esi,[eax]                 ; the control; a null one asserts line 0x6d0 ...
    004ffc1f  CMP dword ptr [esi],1         ; ... a kind other than 1 asserts 0x6d1, both into
                                            ; assert_caller_address, FUN_00408a60 then exit(-1)
    004ffc2b  MOV eax,[esi + 8]             ; the handle word against DAT_0x6ce270 (= 4), then against
    004ffc3a  TEST dword ptr [0x6ce268],eax ; DAT_0x6ce268 (= 1); either test clear answers 0 at once
    004ffbc7..MOV ebx,[0x7d55a4] / EDI,[0x7d55a8]   ; focus_control_set takes the box (ret 4), then
    004ffc9a  CALL dword ptr [0x6cc260]              ; GetTickCount goes into [EBP-8]

The cursor is made relative to the box and four signed tests say whether it is inside:

    004ffc5a  MOV eax,[esi + 0x40] / MOV ecx,[esi + 0xc]   ; dx = cursor x - (left + pad left)
    004ffc67  MOV ecx,[esi + 0x18] / SUB ecx,edx           ; dy = cursor y + ((bottom - pad top) - top)
    004ffc7d..CMP [ebp-4],eax (jl), CMP [ebp-4],ebx (jge)  ; inside needs -pad left <= dx < right - pad left ...
    004ffc89..CMP edi,edx (jle), CMP edi,ecx (jge)         ; ... and -pad top < dy < bottom - pad top

A double click then a tail: inside a box this body already holds (`DAT_0x841b78`), less than 0x12c ms since
its last tick (`DAT_00841b7c`) and with `+0x280` clear, `FUN_004fdd00` runs; the jump at 0xffccc takes that
box past the tail's message test too, so a double click stores no hold. Otherwise the caret work happens when
`+0x280` is set or the cursor is inside:

    004ffcfb..CMP eax,edx (jge), CMP eax,ebx (jl)   ; dx below -pad left steps the caret back and at or above
                                                    ; right - pad left steps it on; in between leaves it be
    004ffd07..ADD eax,-1 / SETLE / AND              ; the step back clamps at zero ...
    004ffd29..ADD ecx,edi / ADD eax,-1 / CMP jge    ; ... and the step on takes length - 1 once it would pass it
    004ffd40  CALL 0x4fe7c0                         ; the refresh belongs to those two arms and to nowhere else
    004ffd45..CALL 0x5017d0 / CALL 0x526800         ; then dx against FUN_005017d0 walks the line index up
                                                    ; while dx stays above it and the index is not past length
    004ffd94  MOV [esi + 0x25c],eax                 ; the caret ends at line start + index - 1
    004ffda0..TEST eax,0x8000 / CMP [esi+0x280]     ; without shift and without a hold FUN_004fdcc0 drops the
                                                    ; selection and stores neither field; with either one +0x54
                                                    ; takes the caret read at 0x4ffd88 when it is -1 (0xffdbd)
                                                    ; and +0x58 takes the new one, which arm soever runs

The tail stores `DAT_00841b78` = the box and `DAT_00841b7c` = the tick, sets `+0x280` for a message of 0x201
and hands the record to the callback at `+0x34`, whose answer this function gives back. `+0x4c` is the line's
start index and `+0x5c` its text, which is why both measure calls take `box + 0x5c + 2 * [+0x4c]`. Only caller
`FUN_004ffe50`; names.tsv has this function as `editbox_mouse`.

## The oracle

Nine helpers and the box's own callback are hooked, so no font, text or selection code runs: each records the
registers it is handed, `FUN_00526800` answers a planted length and `FUN_005017d0` one planted width per line
index, and the two imports answer a planted tick count and key state. A case plants the control's fields, the
cursor, both globals' contents and those three answers; what is observed is the whole call list, the
control's fields afterwards, `DAT_00841b78` / `DAT_00841b7c`, whether the body reached `exit(-1)` and its
answer. Named cases cover both assert lines, a handle failing either mask, the cursor outside on each side, a
double click, a hold without a cursor inside, a caret step in each direction with its clamp, the selection
tail and the callback. `--mutation-check` plants one defect at a time in the model and requires each of them
to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as x86

import emu

FUNC = 0x4FFBF0
NAME = "editbox_mouse"
STOCK = bytes.fromhex("558BEC8B450883EC0856")   # push ebp; mov ebp,esp; mov eax,[ebp+8]; sub esp,8; push esi

KIND_EDIT = 1                                   # the kind word this body insists on
LINE_NULL_CONTROL = 0x6D0                        # ... and the two assert lines it reports
LINE_WRONG_KIND = 0x6D1
MASK_VISIBLE = 4  # what DAT_0x6ce270 holds: the handle's bit 2
MASK_ENABLED = 1                                 # ... and DAT_0x6ce268's, bit 0
MOUSE_X = 0x7D55A4                               # where this body reads the cursor from ...
MOUSE_Y = 0x7D55A8
LAST_CONTROL = 0x841B78                          # the box of the last click ...
LAST_TICK = 0x841B7C                             # ... and its tick
DOUBLE_CLICK_GAP = 0x12C
MESSAGE_HOLD = 0x201

# the control's fields by offset, named as editbox-caret-at-point.md names them for the same layout
KIND = 0x0
HANDLE = 0x8
LEFT = 0xC
TOP = 0x10
RIGHT = 0x14
BOTTOM = 0x18
CALLBACK = 0x34
PAD_LEFT = 0x40
PAD_TOP = 0x44
LINE_START = 0x4C
ANCHOR = 0x54
SELECTION_END = 0x58
TEXT = 0x5C
CARET = 0x25C
FONT = 0x270
HOLDING = 0x280
FIELDS = (KIND, HANDLE, LEFT, TOP, RIGHT, BOTTOM, CALLBACK, PAD_LEFT, PAD_TOP, LINE_START, ANCHOR,
          SELECTION_END, CARET, FONT, HOLDING)

FOCUS_SET = 0x4F91C0                             # ret 4; the box arrives as its stack word, not in ECX
SET_FONT = 0x502EF0                               # thiscall over the font word
WIDE_LENGTH = 0x526800               # answers a planted length for the text
MEASURE = 0x5017D0                   # answers a planted width per line index
REFRESH_TEXT = 0x4FE7C0                           # takes the box in ESI
DROP_SELECTION = 0x4FDCC0                         # thiscall; for real it clears +0x54 and +0x58
DOUBLE_CLICK = 0x4FDD00                           # thiscall, its answer becomes nothing here
ASSERT_SITE = 0x408090               # one stack word (the line), pops none
REPORT_LINE = 0x408A60               # two stack words, pops none of its own
FATAL_EXIT = 0x681E09                             # exit(-1); the real code does not come back from it

# what each hooked callee is handed: the stack words it pops and the registers worth keeping
HOOKS = ((FOCUS_SET, 1, "focus", ()), (SET_FONT, 0, "font", ("ecx",)),
         (WIDE_LENGTH, 0, "length", ("ecx",)), (MEASURE, 0, "measure", ("ecx", "edx")),
         (REFRESH_TEXT, 0, "refresh", ("esi",)), (DROP_SELECTION, 0, "drop", ("ecx",)),
         (DOUBLE_CLICK, 0, "double", ("ecx",)), (ASSERT_SITE, 0, "site", ()), (REPORT_LINE, 0, "report", ()))

# the stack words worth keeping from three of the hooks, which take their input on the stack
RECORD_WORDS = {"focus": 1, "site": 1, "report": 2}
STRING_NAME = 0x6CC837   # what FUN_00408a60 is handed as its file name
SITE_ANSWER = 0x4FFC0A   # the call site ASSERT_SITE reads out of [ESP]

TICK_IMPORT = "GetTickCount"                       # the two imports this body calls through pointers
KEY_IMPORT = "GetKeyState"
SHIFT_BIT = 0x8000  # the key state's down flag
VK_SHIFT = 0x10

CALL_LIMIT = 4000
RUN_STEPS = 512       # the line walk's own bound, so a dropped length gate cannot run forever here
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """One case whose calls, fields or globals are not what the model says."""


class Fatal(Exception):
    """Raised inside the exit hook, which the real code does not come back from."""


def wrap(value):
    """A dword as this body's arithmetic leaves it: the signed value of those 32 bits."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def plain_fields():
    """A control whose box a cursor can sit inside, with nothing held and no callback."""
    return {KIND: KIND_EDIT, HANDLE: 0x4D0005, LEFT: 0x10, TOP: 0x20, RIGHT: 0xE0, BOTTOM: 0x60,
            CALLBACK: 0, PAD_LEFT: 8, PAD_TOP: 6, LINE_START: 0, ANCHOR: -1, SELECTION_END: 0,
            CARET: 3, FONT: 0x72DFFC, HOLDING: 0}


class Rig:
    """One emulator for many runs; its helpers, the box's callback and two imports hooked."""

    def __init__(self, machine):
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        self.machine = machine
        self.case_spec = None
        self.calls = []
        self.control_base = machine.alloc(0x300)
        self.event_base = machine.alloc(0x10)
        for addr, words, name, registers in HOOKS:
            machine.hook(addr, self.catcher(name, registers), words)
        def fatal(current):
            """exit(-1): recorded, and the run stops here as the real code never comes back."""
            line = wrap(current.arg(0))
            self.calls.append(("fatal", line))
            raise Fatal(line)

        machine.hook(FATAL_EXIT, fatal, 0)
        self.callback_slot = emu.STUB + 16 * (len(machine.slots) + 1)

        def callback(current):
            """The box's own callback: recorded like the rest and answered from the case."""
            self.calls.append(("callback", wrap(current.mu.reg_read(x86.UC_X86_REG_ECX))))
            return self.answer("callback", current, ())

        machine.slots[self.callback_slot] = ("callback", lambda current: (callback(current), 0))
        for symbol in (TICK_IMPORT, KEY_IMPORT):
            slot = next((addr for addr, (label, _) in machine.slots.items() if label == symbol), None)
            if slot is None:
                raise CaseFailure(f"the image has no {symbol} import this body can reach")
            name = "tick" if symbol == TICK_IMPORT else "key_state"
            machine.slots[slot] = (symbol, lambda current, name=name: (self.answer(name, current, ()), 0))

    def catcher(self, name, registers):
        """A handler that records one call and answers it."""
        def captured(current):
            """Record the call's registers and any stack words of its own, then answer for this case."""
            kept = tuple(wrap(current.mu.reg_read(getattr(x86, "UC_X86_REG_" + register.upper())))
                         for register in registers)
            words = tuple(wrap(current.arg(index)) for index in range(RECORD_WORDS.get(name, 0)))
            self.calls.append((name, *kept, *words))
            return self.answer(name, current, kept)

        return captured

    def answer(self, name, current, kept):
        """What the hooked helper answers; every other one answers 0 and changes nothing."""
        spec = self.case_spec
        if name == "tick":
            return wrap(spec["tick"])
        if name == "key_state":
            return wrap(spec["key_state"])
        if name == "length":
            return spec["length"]
        if name == "measure":
            index = kept[1]
            widths = spec["widths"]
            return widths[index] if 0 <= index < len(widths) else -1
        if name == "callback":
            return wrap(spec["callback_answer"])
        if name == "site":
            return SITE_ANSWER
        return 0


def run(rig, spec):
    """What the body leaves: its calls, the control's fields, both globals and its answer."""
    machine = rig.machine
    for offset in FIELDS:
        machine.w32(rig.control_base + offset, spec["fields"][offset])
    machine.w32(rig.event_base, 0 if spec["null_control"] else rig.control_base)
    machine.w32(rig.event_base + 4, spec["message"])
    for address, value in ((MOUSE_X, spec["mouse_x"]), (MOUSE_Y, spec["mouse_y"]),
                           (LAST_CONTROL, spec["last_control"]), (LAST_TICK, spec["last_tick"])):
        machine.w32(address, value)

    rig.calls = []
    rig.case_spec = spec
    reached, answer = "returned", 0
    try:
        answer = machine.call(FUNC, rig.event_base, limit=CALL_LIMIT)
    except Fatal:
        reached, answer = "fatal", None
    fields = tuple(wrap(machine.r32(rig.control_base + offset)) for offset in FIELDS)
    return (list(rig.calls), fields, wrap(machine.r32(LAST_CONTROL)), wrap(machine.r32(LAST_TICK)),
            reached, answer)


def geometry(spec):
    """The cursor made relative to the box and the edges it is tested against.

    dx comes off the left edge plus its padding; dy carries the box's top out of bottom minus pad top, and
    the upper test is against that same bottom minus pad top.
    """
    fields = spec["fields"]
    dx_low = wrap(-fields[PAD_LEFT])
    dx_high = wrap(fields[RIGHT] - fields[PAD_LEFT])
    dy_high = wrap(fields[BOTTOM] - fields[PAD_TOP])
    dx = wrap(wrap(spec["mouse_x"]) - wrap(fields[LEFT] + fields[PAD_LEFT]))
    dy = wrap(wrap(spec["mouse_y"]) + wrap(dy_high - fields[TOP]))
    # 0xffc89 and 0xffc8d: the row is strictly between -pad top and that same bottom - pad top
    inside = dx >= dx_low and dx < dx_high and -fields[PAD_TOP] < dy < dy_high
    return dx, dx_low, dx_high, inside


def model(spec, claim=None):
    """The calls, fields and globals as the disassembly says."""
    calls = []
    fields = dict(spec["fields"])
    base = spec["control_base"]
    tick = wrap(spec["tick"])
    # what the two globals hold before this body's tail, which an assert path never reaches
    state = (tuple(fields[offset] for offset in FIELDS), wrap(spec["last_control"]), wrap(spec["last_tick"]))

    line = LINE_NULL_CONTROL if spec["null_control"] else LINE_WRONG_KIND
    assert_path = (("site", line), ("report", STRING_NAME, SITE_ANSWER), ("fatal", -1))
    if spec["null_control"]:
        return [*assert_path], *state, "fatal", None
    if fields[KIND] != KIND_EDIT and claim != "kind_gate_dropped":
        return [*assert_path], *state, "fatal", None

    handle = fields[HANDLE]
    visible = bool(handle & MASK_VISIBLE) or claim == "visible_mask_dropped"
    enabled = bool(handle & MASK_ENABLED) or claim == "enabled_mask_dropped"
    if not (visible and enabled):
        return calls, *state, "returned", 0

    calls.append(("focus", base))          # 0x4ffc55: the box goes in as its stack word
    dx, low, high, inside = geometry(spec)
    same_box = spec["last_control"] == base and claim != "box_never_recognised"
    gap_held = ((tick - wrap(spec["last_tick"])) & 0xFFFFFFFF) < DOUBLE_CLICK_GAP
    held = fields[HOLDING] != 0

    answer = 0
    doubled = False
    if inside and not held and same_box and gap_held and claim != "double_click_never":
        calls.append(("double", base))           # 0x4ffcc7; the jump at 0xffccc skips the hold store too
        doubled = True
    elif inside or held:
        calls.append(("font", fields[FONT]))
        if held:
            # 0xffd40 runs from either step arm and from nowhere else: a cursor between the two edges steps nothing
            if dx < low:
                caret = fields[CARET] - 1
                fields[CARET] = 0 if caret <= 0 else caret
                calls.append(("refresh", base))
            elif dx >= high and claim != "caret_on_never":
                calls.append(("length", base + TEXT))    # 0x4ffd24 clamps the step on to length - 1
                step_on = fields[CARET] + 1
                fields[CARET] = (spec["length"] - 1) if step_on >= spec["length"] - 1 else step_on
                calls.append(("refresh", base))

        index, row = 1, TEXT + 2 * fields[LINE_START]

        def measure():
            """One measured width, recorded the way the body records it."""
            calls.append(("measure", base + row, index))
            widths = spec["widths"]
            answer_width = widths[index] if 0 <= index < len(widths) else -1
            return answer_width if claim != "measure_never_below" else dx

        if dx > measure() or claim == "walk_never_starts":
            while index < RUN_STEPS:
                calls.append(("length", base + row))    # 0x4ffd63 takes this line's text, then its length
                if index > spec["length"] and claim != "length_gate_dropped":
                    break
                index += 1
                if not (dx > measure() or claim == "walk_never_starts"):
                    break

        key_state = wrap(spec["key_state"])
        old_caret = fields[CARET]  # read at 0x4ffd88, before 0x4ffd94
        fields[CARET] = wrap(fields[LINE_START] + index - 1)
        if (key_state & SHIFT_BIT) == 0 and not held:
            calls.append(("drop", base))           # 0x4ffdb2 clears the selection for real; nothing here
        else:
            if fields[ANCHOR] == -1 or claim == "anchor_taken_anyway":
                fields[ANCHOR] = old_caret         # ... +0x54 only when it still reads -1 (0x4ffdbd)
            fields[SELECTION_END] = fields[CARET]  # +0x58 takes the new caret either way (0xffdc2)

    if (spec["message"] == MESSAGE_HOLD and not doubled) or claim == "hold_stored_anyway":
        fields[HOLDING] = 1                      # 0xffdce reads the record's message; 0x201 sets +0x280

    last_control, last_tick = base, tick
    if fields[CALLBACK]:
        calls.append(("callback", spec["event_base"]))
        answer = wrap(spec["callback_answer"])
    return calls, tuple(fields[offset] for offset in FIELDS), wrap(last_control), wrap(last_tick), "returned", answer


def build(rig, seed, **overrides):
    """A case: a control, a cursor and what the three answers say."""
    rng = random.Random(seed)
    spec = {"fields": plain_fields(), "null_control": False,
            # most records carry the hold message; some other id leaves +0x280 alone
            "message": rng.choice((MESSAGE_HOLD, MESSAGE_HOLD, MESSAGE_HOLD, 0x100, 0x202)),
            "mouse_x": rng.choice((0x08, 0x10, 0x17, 0x18, 0x20, 0xD0, 0xE0, 0xF8)),
            "mouse_y": rng.choice((-0x40, -0x10, 0, 0x10, 0x1F, 0x20, 0x40)),
            "last_control": rng.choice((0, "same", 0x4BADF00D)), "last_tick": rng.randrange(0, 2000),
            "tick": rng.randrange(0, 4000), "key_state": rng.choice((0, SHIFT_BIT, 1)),
            "length": rng.randrange(0, 9), "widths": tuple(rng.randrange(-4, 24) for _ in range(8)),
            "callback_answer": rng.choice((0, 0xC0DE))}
    given = overrides.pop("fields", {})
    spec.update(overrides)
    spec["fields"] = {**plain_fields(), **given}
    if spec["fields"][CALLBACK] is None:
        spec["fields"][CALLBACK] = rig.callback_slot
    spec["control_base"] = rig.control_base
    spec["event_base"] = rig.event_base
    if spec["last_control"] == "same":
        spec["last_control"] = rig.control_base
    return spec


CLAIMS = ("kind_gate_dropped", "visible_mask_dropped", "enabled_mask_dropped", "double_click_never",
          "box_never_recognised", "caret_on_never", "measure_never_below", "walk_never_starts",
          "length_gate_dropped", "anchor_taken_anyway", "hold_stored_anyway")


def verify(rig, spec, claim=None):
    """One case against the model."""
    wanted = model(spec, claim)
    got = run(rig, spec)
    differing = next((index for index, (one, other) in enumerate(zip(got, wanted)) if one != other), None)
    if differing is None:
        return
    names = ("the calls", "the control's fields", "DAT_00841b78", "DAT_00841b7c", "how it ended", "its answer")
    raise CaseFailure(f"{names[differing]} differs: got {got[differing]!r}, want {wanted[differing]!r}")


NAMED_CASES = (
    ("a control that is not there", dict(null_control=True)),
    ("a control of another kind", dict(fields={KIND: 4})),
    ("a handle neither mask accepts", dict(fields={HANDLE: 0x4D0000})),
    ("a handle missing the visible bit", dict(fields={HANDLE: 0x4D0001})),
    ("a handle missing the enabled bit", dict(fields={HANDLE: 0x4D0004})),
    ("the cursor left of the padding", dict(mouse_x=0x17, mouse_y=0x10, fields={LINE_START: 2},
                                            widths=(0, 9, 3, 12, 16, 20))),
    ("the cursor above the box's own top", dict(mouse_x=0x40, mouse_y=0x28)),
    ("a click on a box this body holds already", dict(last_control="same", last_tick=1)),
    ("two clicks past the double-click gap", dict(last_control="same", last_tick=1, tick=900)),
    ("a hold with the cursor outside", dict(fields={HOLDING: 1}, mouse_x=0x08, mouse_y=0x10)),
    ("the caret stepped on to a line's end", dict(fields={HOLDING: 1}, mouse_x=0xF8, mouse_y=0x10)),
    ("a shifted drag keeps the selection", dict(fields={HOLDING: 1, ANCHOR: 5}, key_state=SHIFT_BIT,
                                                mouse_x=0x40, mouse_y=0x10)),
    ("the line walk to the end of its widths", dict(mouse_x=0xD8, mouse_y=0x10, fields={LINE_START: 1},
                                                    widths=(0, 2, 4, 6, 8))),
    ("a box with a callback of its own", dict(fields={CALLBACK: None})),
)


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
    rig = Rig(machine)

    made = 0
    for name, overrides in NAMED_CASES:
        try:
            verify(rig, build(rig, args.seed + made, **overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_label, overrides) in enumerate(NAMED_CASES):
                try:
                    verify(rig, build(rig, args.seed + 900000 + index, **overrides), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 80:
                try:
                    verify(rig, build(rig, args.seed + 9000 + probe), claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()