# SPDX-License-Identifier: GPL-3.0-or-later
r"""classic_percent_split against game.exe (FUN_005c6870).

    cd tools/emu && .venv/bin/python classic_percent_split.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005c6870

FUN_005c6870 (`0x5c6870..0x5c6908`, one stack word the function pops with
`RET 4`) scales a value through a unit it looks up itself: the value is the
stack word and EDX carries a unit, or is null to skip the whole thing. Three
call sites apply it to potion/stat amounts — d2d_rules_potion_rate (the pSpell 3
handler, combat.md:194-201 "classic only"), item_stat_state_apply at 0x5be8e4
and FUN_005beac0 (the pSpell 5 rejuvenation handler) — each after a
FUN_0044be50 type read answers zero (item-stat-state.md:63-67). The machine
asks FUN_00574ec0 for the first unit of list row 3 with flag 0, the caller's ECX
and EDX passing through untouched; without an answer it returns the value. With
one, the unit must have its first word equal to 1 and its +0x4 word equal to 290
or the value still passes through. Past both gates:

- a zero value asks d2d_unit_max_life (FUN_00625d10) for the unit's maximum and
  writes that answer straight onto stat 6 through FUN_00627260, then answers 0;
- otherwise monstats_row(290) (FUN_00451f80) supplies a monster record whose
  +0x170 word is read: negative leaves the value alone, and a non-negative one
  indexes row_23c_field_348 (FUN_004f4110), whose dword multiplies the value
  through IMUL. The product goes through a /100 magic (0x51eb851f, double shift
  by 32 then 5) plus one extra unit whenever the quotient lands negative, and
  heal_unit_life (FUN_005c5f10) takes that as an amount with the unit in EBX.
  The value minus what the healing fitted comes back; ECX keeps the undivided
  product into the call.

## Oracle

Six hooks — FUN_00574ec0, FUN_00451f80, FUN_004f4110, FUN_005c5f10, FUN_00625d10
and FUN_00627260 — each answer from the case's script and log what it saw: the
pet lookup's passing registers (asserted to be the case's ECX/EDX), the record id
(asserted 290), the signed skill word, the healing amount before the division,
the corrected quotient, the maximum-life answer and the four packed stat words.
The model replays both gates' constants, the /100 magic with its negative-side
+1 and the subtraction, and predicts the event log, EAX, the three restored
callee-saved registers and ESP. Eleven fixed cases cover a null EDX, a zero pet
answer, each gate failing alone (type word 0, record 0x123), a zero value with
and without a passing gate pair, a null monster row, a negative skill word, the
percent arithmetic on negative products (the +1 correction) and a wrapped huge
product; random cases re-roll the gates, words and scripted answers. Eleven
planted defects — `null_edx_ignored`, `type_gate_dropped`,
`record_gate_wrong_constant`, `pet_zero_ignored`, `skill_sign_inverted`,
`div_correction_dropped`, `fit_not_subtracted`, `sub_fit_from_wrong`,
`zero_v_flag_one`, `stat_id_off_by_one` and `zero_v_gates_skipped` — diverge on
a fixed case, so each is caught at the default count and at `--count 1`. The
observables are the call log with its arguments, EAX, EBX/ESI/EDI sentinels and
ESP.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from emu import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                 UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C6870           # classic_percent_split: stack value, EDX unit; RET 4
PET_CALL = 0x574EC0       # first unit of list row (3 here), flag 0; RET 8
ROW_CALL = 0x451F80       # monstats_row(id in ECX); no stack args
FIELD_CALL = 0x4F4110     # skills-row field 348 reader (signed index in ECX)
HEAL_CALL = 0x5C5F10      # heal_unit_life(amount EAX, unit EBX)
MAXLIFE_CALL = 0x625D10   # d2d_unit_max_life(unit pushed); RET 4
STATSET_CALL = 0x627260   # packed stat write (unit, stat, value, flag); RET 0x10
PERCENT_MAGIC = 0x51EB851F  # the /100 multiplier of the scale arithmetic
CALL_LIMIT = 1_000_000
D_ECX = 0xC1DE5BEE        # the caller's ECX, passed through to the pet lookup
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
D_EBX = 0xB16BA57C
MASK32 = 0xFFFFFFFF


def wrap32(value):
    value &= MASK32
    return value - 0x100000000 if value & 0x80000000 else value


def as_s16(word):
    word &= 0xFFFF
    return word - 0x10000 if word & 0x8000 else word


def percent_of_hundred(num):
    """The machine's sequence: IMUL with the magic, double shift, +1 below zero."""
    q = (num * PERCENT_MAGIC >> 32) >> 5       # SAR of the high word, then SAR 5
    return wrap32(q + (1 if q < 0 else 0))     # SHR EAX,0x1f then ADD EAX,EDX


class Rig:
    """Runs FUN_005c6870 on game.exe with its six callees hooked; logs what each saw."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.case = None
        self.log = []
        m = self.machine
        for addr, fn, nstack in ((PET_CALL, self.h_pet, 2), (ROW_CALL, self.h_row, 0),
                                 (FIELD_CALL, self.h_field, 0), (HEAL_CALL, self.h_heal, 0),
                                 (MAXLIFE_CALL, self.h_maxlife, 1), (STATSET_CALL, self.h_statset, 4)):
            m.hook(addr, fn, nstack)

    def only(self, cond, what):
        if not cond:
            raise SystemExit(f"FUN_{FUNC:08x} case {self.case['label']}: {what}")

    def plan(self, case, number):
        """Plant the unit block and the monster row; the hooks read this same dict."""
        self.case = case
        case["label"] = number
        self.log = []
        m = self.machine
        if case.get("unit"):
            u = m.alloc(0x200)
            m.w32(u, case.get("type", 1))
            m.w32(u + 4, case.get("record", 290) & MASK32)
            case["_unit"] = u
            case["edx"] = u
        else:
            case["_unit"] = 0
            case["edx"] = 0
        if case.get("row"):
            r = m.alloc(0x1A8)
            m.mu.mem_write(r + 0x170, struct.pack("<H", as_s16(case.get("skillw", 0)) & 0xFFFF))
            case["_row"] = r
        else:
            case["_row"] = 0

    def h_pet(self, e):
        c, d = e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)
        self.only((c, d) == (D_ECX, self.case["edx"]), "pet lookup saw unexpected registers")
        self.only((e.arg(0), e.arg(1)) == (3, 0), "pet lookup row/flag")
        self.log.append(("pet", c, d))
        return 0 if self.case.get("pet_zero") else self.case["_unit"]

    def h_row(self, e):
        self.only(e.mu.reg_read(UC_X86_REG_ECX) == 290, "monster row id")
        self.log.append(("row", 290))
        return self.case["_row"]

    def h_field(self, e):
        self.log.append(("field", wrap32(e.mu.reg_read(UC_X86_REG_ECX))))
        return case_value(self, "field") & MASK32

    def h_heal(self, e):
        def r(reg):
            return wrap32(e.mu.reg_read(reg))
        self.log.append(("heal", r(UC_X86_REG_EAX), r(UC_X86_REG_ECX), wrap32(e.mu.reg_read(UC_X86_REG_EBX))))
        return case_value(self, "fit") & MASK32

    def h_maxlife(self, e):
        self.only(e.arg(0) == self.case["_unit"], "max-life unit")
        self.log.append(("maxlife", self.case["_unit"]))
        return case_value(self, "maxlife") & MASK32

    def h_statset(self, e):
        args = tuple(wrap32(e.arg(i)) for i in range(4))
        self.log.append(("statset",) + args)
        return 0


def case_value(rig, key):
    return rig.case.get(key, 0)


def model_call(case, mutation=None):
    """Replays the gates and the scale arithmetic; returns expected observables."""
    events = []
    v = wrap32(case["v"])
    if not case.get("unit") and mutation != "null_edx_ignored":
        return {"events": [], "eax": v}
    u = case["_unit"]
    events.append(("pet", D_ECX, case.get("edx", 0)))
    if case.get("pet_zero") and mutation != "pet_zero_ignored":
        return {"events": events, "eax": v}          # the lookup answered nothing
    type_word = case.get("type", 1) & MASK32
    record = case.get("record", 290) & MASK32
    type_ok = mutation == "type_gate_dropped" or type_word == 1
    wrong_record = 0x123 if mutation == "record_gate_wrong_constant" else 0x122
    rec_ok = record == wrong_record
    gates_ok = type_ok and rec_ok
    if v == 0 and (gates_ok or mutation == "zero_v_gates_skipped"):
        # the zero value refills through the maximum
        events.append(("maxlife", u))
        stat_id = 7 if mutation == "stat_id_off_by_one" else 6
        flag = 1 if mutation == "zero_v_flag_one" else 0
        events.append(("statset", u, stat_id, wrap32(case.get("maxlife", 0)), flag))
        return {"events": events, "eax": 0}
    if not gates_ok:
        return {"events": events, "eax": v}
    events.append(("row", 290))
    if not case.get("row"):
        return {"events": events, "eax": v}
    skillw = as_s16(case.get("skillw", 0))
    skip = skillw < 0 if mutation != "skill_sign_inverted" else skillw >= 0
    if skip:
        return {"events": events, "eax": v}
    field = case.get("field", 0) & MASK32
    events.append(("field", wrap32(skillw)))
    product = wrap32(wrap32(field) * v)         # IMUL EAX,ESI keeps the low word
    quotient = ((product * PERCENT_MAGIC >> 32) >> 5) if mutation == "div_correction_dropped" \
        else percent_of_hundred(product)
    fit = case.get("fit", 0) & MASK32
    events.append(("heal", quotient, product, u))
    eax = {"fit_not_subtracted": v, "sub_fit_from_wrong": wrap32(fit - v)}.get(mutation, wrap32(v - fit))
    return {"events": events, "eax": eax}


def random_case(rng):
    """Re-roll the gates and the scripted answers."""
    case = {}
    case["unit"] = rng.random() >= 0.15
    if case["unit"]:
        case["type"] = rng.choice([1, 1, 1, rng.randrange(0, 0x10000)])
        case["record"] = rng.choice([290, 290, 290, rng.randrange(0, MASK32)])
    case["v"] = rng.choice([rng.randrange(-0x200, 0x200), rng.randrange(-MASK32, MASK32),
                            rng.randrange(0, 4), rng.randrange(MASK32 - 0x10000, MASK32)])
    case["row"] = rng.random() < 0.85
    if case.get("unit") and case.get("record") == 290:
        case["skillw"] = rng.choice([rng.randrange(-6, 40), rng.randrange(0, 0x10000)])
        case["field"] = rng.randrange(-0x10000, 0x10000) if rng.random() < 0.7 \
            else rng.choice([rng.randrange(-MASK32, MASK32), rng.randrange(0, 0x40000000)])
    case["fit"] = rng.choice([rng.randrange(0, 512), rng.randrange(-64, 64), rng.randrange(0, MASK32)])
    case["maxlife"] = rng.randrange(0, MASK32)
    return case


def fixed_cases():
    """One case per regime; the mutants diverge on these."""
    scale = {"unit": True, "type": 1, "record": 290, "row": True,
             "skillw": 13, "field": -7, "fit": 40}
    return [
        # a null EDX: the value comes straight back (null_edx_ignored)
        {"v": 50, "unit": False},
        # the lookup answers nothing although gate-passing inputs are planted (pet_zero_ignored)
        {**scale, "v": -30, "pet_zero": True},
        # the type gate fails on its own (type_gate_dropped)
        {"v": 77, "unit": True, "type": 0, "record": 290, "row": True,
         "skillw": 13, "field": -7, "fit": 40},
        # the record gate fails on its own (record_gate_wrong_constant)
        {"v": -41, "unit": True, "type": 1, "record": 0x123, "row": True,
         "skillw": 13, "field": -7, "fit": 40},
        # a zero value through both gates: the max goes onto stat 6 (zero_v_flag_one,
        # stat_id_off_by_one)
        {"v": 0, "unit": True, "type": 1, "record": 290, "maxlife": 0x2345},
        # a high-bit maximum-life word keeps the recorder's signed view (wrap32)
        {"v": 0, "unit": True, "type": 1, "record": 290, "maxlife": 0x80000000},
        # a zero value with a failing record gate (zero_v_gates_skipped)
        {"v": 0, "unit": True, "type": 1, "record": 0x999, "maxlife": 0x111},
        # both gates pass but the monster row is null
        {"v": 5, "unit": True, "type": 1, "record": 290, "row": False},
        # a negative skill word leaves the value alone (skill_sign_inverted)
        {"v": 60, "unit": True, "type": 1, "record": 290, "row": True,
         "skillw": -5, "field": 33, "fit": 87},
        # the percent arithmetic on a negative product (div_correction_dropped)
        {"v": 100, **scale},
        # a positive product: fit_not_subtracted and sub_fit_from_wrong
        {"v": 250, "unit": True, "type": 1, "record": 290, "row": True,
         "skillw": 4, "field": 33, "fit": 87},
        # a huge negative value whose product wraps (baseline for the magic)
        {"v": 0x40000001, "unit": True, "type": 1, "record": 290, "row": True,
         "skillw": 9, "field": -1, "fit": 5},
    ]


MUTATIONS = [
    "null_edx_ignored",               # a null EDX still runs the lookup and beyond
    "type_gate_dropped",              # the first word of the unit is not checked
    "record_gate_wrong_constant",     # the record gate compares against 0x123
    "pet_zero_ignored",               # a zero pet answer passes as a unit anyway
    "skill_sign_inverted",            # negative skill words proceed, non-negative ones skip
    "div_correction_dropped",         # the /100 quotient loses its +1 below zero
    "fit_not_subtracted",             # the healing never leaves the value
    "sub_fit_from_wrong",             # fit minus value instead of value minus fit
    "zero_v_flag_one",                # the packed stat write carries flag 1
    "stat_id_off_by_one",             # the refill lands on stat 7 instead of 6
    "zero_v_gates_skipped",           # a zero value refills before the gates run
]


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    m.call(FUNC, case["v"], ecx=D_ECX, edx=case["edx"],
           regs={"esi": D_ESI, "edi": D_EDI, "ebx": D_EBX})
    if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.log),
        "eax": wrap32(m.mu.reg_read(UC_X86_REG_EAX)),
        "ebx": wrap32(m.mu.reg_read(UC_X86_REG_EBX)),
        "esi": wrap32(m.mu.reg_read(UC_X86_REG_ESI)),
        "edi": wrap32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": wrap32(m.mu.reg_read(UC_X86_REG_ESP)),
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case, number)                  # plant first: model and hooks share the dict
        want = model_call(case, mutation)
        result = run(rig, case)
        if result["events"] != want["events"]:
            return f"case {number}: log {result['events']!r}, expected {want['events']!r}"
        if result["eax"] != want["eax"]:
            return f"case {number}: EAX {result['eax']:#x}, expected {want['eax']:#x}"
        for name, sentinel in (("ebx", D_EBX), ("esi", D_ESI), ("edi", D_EDI)):
            if result[name] != wrap32(sentinel):
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        if result["esp"] != emu.STACK + emu.STACK_SIZE - 0x1000:
            return f"case {number}: ESP {result['esp']:#x}"
    return None


FIXED = fixed_cases()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()