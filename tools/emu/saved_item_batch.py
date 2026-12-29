# SPDX-License-Identifier: GPL-3.0-or-later
"""The saved-item batch FUN_0056ace0 on game.exe 1.14d, against a Python model.

    cd tools/emu && .venv/bin/python saved_item_batch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056ace0

FUN_0056ace0 (ECX the game, EDX a word kept for item_put_back, the stack a
word to store the answer in, a pointer to the cursor, an end pointer and a
client record, `RET 0x10`) reads saved items out of a byte run until its limit
is reached, the run ends or a step fails. Each step reads the header of the
record at the cursor with saved_item_header (0x62ae20), builds the item unit
with item_from_record (0x558cb0) and runs stub_564cb0 (0x564cb0) on it. The
first step's unit is the batch's answer; each later unit is put in mode 4 with
FUN_00624690 and then goes through FUN_00562660, the socket-insert and
runeword path, with the answer's id read through FUN_00451f50 (unit +0xc, -1
for a null unit).

The number of later steps is not a parameter: saved_item_header writes it into
the reader struct's field at +0x14 during the first step, and the function
copies that word once into a local before the loop. A limit that is not
positive skips the loop (JG at 0056ad62), so only the first record is read.
Inside the loop the header's answer is not tested, so a -1 there changes
nothing; a later step whose item is null frees the answer through FUN_00555600
and ends the batch. Only the first step tests its header word for -1.

On success the cursor is stored through the pointer given as the second stack
word, past the last record read, the answer is stored through the first stack
word, and the answer is checked once more: with item flag 0x4000000 set (the
item data +0x18 flags of FUN_00628110) and no Runes.txt row (FUN_0062bed0),
item_put_back (0x563470) takes it back and the stored word becomes 0. The
result is 1; the failure paths return 0, clear the answer word the prologue
zeroed and leave the cursor word as the caller left it.

Its one call site (XrefsTo, 2026-12-28) is FUN_0056ae50, the save reader's
"kf" subsection handler: it checks the tag word 0x666b, then hands this
function a reader over the subsection and the client record.

## The oracle

Each case plants a run of record sizes and a script per step for
saved_item_header (the header word it writes to the reader struct and the step
limit it writes to +0x14), item_from_record (the unit it answers) and
FUN_00562660 (the insert result), calls FUN_0056ace0 and compares the result,
the two caller words and the whole call log with the model. The hooks cover
0x62ae20, 0x558cb0, 0x564cb0, FUN_00624690, FUN_00451f50, FUN_00562660,
FUN_00628110, FUN_0062bed0, item_put_back and FUN_00555600; their bodies stay
out of the claim, so the model owns the loop, the cursor arithmetic and the
two output writes. Cases cover a header that answers -1 on the first step, a
null item on the first step, a limit of 0, a limit whose second record is
missing, a failure on a later step (the answer freed), a batch that fills its
limit, a runeword answer with a row, a flagged answer without a row (put back,
the stored word cleared to 0), a non-flagged answer, and random runs.

Eleven mutants are planted in the model: `cursor_not_advanced`,
`limit_off_by_one`, `stored_unit_dropped`, `cursor_not_stored`,
`failure_not_reported`, `free_skipped`, `header_minus1_ignored`,
`runeword_check_skipped`, `put_back_flag_ignored`, `zero_limit_takes_one` and
`failure_clears_cursor`. Each is caught at the default count and at --count 1.

d2d has no counterpart of this function by name; the save reader's "kf"
subsection is described from the caller's side in net-join.md:227.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56ACE0              # ECX game, EDX a kept word, four stack words; RET 0x10
HEADER = 0x62AE20            # saved_item_header: five stack words, RET 0x14
FROM_RECORD = 0x558CB0       # item_from_record: six stack words, RET 0x18
STUB = 0x564CB0              # stub_564cb0: a bare RET
SET_MODE = 0x624690          # FUN_00624690: two stack words, RET 0x8
UNIT_ID = 0x451F50           # FUN_00451f50: ECX a unit, EAX the out; +0xc or -1
INSERT = 0x562660            # FUN_00562660: seven stack words, RET 0x1c
ITEM_FLAGS = 0x628110        # FUN_00628110: one stack word, RET 0x4
RUNEWORD = 0x62BED0          # FUN_0062bed0: one stack word, RET 0x4
PUT_BACK = 0x563470          # item_put_back: one stack word, RET 0x4
FREE_UNIT = 0x555600         # FUN_00555600: fastcall (game, unit), a bare RET
UNIT_AREA = 0x10000          # the region the scripted units live in
FLAG_RUNEWORD = 0x4000000    # the item flag the tail tests
MODE_BATCH = 4               # the mode each read unit is put in
FILLER_OUT = 0xAAAAAAAA      # what the caller's answer word holds before the call
FILLER_REF = 0xBBBBBBBB      # what the caller's cursor ref holds before the call


def unit_id(unit):
    """The id FUN_00451f50 reads back for a scripted unit."""
    return 0x400 + (unit - UNIT_AREA) // 0x100


class CaseFailure(Exception):
    pass


def model(records, scripts, mutation=None, end=0, start=FILLER_REF):
    """(result, answer_word, cursor_word, log) for one case; end is the caller's end word
    and start the cursor word the caller planted.

    records[i] is the byte size of step i; scripts[i] is the scripted
    (header_word, limit, unit, insert_result, item_flags, runeword_row) of
    step i. The limit of the whole batch is scripts[0][1], the word
    saved_item_header leaves in the reader struct during the first step.
    A None answer word or cursor word means the failure path left it alone.
    """
    log = []
    answer_word = 0            # the prologue zeroes the caller's answer word
    cursor_word = None
    cursor = start
    answer = 0
    steps = []                 # the records read, in order

    def read(index, first):
        """One step: the header, then the unit. Returns the unit or None.

        Only the first step looks at the header's answer; the loop calls it
        without testing the result, so a -1 there changes nothing.
        """
        log.append(("header", cursor, (end - cursor) & 0xFFFFFFFF))
        if first and script(index)[0] == -1 and mutation != "header_minus1_ignored":
            return False
        unit = script(index)[2]
        log.append(("from_record", cursor, (end - cursor) & 0xFFFFFFFF))
        if unit is None:
            return None
        steps.append(index)
        return unit

    def script(index):
        return scripts[index] if index < len(scripts) else (-1, 0, None, 0, 0, 0)

    def size_of(index):
        return records[index] if index < len(records) else 0

    def fail():
        result = 1 if mutation == "failure_not_reported" else 0
        word = 0 if mutation == "failure_clears_cursor" else cursor_word
        return (result, answer_word, word, log)

    limit = script(0)[1]
    if mutation == "zero_limit_takes_one":
        limit = max(limit, 1)

    # the first step: no mode change and no insert, whatever the limit says
    unit = read(0, True)
    if unit is False:
        return fail()
    if unit is None:
        return fail()
    answer = unit
    cursor += 0 if mutation == "cursor_not_advanced" else size_of(0)
    log.append(("stub", answer))

    # the later steps: mode 4, then the socket-insert and runeword path.
    # The later steps are entered only when the limit is positive (JG at
    # 0056ad62); inside, a record is read before the counter is looked at, so a
    # limit of 1 still reads one. A header that answers -1 ends the batch
    # without freeing, and a null unit frees the answer.
    count = 0
    while limit > 0:
        index = len(steps)
        unit = read(index, False)
        if unit is False:
            return fail()
        if unit is None:
            if mutation != "free_skipped":
                log.append(("free", answer))
            return fail()
        cursor += 0 if mutation == "cursor_not_advanced" else size_of(index)
        log.append(("stub", unit))
        log.append(("set_mode", unit, MODE_BATCH))
        log.append(("unit_id", answer))
        log.append(("insert", script(index)[3], unit_id(answer), unit_id(unit)))
        if script(index)[3] == 0:
            if mutation != "free_skipped":
                log.append(("free", answer))
            return fail()
        count += 1
        if count >= limit - (1 if mutation == "limit_off_by_one" else 0):
            break

    answer_word = answer
    if mutation == "stored_unit_dropped":
        answer_word = 0

    # the tail: the runeword check on the answer
    log.append(("item_flags", answer))
    if mutation != "runeword_check_skipped" and script(0)[4] & FLAG_RUNEWORD:
        log.append(("runeword", answer))
        if script(0)[5] == 0:
            log.append(("put_back", answer))
            if mutation != "put_back_flag_ignored":
                answer_word = 0
    if mutation == "cursor_not_stored":
        cursor_word = None
    else:
        cursor_word = cursor
    return (1, answer_word, cursor_word, log)


def random_case(rng):
    """(records, scripts): a random run of one to four steps."""
    steps = rng.randint(1, 4)
    records = [rng.choice((1, 2, 3, 5, 8)) for _ in range(steps)]
    scripts = []
    for index in range(steps):
        header_word = -1 if rng.random() < 0.15 else 0
        unit = None if rng.random() < 0.15 else UNIT_AREA + 0x100 * index
        insert_result = rng.choice((0, 1, 1, 1))
        flags = rng.choice((0, FLAG_RUNEWORD, FLAG_RUNEWORD, 0x80000))
        row = rng.choice((0, 0, 0x6E0000))
        scripts.append((header_word, 0, unit, insert_result, flags, row))
    scripts[0] = (scripts[0][0], rng.choice((0, 0, 1, 2, 3)), *scripts[0][2:])
    return records, scripts


def fixed_cases():
    """(records, scripts): the edges the disassembly's branches turn on."""
    u = lambda i: UNIT_AREA + 0x100 * i
    good = lambda i, limit=0: (0, limit, u(i), 1, 0, 0)
    return [
        ([], [(-1, 0, None, 0, 0, 0)]),                        # the first header answers -1
        ([3], [good(0)]),                                      # limit 0: the later steps are skipped
        ([3], [(0, 1, u(0), 1, 0, 0)]),                        # limit 1, the second record missing
        ([3], [(0, 0, u(0), 1, FLAG_RUNEWORD, 0x6E0000)]),     # a runeword answer with a row
        ([3], [(0, 0, u(0), 1, FLAG_RUNEWORD, 0)]),            # flagged, no row: put back
        ([3], [(0, 0, None, 1, 0, 0)]),                        # a null item on the first step
        ([3, 3], [good(0, 1), good(1)]),                       # two steps, both good
        ([3, 3], [good(0, 1), (-1, 0, u(1), 1, 0, 0)]),        # a -1 header later changes nothing
        ([3, 3], [good(0, 1), (0, 0, None, 1, 0, 0)]),         # a null item later: the answer freed
        ([3, 3], [good(0, 1), (0, 0, u(1), 0, 0, 0)]),         # the insert fails: the answer freed
        ([3, 3, 3], [good(0, 2), good(1), good(2)]),           # a batch that fills its limit
        ([3, 3], [(0, 0, u(0), 1, FLAG_RUNEWORD, 0), good(1)]),   # the tail reads the answer
        ([3, 3], [good(0, 1), (0, 0, u(1), 1, FLAG_RUNEWORD, 0)]),   # a later step's flag ignored
    ]


class Rig:
    """Runs FUN_0056ace0 on game.exe with its callees hooked and logged."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.scripts = []
        self.records = []
        self.cursor = 0
        self.step = 0
        machine = self.machine
        machine.alloc(UNIT_AREA)                 # the scripted units live here
        machine.hook(HEADER, self.on_header, 5)
        machine.hook(FROM_RECORD, self.on_from_record, 6)
        machine.hook(STUB, self.on_stub, 0)
        machine.hook(SET_MODE, self.on_set_mode, 2)
        machine.hook(UNIT_ID, self.on_unit_id, 0)
        machine.hook(INSERT, self.on_insert, 7)
        machine.hook(ITEM_FLAGS, self.on_item_flags, 1)
        machine.hook(RUNEWORD, self.on_runeword, 1)
        machine.hook(PUT_BACK, self.on_put_back, 1)
        machine.hook(FREE_UNIT, self.on_free, 0)

    def script(self, index):
        """The script of step index, or an exhausted one: a -1 header and no unit."""
        return self.scripts[index] if index < len(self.scripts) else (-1, 0, None, 0, 0, 0)

    def on_header(self, machine):
        """saved_item_header: the scripted header word at +0 and the limit at +0x14."""
        reader = machine.arg(3)
        index = self.step
        self.step += 1
        script = self.script(index)
        machine.w32(reader, script[0] & 0xFFFFFFFF)
        machine.w32(reader + 0x14, script[1] & 0xFFFFFFFF)
        self.log.append(("header", machine.arg(0), machine.arg(1)))
        return 1

    def on_stub(self, machine):
        """stub_564cb0: a bare RET over the unit in ECX."""
        unit = machine.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("stub", self.ids.get(unit, unit)))
        # the caller adds the record's byte count to the cursor after this call
        self.cursor += self.size(self.step - 1)
        return 0

    def on_from_record(self, machine):
        """item_from_record: the scripted unit, its byte count through the out word."""
        index = self.step - 1
        script = self.script(index)
        machine.w32(machine.arg(4), self.size(index))
        self.log.append(("from_record", machine.arg(0), machine.arg(1)))
        return self.cells.get(script[2], script[2] or 0)

    def size(self, index):
        return self.records[index] if index < self.records.__len__() else 0

    def on_set_mode(self, machine):
        unit = machine.arg(0)
        self.log.append(("set_mode", self.ids.get(unit, unit), machine.arg(1)))
        return 1

    def on_unit_id(self, machine):
        """FUN_00451f50: EAX the answer's id, read from its +0xc; ECX the unit."""
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("unit_id", self.ids.get(ecx, ecx)))
        return machine.r32(ecx + 0xC) if ecx else 0xFFFFFFFF

    def on_insert(self, machine):
        """FUN_00562660: the scripted result; the two ids it is handed are logged."""
        result = self.script(self.step - 1)[3]
        answer = machine.arg(1)
        unit = machine.arg(0)
        self.log.append(("insert", result, answer, unit))
        return result

    def on_item_flags(self, machine):
        self.log.append(("item_flags", self.ids.get(machine.arg(0), machine.arg(0))))
        return self.script(0)[4]

    def on_runeword(self, machine):
        self.log.append(("runeword", self.ids.get(machine.arg(0), machine.arg(0))))
        return self.script(0)[5]

    def on_put_back(self, machine):
        self.log.append(("put_back", self.ids.get(machine.arg(0), machine.arg(0))))
        return 0

    def on_free(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("free", self.ids.get(unit, unit)))
        return 0

    def run(self, records, scripts):
        machine = self.machine
        self.log = []
        self.scripts = scripts
        self.records = records
        self.cursor = FILLER_REF
        self.step = 0
        # the scripted units have to be readable: the function loads [unit + 0xc]
        self.cells = {}
        self.ids = {}
        for script in scripts:
            if script[2] is not None and script[2] not in self.cells:
                cell = machine.alloc(0x200)
                machine.w32(cell + 0xC, unit_id(script[2]))
                self.cells[script[2]] = cell
                self.ids[cell] = script[2]
        answer_cell = machine.alloc(4)
        machine.w32(answer_cell, FILLER_OUT)
        cursor_cell = machine.alloc(4)
        machine.w32(cursor_cell, FILLER_REF)
        end_cell = machine.alloc(4)
        machine.w32(end_cell, UNIT_AREA + 0x1000)
        self.end_cell = end_cell
        # param4 is the client record: the function reads its +0xc for the unit id
        record = machine.alloc(0x40)
        result = machine.call(FUNC, answer_cell, cursor_cell, end_cell, record,
                              ecx=0x1234, edx=0x5678, limit=2_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty")
        # the caller's answer word holds a unit pointer, so map it back to the id
        stored = machine.r32(answer_cell)
        return (result, self.ids.get(stored, stored), machine.r32(cursor_cell), list(self.log))


def verify(rig, records, scripts, mutation=None):
    """Runs one case on game.exe and compares it with the model."""
    result, answer, cursor, log = rig.run(records, scripts)
    want_result, want_answer, want_cursor, want_log = model(records, scripts, mutation,
                                                           end=rig.end_cell)
    if result != want_result:
        return f"result {result} want {want_result}"
    if want_answer is None:
        want_answer = FILLER_OUT
    if want_cursor is None:
        want_cursor = FILLER_REF   # the failure paths leave the caller's cursor word alone
    if answer != want_answer or cursor != want_cursor:
        return (f"caller words ({answer:#x}, {cursor:#x}) "
                f"want ({want_answer:#x}, {want_cursor:#x})")
    if log != want_log:
        # strict=False: a shorter log is the length report below.
        for index, (got, want) in enumerate(zip(log, want_log, strict=False)):
            if got != want:
                return f"call {index}: {got} want {want}"
        return f"call log length {len(log)} want {len(want_log)}"
    return None


MUTATIONS = [
    "cursor_not_advanced",       # the cursor stays on the first record
    "limit_off_by_one",          # the batch stops one step early
    "stored_unit_dropped",       # the answer is not stored through the caller's word
    "cursor_not_stored",         # the cursor ref is left alone on success
    "failure_not_reported",      # a failed later step still answers 1
    "free_skipped",              # the answer is not freed when a later step fails
    "header_minus1_ignored",     # the reader's -1 does not end the batch
    "runeword_check_skipped",    # the tail never looks for a Runes.txt row
    "put_back_flag_ignored",     # a flagged answer without a row is kept
    "zero_limit_takes_one",      # a limit of 0 still reads one record
    "failure_clears_cursor",     # the failure path stores 0 over the caller's cursor word
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))

    cases = list(fixed_cases())
    rng = random.Random(args.seed)
    for _ in range(max(args.count, len(cases))):
        cases.append(random_case(rng))

    for number, (records, scripts) in enumerate(cases):
        difference = verify(rig, records, scripts)
        if difference:
            raise SystemExit(f"FAIL case {number}: records={records}: {difference}")
    print(f"ok: {len(cases)} calls of FUN_{FUNC:08x}")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for records, scripts in cases:
                caught = verify(rig, records, scripts, mutation)
                if caught:
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()