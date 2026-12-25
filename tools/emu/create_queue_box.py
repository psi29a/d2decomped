# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the create queue box FUN_004453b0 of stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python create_queue_box.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004453b0

FUN_004453b0 (`0x4453b0..0x44552a`, no arguments, plain `RET`) fills in the
"create queue" box that chatdlg.md "The create queue" describes. Every control
comes from one loader and every label from the string table, so the whole of it
is a sequence of calls this oracle records:

    004453ba  push 0x70d300 / call 0x4f93c0 / mov [0x798bec],eax     ; the queue panel entry
    004453c4  push 0x70eaa0 / call 0x4f93c0 / mov [0x798bf0],eax     ; its title control
    004453d3  mov ecx,0x141e / call 0x524a30                          ; "CREATE GAME" ...
    004453ea  call 0x4fd060                                           ; ... onto that control
    004453ef  push 0x70ead0 / call 0x4f93c0 / mov [0x798bf4],eax     ; the text control
    00445403  mov ecx,0x2b0f / call 0x524a30 / call 0x4fd060         ; "You are in line ..." onto it
    0044541d  mov edx,0x6ffc44 (" ") / push 0 / call 0x4fcff0        ; and its second word cleared
             then a 0x190-byte buffer at [ebp-0x2c8] and a 0xc8-byte one at [ebp-0x138] zeroed
    00445443  call 0x449e20                                           ; the queue position (DAT_00799104)
    00445448  push eax / push "%d " / call 0x6823fd                   ; ... formatted into [ebp-0x70]
    00445465  call 0x526320                                           ; ... widened into [ebp-0x138], 0x32 units
    0044547c  call 0x5267e0                                           ; the main buffer takes 0x2b12
    00445493  call 0x526700                                           ; ... then 0xf9a, the colour code
             wsprintfA([ebp-0xc], "%d", 0) through the import at 0x6cc468, widened (0x526f20, two
             units) and appended like the rest; last the position text
    004454f6  call 0x4fd060                                           ; the assembled text onto the control
    004454fb  push 0x70eb30 / call 0x4f93c0                           ; the CANCEL button into
             mov [0x798c48],eax / call 0x4fa450                        DAT_00798c48 and DAT_007d55d0
    00445515  push 0x70eb60 / call 0x4f93c0 / mov [0x798c28],eax     ; the timer
    00445521  xor ecx,ecx / call 0x43dad0                             ; and DAT_0077bc4c hidden

## The oracle

The queue position is planted in `DAT_00799104`, which `FUN_00449e20` reads for
real. The loader hands out this case's handles, one per record, and the string
table answer markers written into memory this case plants; both are hooked to
record what they were asked for. The two buffer helpers read the source text out
of memory and keep the destination readable, so the assembled string can be read
back at the control that receives it, and `wsprintfA` (the import at 0x6cc468)
writes its own result. The model derives the same rows in the same order and the
five globals afterwards, then diffs both against the run.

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
FUNC = 0x4453B0
STOCK = bytes.fromhex("558bec81ecc8020000")   # push ebp; mov ebp,esp; sub esp,0x2c8
assert len(STOCK) == 9, f"STOCK is {len(STOCK)} bytes"

QUEUE_POSITION_G = 0x799104      # the queue position (mcp-connect.md), read by FUN_00449e20
PANEL_G = 0x798BEC               # the five globals this function writes ...
TITLE_G = 0x798BF0
TEXT_G = 0x798BF4
CANCEL_G = 0x798C48
TIMER_G = 0x798C28
STORED_G = 0x7D55D0              # ... and the one FUN_004fa450 writes

LOAD_RECORD = 0x4F93C0           # a record pointer (ret 4) becomes a control handle
STRING_BY_ID = 0x524A30          # tbl_string_by_id, ECX an id
SET_TEXT = 0x4FD060              # a control and a text
SET_WORD = 0x4FCFF0              # a control, a text and one stack word (ret 4)
WIDE_COPY = 0x5267E0             # dst takes the source text
WIDE_APPEND = 0x526700           # wcs_cat: the source is added on
UNITS_TO_WIDE = 0x526320         # a narrow text and a unit count (utf8_to_units.md)
NARROW_TO_WIDE = 0x526F20        # a byte string, a count (ret 4)
FORMAT = 0x6823FD                # the CRT's own sprintf: three words its caller cleans
STORE_CONTROL = 0x4FA450         # DAT_007d55d0 = its argument (ret 4)
HIDE_CONTROL = 0x43DAD0          # hides DAT_0077bc4c, returns 1
WSPRINTF_IMPORT_SLOT = 0x6CC468   # the import table slot; the harness's own stub is what runs

RECORDS = (0x70D300, 0x70EAA0, 0x70EAD0, 0x70EB30, 0x70EB60)
STRING_IDS = (0x141E, 0x2B0F, 0x2B12, 0xF9A)
SPACE_G = 0x6FFC44               # the word FUN_004fcff0 is handed for the text control
POSITION_FORMAT = "%d "          # at 0x6d57d8
DIGIT_FORMAT = "%d"              # and at 0x6d57bc
DIGIT_ADDRESS = 0x6D57BC
UNIT_LIMIT = 0x32                # the count FUN_00526320 is given (0x44545a)
WIDEN_COUNT = 2                  # and the count FUN_00526f20 is given (0x4454be)

DATA_WORDS = {SPACE_G: " ", 0x6D57D8: "%d ", DIGIT_ADDRESS: "%d"}   # game.exe's own words


def put(machine, address, text):
    """Write one NUL-terminated byte string where a hook can read it back."""
    machine.mu.mem_write(address, text.encode("latin-1") + b"\0")


MASK = 0xFFFFFFFF


def decimal(value):
    """The text game.exe's own "%d" gives for the word in DAT_00799104."""
    return str(value - 0x100000000 if value >= 0x80000000 else value)


class CaseFailure(Exception):
    pass


class World:
    """One emulator's hooks: the loader, the string table, the buffers and the two writes."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.handles = {}
        self.markers = {}
        for index, record in enumerate(RECORDS):
            self.handles[record] = 0x1000 + 0x100 * index
        for identifier in STRING_IDS:
            address = machine.alloc(0x40)
            self.markers[identifier] = (address, f"#{identifier:04x}")
            put(machine, address, f"#{identifier:04x}")
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        for address, word in DATA_WORDS.items():
            held = machine.cstr(address)
            if held != word:
                raise SystemExit(f"{address:06x} holds {held!r}, not the {word!r} this oracle reads")
        machine.hook(LOAD_RECORD, self._load, 1)
        machine.hook(STRING_BY_ID, self._string, 0)
        machine.hook(SET_TEXT, self._set_text, 0)
        machine.hook(SET_WORD, self._set_word, 1)
        machine.hook(WIDE_COPY, self._copy, 0)
        machine.hook(WIDE_APPEND, self._append, 0)
        machine.hook(UNITS_TO_WIDE, self._units, 1)
        machine.hook(NARROW_TO_WIDE, self._widen, 1)
        machine.hook(FORMAT, self._format, 0)
        machine.hook(STORE_CONTROL, self._store, 1)
        machine.hook(HIDE_CONTROL, self._hide, 0)
        for address, (name, _) in list(machine.slots.items()):
            if name == "wsprintfA":
                machine.slots[address] = (name, self._wsprintf)

    def _load(self, event):
        """The record loader: which record, and the handle this case gives it."""
        record = event.arg(0)
        self.log.append(("load", record))
        return self.handles.get(record, 0xFFE0)

    def _string(self, event):
        """The string table: the id asked for and the marker planted for it."""
        registers = event.mu
        identifier = registers.reg_read(emu.UC_X86_REG_ECX)
        self.log.append(("string", identifier))
        return self.markers.get(identifier, (0, ""))[0]

    def _set_text(self, event):
        """A control given a text: the handle and what that text holds."""
        registers = event.mu
        control = registers.reg_read(emu.UC_X86_REG_ECX)
        self.log.append(("text", control, self.machine.cstr(registers.reg_read(emu.UC_X86_REG_EDX))))
        return 0

    def _set_word(self, event):
        """A control, a text and one word: all three recorded."""
        registers = event.mu
        control = registers.reg_read(emu.UC_X86_REG_ECX)
        self.log.append(("word", control, self.machine.cstr(registers.reg_read(emu.UC_X86_REG_EDX)),
                         event.arg(0)))
        return 0

    def _copy(self, event):
        """The main buffer takes a text: the source is recorded and kept readable."""
        registers = event.mu
        source = self.machine.cstr(registers.reg_read(emu.UC_X86_REG_EDX))
        put(self.machine, registers.reg_read(emu.UC_X86_REG_ECX), source)
        self.log.append(("copy", source))
        return 0

    def _append(self, event):
        """A text added on: recorded, and the buffer left holding both."""
        machine = self.machine
        registers = event.mu
        destination = registers.reg_read(emu.UC_X86_REG_ECX)
        source = machine.cstr(registers.reg_read(emu.UC_X86_REG_EDX))
        held = machine.cstr(destination)
        put(machine, destination, held + source)
        self.log.append(("append", source))
        return 0

    def _units(self, event):
        """The narrow text and the count it is widened under; the destination keeps the text."""
        registers = event.mu
        source = self.machine.cstr(registers.reg_read(emu.UC_X86_REG_EDX))
        put(self.machine, registers.reg_read(emu.UC_X86_REG_ECX), source)
        self.log.append(("units", source, event.arg(0)))
        return 0

    def _widen(self, event):
        """The same for the two-unit widening of wsprintfA's result."""
        registers = event.mu
        source = self.machine.cstr(registers.reg_read(emu.UC_X86_REG_EDX))
        put(self.machine, registers.reg_read(emu.UC_X86_REG_ECX), source)
        self.log.append(("widen", source, event.arg(0)))
        return 0

    def _format(self, event):
        """The CRT's sprintf: the format and its value, and the text it leaves behind."""
        fmt = self.machine.cstr(event.arg(1))
        put(self.machine, event.arg(0), fmt.replace("%d", decimal(event.arg(2))))
        self.log.append(("format", fmt, event.arg(2)))
        return 0

    def _wsprintf(self, machine):
        """The import: the same three words, and the text it leaves in its buffer."""
        fmt = machine.cstr(machine.arg(1))
        put(machine, machine.arg(0), fmt.replace("%d", decimal(machine.arg(2))))
        self.log.append(("format", fmt, machine.arg(2)))
        return 0, 0

    def _store(self, event):
        """The control FUN_004fa450 keeps for DAT_007d55d0."""
        self.machine.w32(STORED_G, event.arg(0))
        self.log.append(("store", event.arg(0)))
        return 0

    def _hide(self, event):
        """The hide of DAT_0077bc4c, with the word it is given."""
        registers = event.mu
        self.log.append(("hide", registers.reg_read(emu.UC_X86_REG_ECX)))
        return 1


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def marker(world, identifier):
    """The text this case planted for one string id."""
    return world.markers[identifier][1] if identifier in world.markers else ""


def expected(world, case, claim=None):
    """The rows one case should record, then the five globals and DAT_007d55d0."""
    position = case["position"] & MASK        # the word DAT_00799104 holds after the plant
    place = decimal(position)
    handle_of = {record: 0x1000 + 0x100 * index for index, record in enumerate(RECORDS)}
    panel = 0 if claim_on(case, "panel_not_stored") else handle_of[RECORDS[0]]
    title = panel if claim_on(case, "label_on_the_panel") else handle_of[RECORDS[1]]
    text = handle_of[RECORDS[2]]
    cancel = handle_of[RECORDS[3]]
    timer = 0 if claim_on(case, "timer_not_stored") else handle_of[RECORDS[4]]
    word_argument = 1 if claim_on(case, "word_argument_guessed") else 0
    unit_limit = 1 if claim_on(case, "position_under_one_unit") else UNIT_LIMIT
    rows = [("load", RECORDS[0]), ("load", RECORDS[1]), ("string", 0x141E),
            ("text", title, marker(world, 0x141E)), ("load", RECORDS[2]), ("string", 0x2B0F),
            ("text", text, marker(world, 0x2B0F))]
    if not claim_on(case, "second_word_skipped"):
        rows.append(("word", text, " ", word_argument))
    position_text = POSITION_FORMAT.replace("%d", place)
    rows.append(("format", POSITION_FORMAT, position))
    rows.append(("units", position_text, unit_limit))
    held = marker(world, 0x2B12)
    rows.append(("string", 0x2B12))
    rows.append(("copy", held))
    if not claim_on(case, "colour_code_skipped"):
        rows.append(("string", 0xF9A))
        rows.append(("append", marker(world, 0xF9A)))
        held += marker(world, 0xF9A)
    rows.append(("format", DIGIT_FORMAT, 0))
    if not claim_on(case, "zero_not_widened"):
        rows.append(("widen", decimal(0), WIDEN_COUNT))
        rows.append(("append", decimal(0)))
        held += decimal(0)
    rows.append(("append", position_text))
    rows.append(("text", text, held + position_text))
    rows.append(("load", RECORDS[3]))
    rows.append(("store", cancel))
    rows.append(("load", RECORDS[4]))
    rows.append(("hide", 0))
    stored = 0 if claim_on(case, "store_target_lost") else cancel
    globals_after = {"798bec": panel, "798bf0": title, "798bf4": text, "798c48": cancel,
                     "798c28": timer, "7d55d0": stored}
    return rows, globals_after


def verify(machine, world, case, claim=None):
    """Run the box and diff its rows and its globals against the model."""
    planted = dict(case)
    planted["claim"] = claim
    machine.w32(QUEUE_POSITION_G, case["position"])
    for address in (PANEL_G, TITLE_G, TEXT_G, CANCEL_G, TIMER_G):
        machine.w32(address, 0xA5A5A5A5)
    machine.w32(STORED_G, 0xA5A5A5A5)
    world.log.clear()
    machine.call(FUNC, limit=60_000)
    want_rows, want_globals = expected(world, planted)
    if world.log != want_rows:
        raise CaseFailure(diff(world.log, want_rows))
    got = {name: machine.r32(address) for name, address in
           (("798bec", PANEL_G), ("798bf0", TITLE_G), ("798bf4", TEXT_G), ("798c48", CANCEL_G),
            ("798c28", TIMER_G), ("7d55d0", STORED_G))}
    if got != want_globals:
        raise CaseFailure(f"the globals: got {got} want {want_globals}")
    return case


def diff(rows, want):
    """The first row that disagrees, for the failure text."""
    for index in range(max(len(rows), len(want))):
        got = rows[index] if index < len(rows) else None
        asked = want[index] if index < len(want) else None
        if got != asked:
            return f"row {index}: got {got} want {asked}"
    return "the run and the model differ past their last row"


def make(seed, **overrides):
    """A case: a queue position."""
    rng = random.Random(seed)
    case = {"seed": seed, "position": rng.choice((0, 1, rng.randrange(0, 40), rng.randrange(-8, 0))),
            "claim": None}
    case.update(overrides)
    return case


FIXED = (
    ("an_empty_queue", {"position": 0}),
    ("a_place_in_line", {"position": 3}),
    ("a_large_position", {"position": 1234}),
)

CLAIMS = ("panel_not_stored", "label_on_the_panel", "second_word_skipped", "word_argument_guessed",
          "position_under_one_unit", "colour_code_skipped", "zero_not_widened",
          "timer_not_stored", "store_target_lost")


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
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(seed + made)
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} create_queue_box ({len(fixed)} of them fixed)")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(step)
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