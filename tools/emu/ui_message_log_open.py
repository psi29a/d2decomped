# SPDX-License-Identifier: GPL-3.0-or-later
r"""The window that opens the message log on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python ui_message_log_open.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a0050

FUN_004a0050 (`0x4a0050..0x4a019d`, 334 bytes, no arguments, plain `RET`; its only caller
the open handler `FUN_00455720` at `0x4559b0`) opens the message log's window. It runs inside
an SEH frame (`PUSH -1`, `PUSH 0x6ca07b`, the previous `FS:[0]`, and back at `0x4a0190`). In
order, with `[0x71146c]` the screen's width word and `[0x711470]` its height:

- A window handle already at `DAT_007bf1b0` returns at once: nothing is called and neither
  global moves (`0x4a0069`).
- Otherwise `FUN_004b7eb0` (fastcall ECX 5, EDX 0x1e; `RET 0x24`, the stack holding the label
  `LAB_004a0030`, four zeros, width - 0x14, height - 0x82 and two more zeros) makes the window,
  its answer goes to `DAT_007bf1b0` (`0x4a00b0`) and `FUN_004b8370(window, 1)` runs.
- Two lines are added: TBL string `0xfc3` through `FUN_00524a30` (ECX the id) then
  `FUN_004b85f0(window, that text; RET 0x18, six stack words 0x15, 0, 4, 1, 0, 0)`, then TBL
  string `0x1030` and `FUN_004b85f0(window, text; height - 0xa5, 0, 0, 1, LAB_004a0030, 1)`.
  The six words are pushed before the string lookup and popped by `FUN_004b85f0`, which is why
  the lookup itself takes only ECX.
- `storm_mem_alloc` (`FUN_00413020`: size 0xc, `.\Src\UI\text.cpp`'s string at `0x6cc82c`, line
  -1, flags 0) answers a record. Its zero takes the null path: `DAT_007bf1b4` is cleared and
  nothing else runs (`0x4a015a`). Otherwise `FUN_004bf8f0` (fastcall ECX that record; `RET
  0x24`: 5, 0x41, width - 0x14, height - 200, 2, 0, 0xd, 0, 1) makes the log's control and its
  answer goes to `DAT_007bf1b4` (`0x4a0165`); a null answer stops here too.
- With a control: `FUN_004b7c00(window, control; RET 8: 0x19, 0x1e)`, `FUN_0049e340(window,
  control)` and `dialog_select_line` (`FUN_004b82f0`, ECX the window, EDX -1 from
  `OR EDX,-1` at `0x4a0188`) — the log opens with no line lit (npc-menu.md "The selected
  line", which cites this call site as the message log's).

## The oracle

Every callee is hooked at its entry and recorded as (address, ECX, EDX, the stack words), in
call order; each answer the model needs — the window, the two strings, the record, the control
— comes from the case, so a call that does not happen, or happens with the wrong window, shows
up. The globals `DAT_007bf1b0` and `DAT_007bf1b4` and the SEH chain at `FS:[0]` are read back
afterwards. EAX is not part of the claim: the code only moves it between calls.

Fixed cases cover each path: the window already open, a full open, a null record and a null
control (both stopping early), and screen sizes that put the computed coordinates at their
edges; random cases re-roll all of it. `--mutation-check` plants defects in the model:
`open_gate_dropped`, `second_line_dropped`, `record_zero_goes_on`,
`control_null_goes_on`, `select_line_not_cleared` and `height_offsets_wrong`.

No MPQs are read. d2d has no message log (replaced.tsv: its UI keeps the log's lines itself).
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX

FUNC = 0x4A0050                # the open handler for the message log's window
MAKE_WINDOW = 0x4B7EB0         # fastcall (_, _): makes a window, answers it (ret 0x24)
WINDOW_SETUP = 0x4B8370        # (ECX window, EDX flag), no stack words
STRING_LOOKUP = 0x524A30       # ECX a TBL string id: its text (plain RET)
ADD_LINE = 0x4B85F0            # fastcall (window, text): adds a line (ret 0x18)
MEM_ALLOC = 0x413020           # storm_mem_alloc(size, file, line, flags), ret 0x10
MAKE_CONTROL = 0x4BF8F0        # fastcall (record, _): makes the log's control (ret 0x24)
CONTROL_SETUP = 0x4B7C00       # (window, control): two stack words 0x19, 0x1e (ret 8)
CONTROL_SHOW = 0x49E340        # (ECX window, EDX control), no stack words
SELECT_LINE = 0x4B82F0         # dialog_select_line(window, line)
WINDOW_WORD = 0x7BF1B0         # DAT_007bf1b0: the message log's window handle
CONTROL_WORD = 0x7BF1B4        # DAT_007bf1b4: its control
WIDTH_WORD = 0x71146C          # the screen's width word
HEIGHT_WORD = 0x711470         # and its height
LABEL = 0x4A0030               # the label string this file passes to the window calls
FILE_STRING = 0x6CC82C         # the ".\Src\UI\text.cpp" storm_mem_alloc is told
STRING_IDS = (0xFC3, 0x1030)   # the two TBL strings the log's lines are labelled with
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


# What each hooked callee's record keeps: the registers that call sets on purpose. The others
# (EDX into storm_mem_alloc, ECX and EDX into FUN_004bf8f0) are leftovers of earlier code and
# carry nothing of this function's claim.
KEEP = {MAKE_WINDOW: ("ecx", "edx"), WINDOW_SETUP: ("ecx", "edx"), STRING_LOOKUP: ("ecx",),
        ADD_LINE: ("ecx", "edx"), MEM_ALLOC: (), MAKE_CONTROL: ("ecx",),
        CONTROL_SETUP: ("ecx", "edx"), CONTROL_SHOW: ("ecx", "edx"), SELECT_LINE: ("ecx", "edx")}
STACK_WORDS = {MAKE_WINDOW: 9, WINDOW_SETUP: 0, STRING_LOOKUP: 0, ADD_LINE: 6, MEM_ALLOC: 4,
               MAKE_CONTROL: 9, CONTROL_SETUP: 2, CONTROL_SHOW: 0, SELECT_LINE: 0}


class Rig:
    """Runs FUN_004a0050 on game.exe with every callee hooked and recorded."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.answers = {}       # address -> the value its next call hands back; "strings" a tuple
        for address in KEEP:
            self.machine.hook(address, self.recorder(address), STACK_WORDS[address])

    def recorder(self, address):
        """A hook that logs the call's chosen registers and stack words and answers from the case."""
        def record(current):
            entry = [address]
            for name in KEEP[address]:
                value = current.mu.reg_read({"ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX}[name])
                # the line index dialog_select_line takes is signed; -1 means no line lit
                entry.append(_s32(value) if address == SELECT_LINE and name == "edx" else _u32(value))
            entry += tuple(_u32(current.arg(at)) for at in range(STACK_WORDS[address]))
            if address == STRING_LOOKUP:
                texts = self.answers.get("strings", ())
                count = sum(1 for past in self.log if past[0] == STRING_LOOKUP)
                self.log.append(tuple(entry))
                return texts[count] if count < len(texts) else 0
            self.log.append(tuple(entry))
            return self.answers.get(address, 0)
        return record


def _s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, mutation=None):
    """The expected (call log, DAT_007bf1b0, DAT_007bf1b4) for one case: the disassembly of
    FUN_004a0050 in order, with each hooked callee answering what the case says."""
    width, height = case["width"], case["height"]
    window = _u32(case["window"])
    if window and mutation != "open_gate_dropped":                     # 0x4a0069: already open
        return [], window, _u32(case["control"])

    made = _u32(case["made_window"])
    log = [(MAKE_WINDOW, 5, 0x1E, LABEL, 0, 0, 0, 0, _u32(width - 0x14), _u32(height - 0x82), 0, 0),
           (WINDOW_SETUP, made, 1)]
    lines = [(STRING_IDS[0], (0x15, 0, 4, 1, 0, 0))]
    if mutation != "second_line_dropped":
        second_height = height - (0xA5 if mutation != "height_offsets_wrong" else 0x9D)
        lines.append((STRING_IDS[1], (_u32(second_height), 0, 0, 1, LABEL, 1)))
    for at, (text_id, words) in enumerate(lines):
        log.append((STRING_LOOKUP, text_id))
        log.append((ADD_LINE, made, case["texts"][at], *words))

    # storm_mem_alloc is asked for either way; the answer's zero takes the null path (0x4a012a).
    log.append((MEM_ALLOC, 0xC, FILE_STRING, _u32(-1), 0))
    record = _u32(case["record"])
    control_word = 0
    if record or mutation == "record_zero_goes_on":
        control_height = height - (200 if mutation != "height_offsets_wrong" else 0xC0)
        # FUN_004bf8f0 is called before its answer is tested: a null control stops at 0x4a016a.
        log.append((MAKE_CONTROL, record, 5, 0x41, _u32(width - 0x14), _u32(control_height),
                    2, 0, 0xD, 0, 1))
        control_word = _u32(case["control_made"])
    if not control_word and mutation != "control_null_goes_on":        # 0x4a015a or 0x4a016a: stop
        return log, made, 0

    selected = _s32(control_word) if mutation == "select_line_not_cleared" else -1
    log += [(CONTROL_SETUP, made, control_word, 0x19, 0x1E),
            (CONTROL_SHOW, made, control_word),
            (SELECT_LINE, made, selected)]
    return log, made, control_word


def fixed_cases():
    """One case per path through the function."""
    base = {"width": 640, "height": 480, "window": 0, "control": 0, "made_window": 0x11110000,
            "record": 0x22220000, "control_made": 0x33330000, "texts": (0x44440000, 0x55550000),
            "initial_log": ()}
    return [
        dict(base),                                                                     # a full open
        {**base, "window": 0x66660000, "control": 0x77770000},                         # already open: nothing runs
        {**base, "record": 0},                                                          # the record is null
        {**base, "control_made": 0},                                                    # the control is null
        {**base, "width": 800, "height": 600},                                          # a second screen size
        {**base, "width": 0x14, "height": 0x82},                                        # both offsets land on zero
        {**base, "width": 1, "height": 1},                                              # the arithmetic wraps
    ]


def random_case(rng):
    return {"width": rng.choice((320, 640, 800, 1024, rng.randrange(0, 4096))),
            "height": rng.choice((240, 480, 600, 768, rng.randrange(0, 4096))),
            "window": rng.choice((0, 0, rng.randrange(1, 0x10000000))),
            "control": rng.randrange(0, 3),
            "made_window": rng.randrange(1, 0x10000000),
            "record": rng.choice((0, 0, rng.randrange(1, 0x10000000))),
            "control_made": rng.choice((0, 0, rng.randrange(1, 0x10000000))),
            "texts": (rng.randrange(1, 0x10000000), rng.randrange(1, 0x10000000)),
            "initial_log": ()}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        want_log = [tuple(entry) for entry in model(one, mutation)[0]]
        want_window, want_control = model(one, mutation)[1], model(one, mutation)[2]
        rig.machine.w32(WIDTH_WORD, one["width"])
        rig.machine.w32(HEIGHT_WORD, one["height"])
        rig.machine.w32(WINDOW_WORD, one["window"])
        rig.machine.w32(CONTROL_WORD, one["control"])
        rig.answers = {MAKE_WINDOW: one["made_window"], MEM_ALLOC: one["record"],
                       MAKE_CONTROL: one["control_made"], "strings": one["texts"]}
        rig.log = []
        rig.machine.call(FUNC)
        got_log = rig.log
        got_window, got_control = _u32(rig.machine.r32(WINDOW_WORD)), _u32(rig.machine.r32(CONTROL_WORD))
        if got_log != list(want_log):
            for at, (have, expected) in enumerate(zip(got_log, want_log)):
                if have != tuple(expected):
                    return f"case {number}: call {at} {have} differs from the expected {tuple(expected)}"
            return f"case {number}: {len(got_log)} calls against the expected {len(want_log)}"
        if got_window != _u32(want_window):
            return f"case {number}: DAT_007bf1b0 is {got_window:#x}, the model says {_u32(want_window):#x}"
        if got_control != _u32(want_control):
            return f"case {number}: DAT_007bf1b4 is {got_control:#x}, the model says {_u32(want_control):#x}"
    return None


MUTATIONS = [
    "open_gate_dropped",         # a window already at DAT_007bf1b0 is built again
    "second_line_dropped",       # only the first TBL string becomes a line
    "record_zero_goes_on",       # a null record still goes on to make a control
    "control_null_goes_on",      # a null control still gets set up, shown and selected
    "select_line_not_cleared",   # the log opens with the control's own value as its line
    "height_offsets_wrong",      # height - 0xa5 and height - 200 are off by eight
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} message log open cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
