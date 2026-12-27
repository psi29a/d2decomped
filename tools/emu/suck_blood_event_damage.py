# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0057e270 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python suck_blood_event_damage.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0057e270

`suck_blood_event_damage` (the gap map's 118 bytes at 0x57e270, last
instruction the RET 0x10 at 0x57e2e3; fastcall with EDX the casting unit and
four stack words):

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI          ; save the callee-saved registers
    MOV ESI,[EBP+0xc] ; TEST ESI,ESI           ; the skill id, signed
    PUSH EDI ; MOV EDI,EDX                     ; the unit
    JL done                                    ; id < 0: nothing happens
    MOV ECX,[0x744304]                         ; the skills data tables
    CMP ESI,[ECX+0xba0] ; JGE done             ; id >= the skill count: nothing
    MOV EAX,ESI ; IMUL EAX,EAX,0x23c           ; row = base + id * 0x23c
    ADD EAX,[ECX+0xb98] ; JZ done              ; a null row: nothing happens
    PUSH EBX                                   ; (a register save on this path,
    MOV EBX,[EBP+0x10]                         ;  not an argument: the callees'
    PUSH 0x0 ; PUSH EBX ; PUSH ESI ; PUSH EDI  ;  RETs pop exactly their words)
    CALL 0x647bc0                              ; FUN_00647bc0(unit, id, level, 0),
                                               ; ECX the tables: the minimum
    PUSH 0x0 ; PUSH EBX ; PUSH ESI ; PUSH EDI
    MOV [EBP+0xc],EAX                          ; keep the minimum over the id slot
    CALL 0x647d00                              ; the same shape: the maximum
    PUSH 0x80 ; PUSH 0x0 ; PUSH 0x0 ; PUSH EAX ; MOV EAX,[EBP+0xc] ; PUSH EAX
    PUSH 0x0 ; XOR EDX,EDX ; MOV ECX,EDI
    CALL 0x57b420                              ; FUN_0057b420(unit, 0; stack
                                               ; (0, min, max, 0, 0, 0x80)): the
                                               ; physical-damage roll
    MOV EDX,[EBP+0x14] ; PUSH EBX ; PUSH ESI
    MOV ECX,EDI ; MOV [EDX+8],EAX              ; the record's +8 gets the roll
    CALL 0x56e0c0                              ; FUN_0056e0c0(unit, record; stack
                                               ; (id, level)): the event damage
 done: POP EDI ; POP ESI ; POP EBP ; RET 0x10  ; (POP EBX at 0x57e2df restores
                                               ; the save above on this path)

The first stack word [EBP+8] is dead - never read. The incoming ECX (the game,
at the one call site) is overwritten at 0x57e27e before anything reads it. So
the whole function is: a guard on the skill id (signed, inside
`[tables+0xba0)`, row `[tables+0xb98] + id*0x23c` non-null - the same table
check FUN_00647bc0 and FUN_00647d00 repeat internally), then min/max through
those two, a physical roll through FUN_0057b420 (combat.md "Damage"; its 0x80
last argument selects something not traced), the roll stored at the damage
record's +8 and the event portion through FUN_0056e0c0 (already ported,
collision.md). collision.md batch 29 names it the "suck blood" skill's event
damage; its one caller is the call at 0x5d1620 in FUN_005d1570
(SKILLEMONST_SrvStFn60_SuckBlood in the db, XrefsTo on 2026-12-24), which
runs the same table guard before it.

The oracle hooks all four callees (nstack 4 / 4 / 6 / 2, their RET sizes read
from game.exe: 0x647bed/0x647cf5 RET 0x10, 0x647d2d RET 0x10, 0x57b62b RET
0x18, 0x56e0fa and 0x56e15f RET 8); each logs its name, ECX, EDX and stack
words and answers a scripted value. The unit and the damage record are
pre-filled canaries, so the observables - the call log, the record's bytes
and the unit's bytes - cover the guard, the argument packing, the store at
+8 and nothing else writing. Every mutant is caught by a fixed case, so
`--count 1` proves the same as the full run. The mutants: guard_zero_dropped,
guard_count_le, null_row_check_dropped, deadarg_used_as_skill,
level_and_skill_swapped, last_arg_one, min_max_swapped, roll_flag_zero,
store_offset_wrong, store_min_not_roll, event_dropped, event_args_swapped.

Re-check: Ghidra headless `Disasm 0x57e270 0x57e2f0`, `XrefsTo 0x57e270`,
and `Disasm 0x5d1570 0x5d1680` for the call site.

`d2d` has no port of this yet (0 porté); FUN_0056e0c0 is ported separately.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x57E270                  # suck_blood_event_damage
MIN_CALLEE = 0x647BC0            # FUN_00647bc0, the physical minimum
MAX_CALLEE = 0x647D00            # FUN_00647d00, the maximum
ROLL_CALLEE = 0x57B420           # FUN_0057b420, the physical roll
EVENT_CALLEE = 0x56E0C0          # FUN_0056e0c0, the event damage
TABLES_GLOBAL = 0x744304         # [here] = the skills data tables
SKILL_ROW = 0x23C
UNIT_SIZE = 0x40
RECORD_SIZE = 16
GAME_SENTINEL = 0x2A2A2A2A       # the incoming ECX is overwritten unread
CALL_LIMIT = 10000

MUTATIONS = ("guard_zero_dropped", "guard_count_le", "null_row_check_dropped",
             "deadarg_used_as_skill", "level_and_skill_swapped", "last_arg_one",
             "min_max_swapped", "roll_flag_zero", "store_offset_wrong",
             "store_min_not_roll", "event_dropped", "event_args_swapped")

OBSERVABLES = ("calls", "record", "unit")


def pattern(size, seed):
    """A canary fill whose every byte differs from its neighbours'."""
    return bytes([(seed + 7 * index) & 0xFF for index in range(size)])


class Rig:
    """One emulator; each case installs a synthetic skills table and canary
    buffers, calls the wrapper once and logs what its four callees were handed.
    setup writes the buffer addresses back into the case (case["_unit"],
    case["_record"], case["_tables"]) so the model can predict pointer values."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.scripted = {}
        m = self.machine
        m.hook(MIN_CALLEE, self.on_min, 4)
        m.hook(MAX_CALLEE, self.on_max, 4)
        m.hook(ROLL_CALLEE, self.on_roll, 6)
        m.hook(EVENT_CALLEE, self.on_event, 2)

    def log(self, name, args):
        self.calls.append((name,) + tuple(arg & 0xFFFFFFFF for arg in args))

    def on_min(self, c):
        """FUN_00647bc0: ECX the tables, EDX the unit; answers the scripted min."""
        self.log("min", (c.mu.reg_read(UC_X86_REG_ECX),
                         c.mu.reg_read(UC_X86_REG_EDX),
                         c.arg(0), c.arg(1), c.arg(2), c.arg(3)))
        return self.scripted["min"]

    def on_max(self, c):
        """FUN_00647d00: the same shape; answers the scripted maximum."""
        self.log("max", (c.mu.reg_read(UC_X86_REG_ECX),
                         c.mu.reg_read(UC_X86_REG_EDX),
                         c.arg(0), c.arg(1), c.arg(2), c.arg(3)))
        return self.scripted["max"]

    def on_roll(self, c):
        """FUN_0057b420: ECX the unit, EDX 0; answers the scripted roll."""
        self.log("roll", (c.mu.reg_read(UC_X86_REG_ECX),
                          c.mu.reg_read(UC_X86_REG_EDX),
                          *[c.arg(index) for index in range(6)]))
        return self.scripted["roll"]

    def on_event(self, c):
        """FUN_0056e0c0: ECX the unit, EDX the record; its answer is unused."""
        self.log("event", (c.mu.reg_read(UC_X86_REG_ECX),
                           c.mu.reg_read(UC_X86_REG_EDX), c.arg(0), c.arg(1)))
        return 0

    def setup(self, case):
        m = self.machine
        self.calls = []
        tables = m.alloc(0xC00)
        rows = case.get("skill_count", 0)
        base = 0 if case.get("null_rows") else m.alloc(SKILL_ROW * max(rows, 1))
        m.w32(TABLES_GLOBAL, tables)
        m.w32(tables + 0xB98, base)
        m.w32(tables + 0xBA0, rows)
        unit = m.alloc(UNIT_SIZE)
        record = m.alloc(RECORD_SIZE)
        m.mu.mem_write(unit, pattern(UNIT_SIZE, case.get("ufill", 0x5C)))
        m.mu.mem_write(record, pattern(RECORD_SIZE, case.get("recfill", 0xA3)))
        self.scripted = {name: case[name] & 0xFFFFFFFF for name in ("min", "max", "roll")}
        self.unit = unit
        self.record = record
        case["_unit"] = unit
        case["_record"] = record
        case["_tables"] = tables
        return (case["dead"], case["skill"], case["level"], record)

    def run(self, dead, skill, level, record):
        m = self.machine
        answer = m.call(FUNC, dead, skill, level, record,
                        ecx=GAME_SENTINEL, edx=self.unit, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self):
        m = self.machine
        return {"calls": list(self.calls),
                "record": bytes(m.read(self.record, RECORD_SIZE)),
                "unit": bytes(m.read(self.unit, UNIT_SIZE))}


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    unit = case["_unit"]
    record = case["_record"]
    tables = case["_tables"]
    dead = case["dead"] & 0xFFFFFFFF
    skill = case["skill"] & 0xFFFFFFFF
    level = case["level"] & 0xFFFFFFFF
    signed_skill = skill - 0x100000000 if skill >= 0x80000000 else skill
    count = case.get("skill_count", 0)

    guard_skill = dead if mutation == "deadarg_used_as_skill" else signed_skill
    within = 0 <= guard_skill < count + (1 if mutation == "guard_count_le" else 0)
    if mutation == "guard_zero_dropped":
        within = guard_skill < count + (1 if mutation == "guard_count_le" else 0)
    # the guard tests the computed row pointer, base + id*0x23c: with a null
    # base only id 0 gives a null row
    row_null = case.get("null_rows") and guard_skill == 0 \
        and mutation != "null_row_check_dropped"
    record_image = pattern(RECORD_SIZE, case.get("recfill", 0xA3))
    unit_image = pattern(UNIT_SIZE, case.get("ufill", 0x5C))
    if not within or row_null:                    # the guard path calls nothing
        return {"calls": [], "record": record_image, "unit": unit_image}

    minimum = case["min"] & 0xFFFFFFFF
    maximum = case["max"] & 0xFFFFFFFF
    roll = case["roll"] & 0xFFFFFFFF
    call_skill = signed_skill
    call_level = level
    if mutation == "level_and_skill_swapped":
        call_skill, call_level = level, signed_skill
    last = 1 if mutation == "last_arg_one" else 0
    mask = lambda value: value & 0xFFFFFFFF       # the log masks every word
    calls = [("min", tables, unit, unit, mask(call_skill), mask(call_level), last),
             ("max", tables, unit, unit, mask(call_skill), mask(call_level), last)]
    low, high = (maximum, minimum) if mutation == "min_max_swapped" \
        else (minimum, maximum)
    flag = 0 if mutation == "roll_flag_zero" else 0x80
    calls.append(("roll", unit, 0, 0, low, high, 0, 0, flag))
    offset = 4 if mutation == "store_offset_wrong" else 8
    value = minimum if mutation == "store_min_not_roll" else roll
    image = bytearray(record_image)
    image[offset:offset + 4] = value.to_bytes(4, "little")
    event_skill, event_level = (call_level, call_skill) \
        if mutation == "event_args_swapped" else (call_skill, call_level)
    if mutation != "event_dropped":
        calls.append(("event", unit, record, mask(event_skill), mask(event_level)))
    return {"calls": calls, "record": bytes(image), "unit": unit_image}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = []
    cases.append({"skill_count": 3, "skill": 1, "level": 5,               # a normal walk:
                  "dead": 0xDEADBEEF, "min": 7, "max": 15, "roll": 11})   # every value differs
    cases.append({"skill_count": 3, "skill": -1, "level": 2,              # a negative id: the
                  "dead": 9, "min": 4, "max": 9, "roll": 6})              # guard rejects it
    cases.append({"skill_count": 3, "skill": 3, "level": 0,               # an id at the count:
                  "dead": 0, "min": 1, "max": 2, "roll": 2})              # rejected too
    cases.append({"skill_count": 3, "null_rows": True, "skill": 0,        # a null row table:
                  "level": 7, "dead": 3, "min": 8, "max": 8, "roll": 8})  # the id is inside but
    #                                                          the row is null
    cases.append({"skill_count": 1, "skill": 0, "level": -1,              # a negative level and
                  "dead": 0, "min": -5, "max": 2147483647,                # extremes pass through;
                  "roll": 0})                                             # roll 0 overwrites +8
    cases.append({"skill_count": 2, "skill": 1, "level": 100,             # the last valid id with
                  "dead": 0x1000000, "min": 0, "max": 0,                  # equal bounds and a roll
                  "roll": 4294967295})                                    # of -1
    cases.append({"skill_count": 3, "null_rows": True, "skill": 1,        # the null check tests
                  "level": 3, "dead": 0, "min": 5, "max": 6,              # the computed row: with a
                  "roll": 5})                                             # null base only id 0 hits it
    return cases


def random_case(rng):
    """A random id, level and scripted callee answers."""
    case = {"skill_count": rng.randrange(0, 5)}
    if rng.random() < 0.12:
        case["null_rows"] = True
    case["skill"] = rng.randrange(-2, case.get("skill_count", 0) + 2)
    case["level"] = rng.choice((rng.randrange(-8, 60),
                                rng.randrange(-2147483648, 2147483648)))
    case["dead"] = rng.randrange(0, 4294967296)
    choices = (rng.randrange(-5, 40), rng.randrange(-2147483648, 2147483648))
    for name in ("min", "max", "roll"):
        case[name] = rng.choice(choices)
    if rng.random() < 0.2:
        case["recfill"] = rng.randrange(0, 256)
    return case


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            dead, skill, level, record = rig.setup(case)
            rig.run(dead, skill, level, record)     # its EAX has no reader: the one
            got = rig.observe()                     # caller overwrites it at 0x5d1632
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} suck_blood_event_damage")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()