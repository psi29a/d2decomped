# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004CCB50 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python missile_retarget_callback.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004CCB50

`missile_retarget_callback` (the gap map's 137 bytes at 0x4ccb50, last
instruction RET at 0x4ccbd8; EAX a record pointer, no stack words):

    PUSH ESI ; ESI := EAX
    ESI == 0 -> answer 1                                ; the null record
    s32([ESI+4]) < 0 -> answer 1                        ; the row/state word
    ECX := [0x744304]                                   ; the scripted table block
    s32(row) >= [ECX+0xb6c] -> answer 1                 ; the missile rows' count
    EAX := [ECX+0xb64] + row*0x1a4                      ; this missile's row entry
    EAX == 0 -> answer 1
    PUSH EBX ; EBX := [EAX+0x3c] ; PUSH ESI
    CALL FUN_0064a730                                   ; the target getter; ret 4,
    (result & 4) != 0 -> restore, answer 1              ;   hooked here
    PUSH EDI ; ECX := ESI ; CALL FUN_004639d0           ; the owner accessor; EDI :=
    EDI == 0 -> answer 1                                ;   its result (EDI+1 = 1)
    PUSH 0 ; PUSH -1 ; PUSH 3 ; PUSH EBX
    ECX := ESI ; CALL FUN_0045ae20                      ; first point word, bare RET;
                                                        ; the four words stay down
    PUSH EAX ; ECX := ESI ; CALL FUN_0045adf0           ; second point word, bare RET
    EDX := result
    ECX := EDI ; CALL FUN_004c5eb0                      ; missile_find_nearest_target:
                                                        ; owner in ECX, x in EDX and
                                                        ; the five words as its stack
                                                        ; args; ret 0x14 consumes them
    PUSH EAX ; CALL FUN_004cca00                        ; the path redirect, ret 4
    POP EDI ; POP EBX ; XOR EAX,EAX ; POP ESI ; RET     ; answers 0 only after this

missiles.md:1793 describes it as "a conditional callback: returns early for
invalid row/state, otherwise uses the missile's target to derive a point, runs
FUN_004c5eb0, and passes that result to 004cca00; return is 0 only after this
action", and skills.md:1752 ties it (with FUN_004ccbe0 and FUN_004cca00) to
the guided missiles' re-aim. The table `[0x744304]` points at is the one
blaze-state-missile-trigger.md describes: "count, row-base ... at +0xb6c /
+0xb64"; the row stride 0x1a4 and the +0x3c word are this function's own.
FUN_0064a730 is the target getter collision.md:4039 and missile-do-36.md:13
cite ("TargetX, srvdata +0x28"); FUN_004639d0 the owner accessor
client-missile-spawn-generic.md:33 names; FUN_004c5eb0 is
`missile_find_nearest_target` (names.tsv) with its documented fastcall shape.
Its one caller per XrefsTo on 2026-12-24 is FUN_004ccbe0 at 0x4ccc65.

Hook rationale: all six helpers are hooked - the target getter with one stack
word (its `ret 4`), the nearest-target search with five (its `ret 0x14`), the
path redirect with one, and the three bare-RET accessors with none - each
logging its arguments and answering a scripted word, so every branch of the
callback is steerable. The function itself writes no heap words, so the
observables are the ordered event log and the answer (1 on any early exit, 0
only after the full action). Fixed cases cover the null record, the negative
row, the count bound (both a plain over-count and a differing word at the
complement slot), the zero row entry, the target flag bit, the null owner and
the full action; random cases vary every planted word within those shapes.
Every mutant is caught by a fixed case, so `--count 1` proves the same as the
full run. The mutants: null_check_skipped, count_compare_unsigned,
count_slot_off8, flag_bit_is_8, owner_zero_continues, skip_point_call,
nearest_owner_wrong, nearest_call_skipped, redirect_arg_wrong,
success_returns_one.

Re-check: Ghidra headless `Disasm 0x4CCB50 0x4CCBDC`, `XrefsTo 0x4CCB50`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CCB50                  # missile_retarget_callback
TABLE_WORD = 0x744304            # the scripted table block pointer
ROW_COUNT_OFF = 0xB6C            # [table+0xb6c]: the rows' count
ROW_BASE_OFF = 0xB64             # [table+0xb64]: its base
COUNT_SLOT_ALT = 0xB68           # the complement slot a mutant would read
STRIDE = 0x1A4                   # the row entries' stride
ROW_WORD = 0x3C                  # the entry word handed to the getters
TARGET_GET = 0x64A730            # ret 4, one stack word
OWNER_GET = 0x4639D0             # bare RET
POINT_GET = 0x45AE20             # bare RET; four stack words stay down for it
COORD_GET = 0x45ADF0             # bare RET
NEAREST = 0x4C5EB0               # missile_find_nearest_target, ret 0x14
REDIRECT = 0x4CCA00              # the path redirect, ret 4
ARENA_SIZE = 0x1800              # table block, row entries and the record
CALL_LIMIT = 20000

MUTATIONS = ("null_check_skipped", "count_compare_unsigned", "count_slot_off8",
             "flag_bit_is_8", "owner_zero_continues", "skip_point_call",
             "nearest_owner_wrong", "nearest_call_skipped", "redirect_arg_wrong",
             "success_returns_one")

OBSERVABLES = ("events", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    words = dict(case["init"])

    def read(address):
        return words.get(address & MASK, 0) & MASK

    answers = case["answers"]
    arg = case["arg"] & MASK
    early = {"events": tuple(events), "ret": 1}

    if arg == 0 and mutation != "null_check_skipped":
        return early
    row = s32(read(arg + 4))
    if row < 0:
        return early

    table = case["table"] & MASK
    slot = COUNT_SLOT_ALT if mutation == "count_slot_off8" else ROW_COUNT_OFF
    count = read(table + slot)
    fits = (row & MASK) < (count & MASK)
    if mutation != "count_compare_unsigned":
        fits = s32(row) < s32(count)
    if not fits:
        return early

    entry = read(table + ROW_BASE_OFF) + row * STRIDE
    if entry == 0 and mutation != "count_slot_off8":
        return {"events": tuple(events), "ret": 1}
    entry &= MASK

    row_word = read(entry + ROW_WORD)
    events.append(("target_get", arg))
    target = answers["target"] & MASK
    if (target & (8 if mutation == "flag_bit_is_8" else 4)):
        return {"events": tuple(events), "ret": 1}

    owner = answers["owner"] & MASK
    events.append(("owner_get", arg))
    if owner == 0 and mutation != "owner_zero_continues":
        return {"events": tuple(events), "ret": 1}

    if mutation != "skip_point_call":
        events.append(("point_get", (row_word, 3, MASK, 0)))
    point = answers["point"] & MASK
    events.append(("coord_get", point))
    coord = answers["coord"] & MASK

    nearest_owner = arg if mutation == "nearest_owner_wrong" else owner
    if mutation != "nearest_call_skipped":
        events.append(("nearest_target", (nearest_owner, coord,
                                          (point, row_word, 3, MASK, 0))))
    nearest = answers["nearest"] & MASK

    redirect_arg = 0 if mutation == "redirect_arg_wrong" else nearest
    events.append(("path_redirect", (redirect_arg,)))
    return {"events": tuple(events),
            "ret": 1 if mutation == "success_returns_one" else 0}


def plan(base, arg_row, count, answers, rows_base=None, alt=0xE1E1_0000):
    """Plant one shape and return the case. The table block sits at base, its
    row entries at base+0xC00 and the record at base+0xB80; `arg_row` None
    makes the call with a null record, otherwise it is the signed word at the
    record's +4 and selects the entry."""
    table = base & MASK
    rows = (table + 0xC00) & MASK if rows_base is None else rows_base & MASK
    record = (table + 0xB80) & MASK
    words = {(table + ROW_COUNT_OFF) & MASK: count & MASK,
             (table + COUNT_SLOT_ALT) & MASK: alt & MASK,
             (table + ROW_BASE_OFF) & MASK: rows & MASK}
    if arg_row is not None:
        words[(record + 4) & MASK] = arg_row & MASK
        entry_word = (rows + arg_row * STRIDE + ROW_WORD) & MASK
        # a zero row base puts the entry on the null page, where the real code
        # stops before reading; only plant when the address exists
        if arg_row >= 0 and entry_word > 0x1000:
            words[entry_word] = 0x2A
    return {"arg": record if arg_row is not None else 0, "table": table,
            "init": words, "answers": dict(answers)}


FULL = {"target": 0x30, "owner": 0xC1DE_0000, "point": 0x66, "coord": 0x77,
        "nearest": 0x55AA}


def fixed_cases(base):
    """The covering configurations; see the module docstring. Every case shares
    the arena: setup() zeroes it and replants, so nothing leaks between cases."""
    return [
        plan(base, 1, 4, FULL),                          # the full action, ret 0
        plan(base, None, 4, FULL),                       # the null record
        plan(base, -3, 4, FULL),                         # a negative row word
        plan(base, 0, -5, FULL),                         # the count compares signed
        plan(base, 2, 1, FULL, alt=9),                   # the complement slot differs
        plan(base, 0, 4, {**FULL, "rows": 0}, rows_base=0),   # a zero row entry
        plan(base, 1, 4, {**FULL, "target": 4}),         # the target's flag bit
        plan(base, 1, 4, {**FULL, "target": 8}),         # another bit: proceeds
        plan(base, 1, 4, {**FULL, "owner": 0}),          # a null owner
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    answers = {"target": rng.getrandbits(32), "owner": rng.choice((0, rng.getrandbits(32))),
               "point": rng.getrandbits(32), "coord": rng.getrandbits(32),
               "nearest": rng.getrandbits(32)}
    arg_row = rng.choice((None, rng.randrange(-4, 8)))
    count = rng.randrange(-6, 10)
    rows_base = 0 if (arg_row == 0 or arg_row is None) else None
    return plan(base, arg_row, count, answers, rows_base=rows_base,
                alt=rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case zeroes the arena, plants its words and points
    [0x744304] at the table block. The six helpers are hooked with the stack
    counts their epilogues pop (1, 0, 0, 0, 5 and 1)."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(TARGET_GET, self.on_target_get, 1)
        machine.hook(OWNER_GET, self.on_owner_get, 0)
        machine.hook(POINT_GET, self.on_point_get, 0)
        machine.hook(COORD_GET, self.on_coord_get, 0)
        machine.hook(NEAREST, self.on_nearest, 5)
        machine.hook(REDIRECT, self.on_redirect, 1)
        self.base = machine.alloc(ARENA_SIZE) & MASK

    def on_target_get(self, c):
        """The target getter: log the record; answer the scripted word."""
        self.events.append(("target_get", c.arg(0) & MASK))
        return self.answers["target"] & MASK

    def on_owner_get(self, c):
        """The owner accessor: log the record it receives in ECX; answer 0 or
        the scripted owner."""
        self.events.append(("owner_get", c.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return self.answers["owner"] & MASK

    def on_point_get(self, c):
        """The first point getter: log its four words; answer the script."""
        self.events.append(("point_get", tuple(c.arg(i) & MASK for i in range(4))))
        return self.answers["point"] & MASK

    def on_coord_get(self, c):
        """The second point getter: log the word it receives; answer the script."""
        self.events.append(("coord_get", c.arg(0) & MASK))
        return self.answers["coord"] & MASK

    def on_nearest(self, c):
        """missile_find_nearest_target: log the owner and x registers and the
        five stack words; answer the script."""
        self.events.append(("nearest_target", (
            c.mu.reg_read(UC_X86_REG_ECX) & MASK,
            c.mu.reg_read(UC_X86_REG_EDX) & MASK,
            tuple(c.arg(i) & MASK for i in range(5)))))
        return self.answers["nearest"] & MASK

    def on_redirect(self, c):
        """The path redirect: log the word it receives; answer 0."""
        self.events.append(("path_redirect", (c.arg(0) & MASK,)))
        return 0

    def setup(self, case):
        machine = self.machine
        self.events = []
        self.answers = dict(case["answers"])
        for offset in range(0, ARENA_SIZE, 4):
            machine.w32(self.base + offset, 0)
        for address, value in case["init"].items():
            machine.w32(address, value)
        machine.w32(TABLE_WORD, case["table"])

    def run(self, case):
        """Call FUN_004CCB50 with the record in EAX and check it returns
        cleanly; its answer is 1 on an early exit and 0 after the action."""
        machine = self.machine
        eax = machine.call(FUNC, limit=CALL_LIMIT, regs={"eax": case["arg"]})
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ret": eax & MASK}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} missile_retarget_callback")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()