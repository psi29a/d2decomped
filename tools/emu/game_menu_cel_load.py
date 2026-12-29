# SPDX-License-Identifier: GPL-3.0-or-later
r"""The game menu's cel load: FUN_0047dbb0 of game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python game_menu_cel_load.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 0047dbb0

`FUN_0047dbb0` (gamemenu_cel_load, 0x47dbb0..0x47dd50) takes a count object in
`ECX` and the record array in `EDX`; its caller `FUN_0047dd70` passes two .data
globals of the game menu's own (0x713044 over 0x713220 for the options menu). A
null either runs the internal-error block for its line — 0x4e8 for the count
object, 0x4e9 for the array — through `FUN_00408090`, `FUN_00408a60` and
`exit(-1)`. The language folder code is then asked for once (`FUN_00525260`,
mode 0, into a four-byte local), even when the count is zero or negative.

Each record is 0x550 bytes: its kind at +0, an expansion-only flag at +4, its
name inline at +0xc, a release pointer at +0x118, a sub-count at +0x120 and up
to four sub-names of 0x104 bytes from +0x12c, with five handle slots closing the
record — its own at +0x53c and the sub-cels' from +0x540, which is where the
array's words 0x150 + 0x154 per record put them.

A record whose +4 is not zero goes through `FUN_00408f20` first and the whole
record is skipped without its release call when that answers 0. Otherwise the
name at +0xc is formatted into a path — `DATA\LOCAL` (`0x6d41a8`) + `\UI\` + the
folder code + `\` + the name, `%s\UI\%s\%s` (`0x6d41e4`) through the CRT's
`sprintf` (`FUN_006823fd`) — and loaded with `FUN_004788b0`, EDX zeroed; an empty
name loads nothing and skips the rest. The handle is kept at +0x53c when the kind
at +0 is 1, whose sub-count must then be one to four (else line 0x4fe) and whose
names from +0x12c are loaded the same way, an empty one running line 0x501; those
handles go to +0x540 onwards. The pointer at +0x118 is then called with the
record in `ECX` and 0 in `EDX`, and the next record starts 0x550 on.

The oracle plants a count object, records with their names and sub-names, folder
codes and release pointers, hooks the folder call, both formatters' inputs, the
loader, the expansion test and the three diagnostic calls, and checks every case
against a model of the loop plus the whole record array read back afterwards.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x47DBB0
STOCK = bytes.fromhex("558bec81ec18010000")     # push ebp; mov ebp,esp; sub esp,0x118

FOLDER_CODE = 0x525260         # the language folder code: a buffer and a mode on the stack, RET 8
SPRINTF = 0x6823FD             # the CRT's sprintf: cdecl, its caller pops the five words
LOAD_CEL = 0x4788B0            # the path in ECX, the flag in EDX, a plain RET
EXPANSION = 0x408F20           # whether the expansion is installed; no arguments
ASSERT_SITE = 0x408090         # hands back a value FUN_00408A60 reports; its word stays
REPORT = 0x408A60              # (the string, that value, the line); its caller pops three words
EXIT = 0x681E09                # exit(-1) ends a run

ROOT = "DATA\\LOCAL"           # at 0x6D41A8
SHAPE = "%s\\UI\\%s\\%s"       # at 0x6D41E4
EMPTY_STRING = 0x6CC837        # the single NUL byte the block reports
RELEASE_SLOT = emu.STUB + 0xF000      # the address a record's release pointer holds

RECORD_SIZE = 0x550
OFF_KIND, OFF_EXPANSION_ONLY, OFF_NAME = 0x0, 0x4, 0xC
OFF_RELEASE, SUB_COUNT, SUB_NAMES = 0x118, 0x120, 0x12C
NAME_SIZE = 0x104                      # a sub-name's stride
OWN_HANDLE_SLOT, HANDLE_SLOT = 0x53C, 0x150   # the record's own handle; the array's first word they take
LINE_NO_COUNT, LINE_NO_BASE = 0x4E8, 0x4E9
LINE_BAD_SUB_COUNT, LINE_EMPTY_SUB_NAME = 0x4FE, 0x501

HANDLE_STEP = 0x20             # a handle of one run points at a plain return this far on
HANDLE_SLOTS = 0x100
SENTINEL = 0xDEADBEEF          # what the hooked FUN_00408090 hands back
EXIT_CODE = 0xFFFFFFFF         # exit(-1)
PREFILL = 0xA5                 # what a planted record holds where nothing writes
SLACK = RECORD_SIZE + 2 * NAME_SIZE


class CaseFailure(Exception):
    pass


def put(machine, address, text):
    """One NUL-terminated string; the bytes after it keep their fill on both sides."""
    machine.mu.mem_write(address, text.encode("latin-1") + b"\0")


class Case:
    """One run: what the count object holds and what each of its records holds."""

    def __init__(self, tag, count=1, folder="ENG", expansion=1, null_count=False, null_base=False):
        self.tag = tag
        self.count = count                        # what [ECX] reads
        self.folder = folder                      # what FUN_00525260 writes into its buffer
        self.expansion = expansion                # what FUN_00408F20 answers
        self.null_count = null_count              # ECX 0 rather than a count object
        self.null_base = null_base                # EDX 0 rather than an array
        self.entries = []

    def add(self, kind=0, expansion_only=0, name="", sub_count=0, subs=(), release=True):
        self.entries.append((kind, expansion_only, name, sub_count, list(subs), release))
        return self


NAMED_CASES = (
    Case("a null count object", 3, null_count=True).add(name="one").add(name="two").add(name="three"),
    Case("a null record array", 2, null_base=True).add(name="one").add(name="two"),
    Case("a count of zero", 0),
    Case("a negative count", -2).add(name="one"),
    Case("a menu item with three sub-items", 1, folder="FRA")
    .add(kind=1, name="LightQuality", sub_count=3, subs=("Low", "Medium", "High")),
    Case("an expansion-only record on a classic install", 2, expansion=0)
    .add(kind=1, expansion_only=1, name="Resolution", sub_count=2, subs=("640x480", "800x600"))
    .add(name="Exit"),
    Case("the same record with the expansion", 1)
    .add(kind=1, expansion_only=1, name="AutoMapMode", sub_count=2, subs=("Full", "Mini")),
    Case("a record with no name", 2)
    .add(kind=1, name="", sub_count=2, subs=("a", "b"))
    .add(name="Exit"),
    Case("a kind-2 record that carries sub-names", 1).add(kind=2, name="Sound", sub_count=2,
                                                          subs=("Volume", "Music")),
    Case("a record with no sub-cels", 1).add(kind=1, name="Options", sub_count=0),
    Case("five sub-cels", 1).add(kind=1, name="Res", sub_count=5,
                                 subs=("640x480", "800x600", "1024x768", "a", "b")),
    Case("an empty sub-name", 1).add(kind=1, name="Diff", sub_count=2, subs=("Normal", "")),
    Case("a record without a release pointer", 1).add(name="ReturnToGame", release=False),
)


def make_case(rng):
    case = Case("random", count=rng.randrange(-1, 4), folder=rng.choice(("ENG", "FRA", "POR")),
                expansion=rng.choice((0, 1)), null_base=rng.random() < 0.05)
    for _ in range(max(case.count, 0)):
        kind = rng.choice((0, 1, 1, 2))
        sub_count = rng.randrange(0, 7) if kind == 1 else rng.randrange(0, 3)
        case.add(kind=kind, expansion_only=rng.choice((0, 0, 1)), name=f"n{rng.randrange(1000)}",
                 sub_count=sub_count, subs=tuple(f"s{index}" for index in range(min(sub_count, 5))),
                 release=rng.random() < 0.8)
    return case


class Rig:
    """Runs the real function with every callee hooked and the records planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.rows = []
        self.case = None
        self.records = 0
        self.handles = 0
        head = bytes(self.machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        for address, word in ((0x6D41A8, ROOT), (0x6D41E4, SHAPE)):
            held = self.machine.cstr(address)
            if held != word:
                raise CaseFailure(f"{address:#x} holds {held!r}, not the {word!r} this oracle reads")
        if RELEASE_SLOT in self.machine.slots:
            raise CaseFailure(f"the stub slot {RELEASE_SLOT:#x} is taken by an import")
        self.machine.slots[RELEASE_SLOT] = ("release", self.on_release)
        region = self.machine.alloc(HANDLE_STEP * HANDLE_SLOTS)
        self.machine.mu.mem_write(region, b"\xC3" * HANDLE_STEP * HANDLE_SLOTS)
        self.handle_region = region
        for address, handler, words in ((FOLDER_CODE, self.on_folder_code, 2), (SPRINTF, self.on_sprintf, 0),
                                        (LOAD_CEL, self.on_load, 0), (EXPANSION, self.on_expansion, 0),
                                        (ASSERT_SITE, self.on_assert_site, 0), (REPORT, self.on_report, 0),
                                        (EXIT, self.on_exit, 0)):
            self.machine.hook(address, handler, words)

    # ---- the hooks ------------------------------------------------------
    def on_folder_code(self, event):
        """The language folder code: it writes into the buffer its first argument names."""
        mode = event.arg(1)
        put(event, event.arg(0), self.case.folder)
        self.rows.append(("folder", mode))
        return 0

    def on_sprintf(self, event):
        """The path builder: the format and its three strings, formatted for real."""
        held = self.machine.cstr(event.arg(1))
        if held != SHAPE:
            raise CaseFailure(f"the format at {event.arg(1):#x} is {held!r}, not {SHAPE!r}")
        parts = [self.machine.cstr(event.arg(index)) for index in (2, 3, 4)]
        pieces = SHAPE.split("%s")
        path = pieces[0] + "".join(part + middle for part, middle in zip(parts, pieces[1:]))
        put(event, event.arg(0), path)
        self.rows.append(("path", path))
        return len(path)

    def on_load(self, event):
        """The cel loader: the path it is handed and the flag beside it."""
        path = self.machine.cstr(event.mu.reg_read(emu.UC_X86_REG_ECX))
        self.rows.append(("load", path, event.mu.reg_read(emu.UC_X86_REG_EDX)))
        handle = self.handle_region + HANDLE_STEP * self.handles
        self.handles += 1
        return handle

    def on_expansion(self, event):
        self.rows.append(("expansion",))
        return self.case.expansion

    def on_assert_site(self, event):
        self.rows.append(("site", event.arg(0)))
        return SENTINEL

    def on_report(self, event):
        self.rows.append(("report", event.arg(0), event.arg(1), event.arg(2)))
        return 0

    def on_exit(self, event):
        self.rows.append(("exit", event.arg(0)))
        event.mu.emu_stop()
        return 0

    def on_release(self, event):
        """A record's release pointer: called with the record in ECX and 0 in EDX."""
        base = event.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        self.rows.append(("release", base - self.records, event.mu.reg_read(emu.UC_X86_REG_EDX)))
        return (0, 0)

    # ---- one run --------------------------------------------------------
    def plant(self, case):
        size = max(case.count, 0) * RECORD_SIZE + SLACK if not case.null_base else 0
        records = self.machine.alloc(size) if size else 0
        if size:
            self.machine.mu.mem_write(records, bytes([PREFILL]) * size)
            for index in range(max(case.count, 0)):
                kind, expansion_only, name, sub_count, subs, release = case.entries[index]
                record = records + index * RECORD_SIZE
                self.machine.w32(record + OFF_KIND, kind)
                self.machine.w32(record + OFF_EXPANSION_ONLY, expansion_only)
                put(self.machine, record + OFF_NAME, name)
                self.machine.w32(record + OFF_RELEASE, RELEASE_SLOT if release else 0)
                self.machine.w32(record + SUB_COUNT, sub_count)
                for slot, sub in enumerate(subs):
                    put(self.machine, record + SUB_NAMES + NAME_SIZE * slot, sub)
        count_object = 0 if case.null_count else self.machine.alloc(4)
        if not case.null_count:
            self.machine.w32(count_object, case.count)
        return count_object, records, size

    def run(self, case):
        self.case = case
        self.rows = []
        self.handles = 0
        count_object, records, size = self.plant(case)
        self.records = records
        self.machine.call(FUNC, ecx=count_object, edx=records, limit=400_000)
        image = b"" if case.null_base else bytes(self.machine.read(records, size))
        return list(self.rows), image


class Model:
    """The rows and the record array one case should leave behind, with its defects."""

    def __init__(self, case, handle_region, mutation=None):
        self.case = case
        self.region = handle_region
        self.m = mutation or ""

    def failure(self, line):
        return [("site", line), ("report", EMPTY_STRING, SENTINEL, line), ("exit", EXIT_CODE)]

    def build(self):
        case = self.case
        if case.null_count and self.m != "the_null_count_check_is_gone":
            return self.failure(LINE_NO_COUNT), template(case)
        rows = []
        count = 0 if case.null_count else case.count
        if not (count <= 0 and self.m == "the_folder_code_is_asked_only_with_records"):
            rows.append(("folder", 1 if self.m == "the_folder_code_is_asked_with_mode_one" else 0))
        if case.null_base:
            line = LINE_NO_BASE if self.m != "a_null_record_array_takes_the_count_line" else LINE_NO_COUNT
            return self.failure(line), b""

        image = bytearray(template(case))
        loaded = 0
        for index in range(max(count, 0)):
            kind, expansion_only, name, sub_count, subs, release = case.entries[index]
            record = index * RECORD_SIZE
            if expansion_only or self.m == "the_expansion_test_also_runs_without_the_flag":
                if self.m != "an_expansion_only_record_needs_no_test":
                    rows.append(("expansion",))
                    backwards = self.m == "the_expansion_answer_is_read_backwards"
                    if (case.expansion != 0) if backwards else (case.expansion == 0):
                        continue            # the record is skipped without its release call
            loads_name = bool(name) or self.m == "an_empty_name_loads_anyway"
            if loads_name:
                path = f"{ROOT}\\UI\\{name}" if self.m == "the_language_folder_is_missing_from_the_path" \
                    else f"{ROOT}\\UI\\{case.folder}\\{name}"
                rows.append(("path", path))
                rows.append(("load", name if self.m == "the_name_is_loaded_rather_than_the_path" else path, 0))
                word = (HANDLE_SLOT + 0x154 * index) // 4 if self.m == "the_own_handle_goes_to_the_first_sub_slot" \
                    else (record + OWN_HANDLE_SLOT) // 4
                if self.m != "the_own_handle_is_not_stored":
                    write(image, 4 * word, self.handle(loaded))
                loaded += 1

            if loads_name and (kind == 1 or self.m == "a_record_of_any_kind_takes_sub_cels"):
                low = 0 if self.m == "a_zero_sub_count_is_allowed" else 1
                high = 8 if self.m == "the_sub_count_ceiling_is_eight" else 4
                if not low <= sub_count <= high:
                    return rows + self.failure(LINE_BAD_SUB_COUNT), bytes(image)
                for slot in range(sub_count):
                    if not subs[slot] and self.m != "an_empty_sub_name_is_loaded":
                        return rows + self.failure(LINE_EMPTY_SUB_NAME), bytes(image)
                    path = f"{ROOT}\\UI\\{case.folder}\\{subs[slot]}"
                    rows.append(("path", path))
                    rows.append(("load", path, 1 if self.m == "a_sub_cel_load_carries_a_flag" else 0))
                    word = HANDLE_SLOT + 0x154 * index + slot
                    write(image, 4 * (word + 1 if self.m == "the_sub_handles_start_one_slot_on" else word),
                          self.handle(loaded))
                    loaded += 1

            if release and self.m != "the_release_pointer_is_never_used":
                rows.append(("release", (index + 1 if self.m == "the_release_names_the_next_record"
                                        else index) * RECORD_SIZE, 0))
        return rows, bytes(image)

    def handle(self, number):
        """The handle a load answers with."""
        return self.region + HANDLE_STEP * number


def template(case):
    """The record array as planted: the fill, then each record's fields."""
    size = max(case.count, 0) * RECORD_SIZE + SLACK if not case.null_base else 0
    image = bytearray(bytes([PREFILL]) * size)
    for index in range(max(case.count, 0)):
        kind, expansion_only, name, sub_count, subs, release = case.entries[index]
        record = index * RECORD_SIZE
        write(image, record + OFF_KIND, kind)
        write(image, record + OFF_EXPANSION_ONLY, expansion_only)
        put_bytes(image, record + OFF_NAME, name)
        write(image, record + OFF_RELEASE, RELEASE_SLOT if release else 0)
        write(image, record + SUB_COUNT, sub_count)
        for slot, sub in enumerate(subs):
            put_bytes(image, record + SUB_NAMES + NAME_SIZE * slot, sub)
    return bytes(image)


def write(image, offset, value):
    image[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")


def put_bytes(image, offset, text):
    data = text.encode("latin-1") + b"\0"
    image[offset:offset + len(data)] = data


MUTANTS = (
    ("takes a null count object for an empty list", "the_null_count_check_is_gone"),
    ("reports the record array's line with the count object's", "a_null_record_array_takes_the_count_line"),
    ("asks for the folder code only when there are records", "the_folder_code_is_asked_only_with_records"),
    ("asks for the folder code with mode 1", "the_folder_code_is_asked_with_mode_one"),
    ("runs the expansion test on records that do not need it", "the_expansion_test_also_runs_without_the_flag"),
    ("takes an expansion-only record without the test", "an_expansion_only_record_needs_no_test"),
    ("reads the expansion test backwards", "the_expansion_answer_is_read_backwards"),
    ("loads a record with no name", "an_empty_name_loads_anyway"),
    ("leaves the language folder out of the path", "the_language_folder_is_missing_from_the_path"),
    ("loads the name rather than the path just built", "the_name_is_loaded_rather_than_the_path"),
    ("hands a sub-cel's load a non-zero flag", "a_sub_cel_load_carries_a_flag"),
    ("takes sub-cels on any kind", "a_record_of_any_kind_takes_sub_cels"),
    ("lets a record with no sub-cels through", "a_zero_sub_count_is_allowed"),
    ("raises the sub-count ceiling to eight", "the_sub_count_ceiling_is_eight"),
    ("loads a sub-cel with no name", "an_empty_sub_name_is_loaded"),
    ("keeps the record's own handle nowhere", "the_own_handle_is_not_stored"),
    ("keeps the record's own handle at its first sub-cel's slot", "the_own_handle_goes_to_the_first_sub_slot"),
    ("starts a record's sub-cel handles one slot on", "the_sub_handles_start_one_slot_on"),
    ("releases the record that follows this one", "the_release_names_the_next_record"),
    ("never calls a record's release pointer", "the_release_pointer_is_never_used"),
)


def check_case(rig, case, mutation=None):
    """One case: every call it makes and the array it leaves behind."""
    rows, image = rig.run(case)
    want_rows, want_image = Model(case, rig.handle_region, mutation).build()
    if rows != want_rows:
        raise CaseFailure(f"{case.tag}: the calls are {rows}, expected {want_rows}")
    if image != want_image:
        offset = next((at for at in range(0, min(len(image), len(want_image)), 4)
                       if image[at:at + 4] != want_image[at:at + 4]), 0)
        raise CaseFailure(f"{case.tag}: the record array differs from {offset:#x} on "
                          f"(got {image[offset:offset + 16].hex()}, expected {want_image[offset:offset + 16].hex()})")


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
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = list(NAMED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for case in cases:
        check_case(rig, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} gamemenu_cel_load")

    if args.mutation_check:
        for description, mutation in MUTANTS:
            caught = next((str(err) for err in mismatches(rig, cases, mutation)), None)
            if caught is None:
                raise CaseFailure(f"mutant {description} ({mutation}) was not caught")
            print(f"mutant {description}: caught — {caught}")
        print("mutants ok")


def mismatches(rig, cases, mutation):
    """The cases a mutant shows up on."""
    for case in cases:
        try:
            check_case(rig, case, mutation)
        except CaseFailure as err:
            yield err


if __name__ == "__main__":
    main()