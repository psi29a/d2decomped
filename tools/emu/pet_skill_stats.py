# SPDX-License-Identifier: GPL-3.0-or-lated
r"""Verify FUN_005d6cf0 (pet_skill_stats) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_skill_stats.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005d6cf0

FUN_005d6cf0 is the stats step of do 49, the Shadow Warrior / Master summon
handler (skills.md:1915 "Do 49 (FUN_005d6e70 ...): the owner's level
(stat 12), skills (FUN_005d6cf0) and look"; pet-ai.md:353 names it as the
stats half of do 49). Its single caller is FUN_005d6e70, which tail-calls
it at 0x5d6f76 with four stack words: (unit, the Skills record row looked
up through DAT_00744304, the skill id, the skill level) — XrefsTo
0x5d6cf0 on 2026-12-19 lists that one call and no data reference.

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX
    CMP dword ptr [EBP+0x14],1 ; JLE end        ; level below 2: answer the incoming EAX
    MOV EAX,[EBP+0x10]                          ; the skill id, range-checked signed
    TEST EAX,EAX / JL no_row ; CMP [tables+0xba0] / JGE no_row
    IMUL EAX,EAX,0x23c ; ADD EAX,[tables+0xb98] ; row = base + id*572
    MOV EBX,[EAX+0x148] (or 0)                  ; the record's per-level param
    PUSH EDI ; PUSH ESI                          ; the saves double as the call slot
    CALL 0x625d10                                ; unit_max_life(incoming ESI): its max life
    MOV EDX,[EBP+0x14] ; ADD EDX,-1 ; IMUL EDX,EBX   ; (level-1)*param
    PUSH 0x64 ; MOV ECX,EAX(=life) ; CALL 0x483360  ; the percent product
    ADD ESI_result... EDI = life + product
    PUSH 0 / PUSH EDI / PUSH 7 / PUSH ESI ; CALL 0x627260   ; stat_set(unit, 7 maxhp, value, 0)
    PUSH 0 / PUSH EDI / PUSH 6 / PUSH ESI ; CALL 0x627260   ; stat_set(unit, 6 life, value, 0)
    TEST ESI,ESI: (A,B) = ([ESI],[ESI+0xc]) else (6,-1)
    PUSH B / PUSH A / PUSH [unit+0x1c] / PUSH 0 / PUSH 0 ; CALL 0x6251f0  ; a new stat list
    MOV EBX,EAX(list) ; JZ end                    ; no list: answer 0
    PUSH 1 / PUSH EBX / PUSH ESI ; CALL 0x626e10  ; attach(unit, list, 1)
    loop i=0..5: s16 word at rec+0x54+2i; 0 <= w < [tables+0xbd4]:
        CALL 0x646ca0 (unit=ESI, [rec+0x6c], id, level)  ; skill_calc_at
        CALL 0x627150 (list, w, result, 0)               ; stat_list_set
    loop j=0..4: same over rec+0x98+2j with the calc word [rec+0xa8]
    MOVZX EAX,word[rec+0xe4]                  ; the sumumod word
    TEST / JLE end (answer that zero-extended word) ; CMP AX,0x2b / JGE end
    MOV ECX,[EBP+8] ; MOVSX EDX,AX ; PUSH 1 ; PUSH EDX ; MOV EDX,ESI
    CALL 0x5a4850                             ; add_umod(unit, sumumod, unique)
    POP EDI ; POP EBX ; RET 0x10

Each helper is hooked here: unit_max_life answers a scripted life (its one
stack slot is the pushed ESI save, so the model pins the incoming ESI as its
argument), MulDiv's percent product and stat_list_set / stat_set record their
words, list_new hands back a scripted list or none, attach records the triple
and skill_calc_at answers a per-call value that pins iteration order. The
tail's sumumod word is granted through add_umod with flag 1 when 0 < w <
0x2b — monsters.md already describes this exact pair ("put on by FUN_005d6cf0
with FUN_005a4850(.., 1)"). Observables: EAX (the incoming word passes the
gate untouched, a refused list answers 0, an out-of-range sumumod answers its
own zero-extended word and a granted one the grant's result), the ordered log
and final ESP. --mutation-check plants one defect at a time in the model."""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

FUNC = 0x5D6CF0
MASK = 0xFFFFFFFF
LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
TABLES = 0x744304            # the data-tables pointer
T_ROWS = 0xB98               # row base, 0x23c bytes per row
T_IDCOUNT = 0xBA0            # the id space's count
T_STATCOUNT = 0xBD4          # the stat rows' count
STRIDE = 0x23C
PER_OFF = 0x148              # the row's per-level param
MAXLIFE = 0x625D10           # unit_max_life: one word, the pushed ESI save
MULDIV = 0x483360            # the percent product (a=100 on the stack)
STAT_SET = 0x627260          # stat_set(unit, id, value, flag): 4 words
LIST_NEW = 0x6251F0          # the stat-list maker: 5 words
ATTACH = 0x626E10            # attach(list owner, list, 1): 3 words
CALC = 0x646CA0              # skill_calc_at(unit, calc, id, level): 4 words
SET_LIST = 0x627150          # stat_list_set(list, id, value, flag): 4 words
UMOD = 0x5A4850              # add_umod(unit, mod, unique): 2 words + registers
PRESET = 0xDEADBEEF
ROWS = 300                   # above the largest id_count any case uses (256)


def wrap32(value):
    return value & MASK


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def s16(value):
    value &= 0xFFFF
    return value - 0x1_0000 if value >= 0x8000 else value


class Rig:
    """One machine with the eight helper hooks planted; each case primes
    the tables pointer, the fake row and the objects, then calls the entry."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.life = 0
        self.product = 0
        self.calcs = []
        self.list_out = 0
        self.umod_out = 0
        machine.hook(MAXLIFE, self.maxlife, 1)
        machine.hook(MULDIV, self.muldiv, 1)
        machine.hook(STAT_SET, self.stat_set, 4)
        machine.hook(LIST_NEW, self.list_new, 5)
        machine.hook(ATTACH, self.attach, 3)
        machine.hook(CALC, self.calc, 4)
        machine.hook(SET_LIST, self.set_list, 4)
        machine.hook(UMOD, self.umod, 2)

    def maxlife(self, e):
        self.log.append(("maxlife", e.arg(0)))
        return wrap32(self.life)

    def muldiv(self, e):
        self.log.append(("muldiv", e.arg(0), wrap32(e.mu.reg_read(UC_X86_REG_ECX)),
                         s32(wrap32(e.mu.reg_read(UC_X86_REG_EDX)))))
        return wrap32(self.product)

    def stat_set(self, e):
        self.log.append(("stat", tuple(wrap32(e.arg(i)) for i in range(4))))
        return 0

    def list_new(self, e):
        self.log.append(("listnew", tuple(wrap32(e.arg(i)) for i in range(5))))
        return wrap32(self.list_out)

    def attach(self, e):
        self.log.append(("attach", tuple(wrap32(e.arg(i)) for i in range(3))))
        return 0

    def calc(self, e):
        self.log.append(("calc", tuple(wrap32(e.arg(i)) for i in range(4))))
        index = len([entry for entry in self.log if entry[0] == "calc"]) - 1
        values = self.calcs
        return wrap32(values[index % len(values)] if values else 0)

    def set_list(self, e):
        self.log.append(("setlist", tuple(wrap32(e.arg(i)) for i in range(4))))
        return 0

    def umod(self, e):
        ecx = wrap32(e.mu.reg_read(UC_X86_REG_ECX))
        edx = wrap32(e.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("umod", ecx, s32(wrap32(e.arg(0))),
                         wrap32(e.arg(1)), edx))
        return wrap32(self.umod_out)


def scenario(machine, rig, case):
    """The tables pointer over a fake row table, the record and the objects."""
    tables = machine.alloc(0xC00)
    rows = machine.alloc(ROWS * STRIDE)
    for row in range(ROWS):
        machine.w32(rows + row * STRIDE + PER_OFF, case["per"])
    machine.w32(tables + T_ROWS, rows)
    machine.w32(tables + T_IDCOUNT, case["id_count"])
    machine.w32(tables + T_STATCOUNT, case["stat_count"])
    machine.w32(TABLES, tables)
    unit = machine.alloc(0x40)
    machine.mu.mem_write(unit, bytes(0x40))
    machine.w32(unit + 0x1C, case["owner"])
    rec = machine.alloc(0x100)
    machine.mu.mem_write(rec, (PRESET).to_bytes(4, "little") * 64)
    for offset, values in ((0x54, case["words1"]), (0x98, case["words2"])):
        for i, value in enumerate(values):
            machine.mu.mem_write(rec + offset + 2 * i,
                                 wrap32(value).to_bytes(4, "little"))
    machine.w32(rec + 0x6C, case["calc1"])
    machine.w32(rec + 0xA8, case["calc2"])
    machine.w32(rec + 0xE4, wrap32(case["sumumod"]))
    holder = 0
    if case["holder"]:
        holder = machine.alloc(0x20)
        machine.w32(holder, case["holder_a"])
        machine.w32(holder + 0xC, case["holder_b"])
    case.update({"unit": unit, "rec": rec, "holder_obj": holder})


def predict(case, mutation=None):
    """What the disassembly says the case answers; `mutation` plants one
    defect at the exact decision it bends."""
    level = s32(case["level"])
    log = []
    if level <= 1 and mutation != "gate_let_zero_through":
        return (wrap32(case["eax_in"]), log, None)

    skill_id = s32(case["skill_id"])
    per = 0
    in_range = (0 <= skill_id < case["id_count"])
    if in_range or mutation == "range_check_dropped":
        per = case["per"]                    # each row of the fake table holds this value
    product = wrap32((level - 1) * per)
    if mutation == "product_uses_level":
        product = wrap32(level * per)

    log.append(("maxlife", case["holder_obj"]))
    life = wrap32(case["life"])
    log.append(("muldiv", 0x64, life, s32(product)))
    delta = wrap32(life + (wrap32(case["product_out"]) if mutation != "delta_dropped"
                               else 0))
    value = delta
    ids = (7, 6)
    if mutation == "stat_ids_swapped":
        ids = (6, 7)
    for stat_id in ids:
        log.append(("stat", (case["holder_obj"], stat_id, value, 0)))

    holder_a, holder_b = (wrap32(case["holder_a"]), wrap32(case["holder_b"])) \
        if case["holder"] else (6, -1 & MASK)
    if mutation == "listnew_holder_pair_ignored":
        holder_a, holder_b = 6, -1 & MASK
    log.append(("listnew", (wrap32(case["owner"]), 0, 0, holder_a, holder_b)))
    if case["list_out"] == 0 and mutation != "list_zero_passes":
        return (0, log, None)

    list_obj = wrap32(case["list_out"])
    attach_flag = 0 if mutation == "attach_flag_zero" else 1
    log.append(("attach", (case["holder_obj"], list_obj, attach_flag)))

    bounds = case["stat_count"]
    for base_offset, calc_word, count in ((0x54, case["calc1"], 6),
                                          (0x98, case["calc2"], 5)):
        if mutation == "loop_six_is_five" and base_offset == 0x54:
            count = 5
        for i in range(count):
            word = s16(case["words1" if base_offset == 0x54 else "words2"][i])
            low_ok = word >= 0 or mutation == "range_lower_dropped"
            if not (low_ok and word < bounds):
                continue
            calc_level = skill_id if mutation == "calc_level_uses_id" else level
            log.append(("calc", (wrap32(case["holder_obj"]), wrap32(calc_word),
                                 wrap32(skill_id), wrap32(calc_level))))
            index = len([entry for entry in log if entry[0] == "calc"]) - 1
            calcs = case["calcs"]
            result = wrap32(calcs[index % len(calcs)] if calcs else 0)
            log.append(("setlist", (wrap32(list_obj), wrap32(word), result, 0)))

    sumumod = case["sumumod"] & 0xFFFF
    high = 0x2B if mutation != "umod_bound_moved" else 0x2A
    if s32(sumumod) > 0 and s32(sumumod) < high:
        log.append(("umod", wrap32(case["unit"]), s32(sumumod), 1,
                    case["holder_obj"]))
        return (wrap32(case["umod_out"]), log, None)
    if mutation == "eax_is_rec_on_tail":
        return (wrap32(case["rec"]), log, None)
    return (sumumod, log, None)


MUTATIONS = {
    "gate_let_zero_through": "the level gate lets a level of 0 through",
    "range_check_dropped": "an out-of-range skill id still reaches the row",
    "product_uses_level": "the product scales by the level, not level minus one",
    "delta_dropped": "the percent product drops out of the stat value",
    "stat_ids_swapped": "max life and life are set through the other ids",
    "listnew_holder_pair_ignored": "a holder is set but the default pair is used",
    "list_zero_passes": "a refused list maker still runs the chain",
    "attach_flag_zero": "the list attaches with flag 0 instead of 1",
    "loop_six_is_five": "the first stats loop runs five entries",
    "range_lower_dropped": "a negative stat word is not skipped",
    "calc_level_uses_id": "skill_calc_at gets the id where the level belongs",
    "umod_bound_moved": "the sumumod bound moves to 0x2a",
    "eax_is_rec_on_tail": "the tail answers the record pointer, not the word",
}


def bent_predict(name, case):
    return predict(case, name)


FIXED_CASES = [
    {"name": "level 1 gates everything",
     "level": 1, "eax_in": 0x1234ABCD, "skill_id": 0, "per": 0x10,
     "id_count": 0x100, "stat_count": 100, "owner": 0x700000,
     "holder": False, "life": 0, "product_out": 0, "calcs": [],
     "list_out": 0, "umod_out": 0, "sumumod": 5},
    {"name": "level 0 gates everything",
     "level": 0, "eax_in": 0x42424242, "skill_id": 3, "per": 8,
     "id_count": 16, "stat_count": 50, "owner": 0x700000,
     "holder": True, "holder_a": 0x11, "holder_b": 0x22, "life": 0,
     "product_out": 0, "calcs": [], "list_out": 0, "umod_out": 0, "sumumod": 9},
    {"name": "the whole chain at level 3",
     "level": 3, "eax_in": 0, "skill_id": 2, "per": 0x10, "id_count": 16,
     "stat_count": 100, "owner": 0x700001,
     "holder": True, "holder_a": 0xAAAA, "holder_b": 0x5555,
     "life": 400, "product_out": 32, "calcs": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
     "list_out": 0x710001, "umod_out": 0x1234, "sumumod": 5},
    {"name": "an out-of-range id leaves the param at zero",
     "level": 2, "eax_in": 0, "skill_id": 99, "per": 0x10, "id_count": 16,
     "stat_count": 100, "owner": 0x700002,
     "holder": True, "holder_a": 1, "holder_b": 2, "life": 100,
     "product_out": 0, "calcs": [5], "list_out": 0x710002, "umod_out": 7,
     "sumumod": 42},
    {"name": "a negative id leaves the param at zero",
     "level": 2, "eax_in": 0, "skill_id": -1, "per": 0x10, "id_count": 16,
     "stat_count": 100, "owner": 0x700003,
     "holder": True, "holder_a": 1, "holder_b": 2, "life": 100,
     "product_out": 0, "calcs": [6], "list_out": 0x710003, "umod_out": 8,
     "sumumod": 41},
    {"name": "no holder: the new list takes the default pair",
     "level": 2, "eax_in": 0, "skill_id": 0, "per": 4, "id_count": 16,
     "stat_count": 100, "owner": 0x700004,
     "holder": False, "life": 50, "product_out": 3, "calcs": [9],
     "list_out": 0x710004, "umod_out": 9, "sumumod": 4},
    {"name": "the list maker refuses",
     "level": 2, "eax_in": 0, "skill_id": 1, "per": 4, "id_count": 16,
     "stat_count": 100, "owner": 0x700005,
     "holder": True, "holder_a": 3, "holder_b": 4, "life": 60,
     "product_out": 2, "calcs": [9], "list_out": 0, "umod_out": 0, "sumumod": 7},
    {"name": "sumumod zero answers its own word",
     "level": 2, "eax_in": 0, "skill_id": 1, "per": 4, "id_count": 16,
     "stat_count": 100, "owner": 0x700006,
     "holder": True, "holder_a": 3, "holder_b": 4, "life": 60,
     "product_out": 2, "calcs": [9], "list_out": 0x710007, "umod_out": 0,
     "sumumod": 0},
    {"name": "sumumod at the bound answers its own word",
     "level": 2, "eax_in": 0, "skill_id": 1, "per": 4, "id_count": 16,
     "stat_count": 100, "owner": 0x700008,
     "holder": True, "holder_a": 3, "holder_b": 4, "life": 60,
     "product_out": 2, "calcs": [9], "list_out": 0x710009, "umod_out": 0,
     "sumumod": 0x2B},
    {"name": "out-of-range words skip their stats",
     "level": 2, "eax_in": 0, "skill_id": 1, "per": 4, "id_count": 16,
     "stat_count": 5, "owner": 0x70000A,
     "holder": True, "holder_a": 3, "holder_b": 4, "life": 60,
     "product_out": 2, "calcs": [1, 2, 3, 4, 5], "list_out": 0x71000A,
     "umod_out": 0, "sumumod": -3,
     "words1": [-1, 2, 3, 4, 5, 6], "words2": [7, 8, 9, 10, 11]},
    {"name": "negative stat words are skipped",
     "level": 2, "eax_in": 0, "skill_id": 1, "per": 4, "id_count": 16,
     "stat_count": 100, "owner": 0x70000B,
     "holder": True, "holder_a": 3, "holder_b": 4, "life": 60,
     "product_out": 2, "calcs": [1, 2, 3], "list_out": 0x71000B,
     "umod_out": 0, "sumumod": 0},
    {"name": "level 2, a negative param and the top sumumod",
     "level": 2, "eax_in": 0, "skill_id": 0, "per": 0xFFFF_FFF0,
     "id_count": 16, "stat_count": 100, "owner": 0x70000C,
     "holder": True, "holder_a": 3, "holder_b": 4, "life": 9,
     "product_out": 0x2000_0000, "calcs": [4], "list_out": 0x71000C,
     "umod_out": 0x999, "sumumod": 0x2A},
]

# the per-case record words and the calcs list the fixed cases share
WORDS6 = [1, 2, 3, 4, 5, 6]
WORDS5 = [7, 8, 9, 10, 11]


def fill_defaults(case):
    case.setdefault("words1", WORDS6)
    case.setdefault("words2", WORDS5)
    case.setdefault("calc1", 0x6C0000)
    case.setdefault("calc2", 0xA80000)


def make_case(rng):
    case = {
        "name": "random",
        "level": rng.choice([rng.randrange(-4, 8), rng.randrange(-(1 << 31), 1 << 31)]),
        "eax_in": rng.randrange(1 << 32),
        "skill_id": rng.choice([rng.randrange(-4, 80), rng.randrange(-(1 << 31), 1 << 31)]),
        "per": rng.choice([0, 4, 0x10, rng.randrange(1, 1 << 20)]),
        "id_count": rng.choice([16, 100, rng.randrange(1, 1 << 8)]),
        "stat_count": rng.choice([5, 100, rng.randrange(1, 1 << 8)]),
        "owner": rng.choice([0x700000 + rng.randrange(0x10000), rng.randrange(1 << 32)]),
        "holder": rng.random() < 0.75,
        "holder_a": rng.randrange(1 << 32),
        "holder_b": rng.randrange(1 << 32),
        "life": rng.randrange(1, 1 << 20),
        "product_out": rng.randrange(1 << 20),
        "calcs": [rng.randrange(1, 1000) for _ in range(rng.randrange(1, 13))],
        "list_out": rng.choice([0, 0x710000 + rng.randrange(0x10000)]),
        "umod_out": rng.randrange(1 << 20),
        "sumumod": rng.choice([rng.randrange(-4, 50), rng.randrange(-(1 << 31), 1 << 31)]),
    }
    return case


def arm(rig, case):
    rig.life = case["life"]
    rig.product = case["product_out"]
    rig.calcs = case["calcs"]
    rig.list_out = case["list_out"]
    rig.umod_out = case["umod_out"]
    rig.log = []


def call(machine, rig, case):
    # ESI is part of the entry contract: it is saved and doubled as the
    # maxlife argument slot, as the holder object, and as umod's EDX.
    value = machine.call(FUNC, case["unit"], case["rec"], wrap32(case["skill_id"]),
                         case["level"], regs={"eax": wrap32(case["eax_in"]),
                                              "esi": case["holder_obj"]},
                         limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return wrap32(value), list(rig.log)


def check_case(machine, rig, case):
    fill_defaults(case)
    scenario(machine, rig, case)
    arm(rig, case)
    want_eax, want_log = predict(case)[:2]
    got_eax, got_log = call(machine, rig, case)
    diffs = []
    if got_eax != want_eax:
        diffs.append(f"EAX is {got_eax:#010x}, the model says {want_eax:#010x}")
    if got_log != want_log:
        diffs.append(f"the calls are {got_log}, the model says {want_log}")
    if diffs:
        raise SystemExit(f"case {case['name']}: {'; '.join(diffs)}")


def mutated_check(machine, rig, name, case):
    fill_defaults(case)
    scenario(machine, rig, case)
    arm(rig, case)
    bent = predict(case, name)[:2]
    got_eax, got_log = call(machine, rig, case)
    if (got_eax, got_log) == tuple(bent):
        return None
    return (f"the real run gave eax {got_eax:#010x} and calls {got_log}, "
            f"the bent model says eax {bent[0]:#010x} and calls {bent[1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases of FUN_{FUNC:08x} (pet_skill_stats), "
          f"{len(FIXED_CASES)} of them fixed")

    if not args.mutation_check:
        return

    uncaught = []
    for name in MUTATIONS:
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"fixed case {index}: {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()