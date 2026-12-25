# SPDX-License-Identifier: GPL-3.0-or-later
"""The unload-time monster store of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python unload_monster_store.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_005431f0

FUN_005431f0 is the store d2d_gamedata_sweep_idle_rooms reaches through
`0x5433f0` when an idle room unloads (drlg.md, net-host.md). It takes the unit
in ESI — a register its one caller carries down from the sweep — and one stack
word, the game pointer the sweep forwards, with `RET 0x4`. The store answer is
a save-flag gate: many arms clear it to 0 and two set it to 1, and at the end
the pet check's stored answer picks between the flag-word exit (OR `unit+0xc8`
with 0x100, optional save, path free) and the removal exit (optional save, unit
removal); its result is the function's EAX.

The oracle hooks the fourteen callees with scripted per-case values, presets a
unit block, a path block whose two hash words the model recomputes bit-for-bit,
an object-type table behind the global at 0x744304 and a zeroed page at address
0 (the subid-12 arm hashes through it when the path answer is null). It checks
the call trace with arguments, registers included, the rewritten hash words,
`unit+0xc8`, the returned EAX, the preserved EBX/ESI/EDI and the ESP the
`RET 0x4` leaves. `--mutation-check` plants model defects and requires each to
be caught.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EAX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5431F0
UNIT_ROOM = 0x620BB0            # cdecl (unit), ret 4: the unit's path answer
DEAD_TEST = 0x5541B0            # ECX unit, plain RET: dead or out of the world
LEVEL_ID = 0x61A1B0             # stdcall (the path answer), ret 4: a level id
LEVEL_CHECK = 0x642820          # cdecl (the level id), ret 4: nonzero sets the flag
HIDDEN_DEAD = 0x63A770          # cdecl (unit), ret 4: hidden/dead state answer
ALIGNMENT = 0x6259B0            # cdecl (unit), ret 4: alignment; 2 clears the save
SET_ALIGNED = 0x5543B0          # ECX unit, DL flag, one stack word, ret 4
QUERY_GAME = 0x5B1A90           # ECX game, EDX unit, plain RET; answer unused
MONSTER_BIT = 0x5A0180          # fastcall (unit, mask), plain RET
OWNER = 0x58F0D0                # ECX unit, plain RET: the owner pointer or 0
PET_CHECK = 0x5752B0            # pet_release_check: ECX game, EDX owner, stack unit, ret 4
MONSTER_SAVE = 0x542E10         # inactive_unit_save: EAX unit, stack game, ret 4
PATH_FREE = 0x64C450            # unit_path_free: cdecl (unit), ret 4; its answer is the EAX
UNIT_REMOVE = 0x555600          # ECX game, EDX unit, plain RET; its answer is the EAX
TABLE_SLOT = 0x744304           # the global the class-table arm reads through

MASK = 0xFFFFFFFF
S16_MASK = 0xFFFF


def s32(v):
    v &= MASK
    return v - (1 << 32) if v >= 0x8000_0000 else v


def s16(w):
    w &= S16_MASK
    return w - 0x1_0000 if w >= 0x8000 else w


EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.script = {}
        self.machine.mu.mem_map(0, 0x2000, UC_PROT_ALL)   # the null-path hash side
        one_stack = (UNIT_ROOM, LEVEL_ID, LEVEL_CHECK, HIDDEN_DEAD, ALIGNMENT,
                     SET_ALIGNED, PET_CHECK, MONSTER_SAVE, PATH_FREE)
        for addr in (UNIT_ROOM, DEAD_TEST, LEVEL_ID, LEVEL_CHECK, HIDDEN_DEAD,
                     ALIGNMENT, SET_ALIGNED, QUERY_GAME, MONSTER_BIT, OWNER,
                     PET_CHECK, MONSTER_SAVE, PATH_FREE, UNIT_REMOVE):
            self.machine.hook(addr, getattr(self, f"_on_{addr:08x}"),
                              1 if addr in one_stack else 0)

    def _on_00620bb0(self, e):
        self.trace.append(("unit_room", (e.arg(0),)))
        return self.script["p"]

    def _on_005541b0(self, e):
        self.trace.append(("dead_test", (e.mu.reg_read(UC_X86_REG_ECX),)))
        return self.script["dead_ret"]

    def _on_0061a1b0(self, e):
        self.trace.append(("level_id", (e.arg(0),)))
        return self.script["level_id"]

    def _on_00642820(self, e):
        self.trace.append(("level_check", (e.arg(0),)))
        return self.script["check_ret"]

    def _on_0063a770(self, e):
        self.trace.append(("hidden_dead", (e.arg(0),)))
        return self.script["hidden_ret"]

    def _on_006259b0(self, e):
        self.trace.append(("alignment", (e.arg(0),)))
        return self.script["alignment"]

    def _on_005543b0(self, e):
        self.trace.append(("set_aligned", (e.mu.reg_read(UC_X86_REG_ECX),
                                           e.mu.reg_read(UC_X86_REG_EDX) & 0xFF,
                                           e.arg(0))))
        return 0x7B

    def _on_005b1a90(self, e):
        self.trace.append(("query_game", (e.mu.reg_read(UC_X86_REG_ECX),
                                          e.mu.reg_read(UC_X86_REG_EDX))))
        return 0x9C

    def _on_005a0180(self, e):
        self.trace.append(("monster_bit", (e.mu.reg_read(UC_X86_REG_ECX),
                                           e.mu.reg_read(UC_X86_REG_EDX) & 0xFF)))
        return self.script["monster_bit"]

    def _on_0058f0d0(self, e):
        self.trace.append(("owner", (e.mu.reg_read(UC_X86_REG_ECX),)))
        return self.script["owner"]

    def _on_005752b0(self, e):
        self.trace.append(("pet_check", (e.mu.reg_read(UC_X86_REG_ECX),
                                         e.mu.reg_read(UC_X86_REG_EDX), e.arg(0))))
        return self.script["pet_ret"]

    def _on_00542e10(self, e):
        self.trace.append(("monster_save", (e.mu.reg_read(UC_X86_REG_EAX), e.arg(0))))
        return 0x3E

    def _on_0064c450(self, e):
        self.trace.append(("path_free", (e.arg(0),)))
        return self.script["path_free_ret"]

    def _on_00555600(self, e):
        self.trace.append(("unit_remove", (e.mu.reg_read(UC_X86_REG_ECX),
                                           e.mu.reg_read(UC_X86_REG_EDX))))
        return self.script["remove_ret"]


def build_case(machine, game, **kw):
    """One case: the unit block, an optional path block and its hash words."""
    p = kw.pop("p", 0)
    lo = kw.pop("lo", 0x5151)
    hi = kw.pop("hi", 0xA3A3)
    if p:
        machine.w32(p + 0x6C, lo)
        machine.w32(p + 0x70, hi)
    unit_fields = {name: kw.get(name, default) for name, default in
                   (("subid", 5), ("cls", -3), ("d0", 3), ("flags", 0), ("u_c8", 0x12345678))}
    unit = build_unit(machine, **unit_fields)
    rest = {**unit_fields, **{name: value for name, value in kw.items() if name not in unit_fields}}
    return dict(u=unit, p=p, lo=lo, hi=hi, game=game, machine=machine,
                d0_ge_8=unit_fields["d0"] >= 8, **rest)


def build_unit(machine, subid=5, cls=-3, d0=3, flags=0, u_c8=0x12345678):
    unit = machine.alloc(0xE0)
    machine.w32(unit + 0x04, cls & MASK)
    machine.w32(unit + 0x10, subid)
    machine.w32(unit + 0xC4, flags)
    machine.w32(unit + 0xC8, u_c8)
    machine.w32(unit + 0xD0, d0)
    return unit


def build_table(machine, limit_a=0, limit_b=0, word_a=None, byte_b=None):
    """The object-type table: limits at +0xa80/+0xa98, record bases +0xa78/+0xa90."""
    table = machine.alloc(0x400)
    base_a = machine.alloc(0x1A8 * 6)
    base_b = machine.alloc(0x134 * 6)
    for index in range(6):
        if word_a and index < len(word_a):
            machine.w32(base_a + index * 0x1A8 + 0x18, word_a[index] & MASK)
        if byte_b and index < len(byte_b):
            machine.mu.mem_write(base_b + index * 0x134 + 0x130, struct.pack("<B", byte_b[index]))
    machine.w32(table + 0xA78, base_a)
    machine.w32(table + 0xA80, limit_a & MASK)
    machine.w32(table + 0xA90, base_b)
    machine.w32(table + 0xA98, limit_b & MASK)
    return table


def fixed_cases(machine):
    game = machine.alloc(0x40)
    p1 = machine.alloc(0xA0)
    p2 = machine.alloc(0xA0)
    plain = build_table(machine, limit_a=4, limit_b=4, word_a=[0, 0, 0, 3], byte_b=[9, 9, 9, 5])
    reviving = build_table(machine, limit_a=4, limit_b=3, word_a=[-1, 2, 1], byte_b=[9, 2, 8])
    owner_empty = machine.alloc(8)                 # *owner == 0 for F9
    owner_data = machine.alloc(8)                  # F10 reads a word here
    machine.w32(owner_data, 7)
    return [
        build_case(machine, game, p=0, dead_ret=0, level_id=7, check_ret=0, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=3, d0=3, flags=0, u_c8=0x12345678, table=plain,
                   path_free_ret=0x41, remove_ret=0x42),        # F0 the base store
        build_case(machine, game, p=p1, lo=0x5151, hi=0xA3A3, dead_ret=0, level_id=7,
                   check_ret=0, hidden_ret=0, alignment=1, monster_bit=0, owner=0,
                   owner_word=0, pet_ret=0, subid=0xC, cls=-3, d0=9, flags=0,
                   u_c8=0x23456789, table=plain, path_free_ret=0x43, remove_ret=0x44),
        build_case(machine, game, p=p2, lo=2, hi=0, dead_ret=0, level_id=7, check_ret=1,
                   hidden_ret=0, alignment=1, monster_bit=0, owner=0, owner_word=0,
                   pet_ret=0, subid=0xC, cls=2, d0=9, flags=0, u_c8=0x3456789A,
                   table=plain, path_free_ret=0x45, remove_ret=0x46),
        build_case(machine, game, p=0, dead_ret=0, level_id=7, check_ret=1, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=0xC, cls=2, d0=9, flags=0, u_c8=0x456789AB, table=plain,
                   path_free_ret=0x47, remove_ret=0x48),        # F3 the null-path hash
        build_case(machine, game, p=0, dead_ret=1, level_id=7, check_ret=1, hidden_ret=0,
                   alignment=1, monster_bit=0x10, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=2, d0=9, flags=0, u_c8=0x56789ABC, table=plain,
                   path_free_ret=0x49, remove_ret=0x4A),        # F4 the monster bit clears
        build_case(machine, game, p=0, dead_ret=1, level_id=7, check_ret=1, hidden_ret=3,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=2, d0=9, flags=0, u_c8=0x6789ABCD, table=plain,
                   path_free_ret=0x4B, remove_ret=0x4C),        # F5 hidden clears
        build_case(machine, game, p=0, dead_ret=1, level_id=7, check_ret=1, hidden_ret=0,
                   alignment=2, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=2, d0=9, flags=0, u_c8=0x789ABCDE, table=plain,
                   path_free_ret=0x4D, remove_ret=0x4E),        # F6 alignment 2 clears
        build_case(machine, game, p=0, dead_ret=1, level_id=7, check_ret=0, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=0x16C, d0=3, flags=0, u_c8=0x89ABCDEF, table=plain,
                   path_free_ret=0x4F, remove_ret=0x50),        # F7 the dead class clears
        build_case(machine, game, p=0, dead_ret=0, level_id=7, check_ret=0, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=-3, d0=3, flags=0x200, u_c8=0x9ABCDEF0, table=plain,
                   path_free_ret=0x51, remove_ret=0x52),        # F8 bit 9 clears
        build_case(machine, game, p=0, dead_ret=0, level_id=7, check_ret=0, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=owner_empty, owner_word=0, pet_ret=3,
                   subid=5, cls=-3, d0=3, flags=0x80000000, u_c8=0xFEDCBA90, table=plain,
                   path_free_ret=0x53, remove_ret=0x54),        # F9 the pet exit A
        build_case(machine, game, p=0, dead_ret=0, level_id=7, check_ret=0, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=owner_data, owner_word=7, pet_ret=0,
                   subid=5, cls=-3, d0=3, flags=0x80000000, u_c8=0xBCDEF012, table=plain,
                   path_free_ret=0x55, remove_ret=0x56),        # F10 the owner with data
        build_case(machine, game, p=0, dead_ret=1, level_id=7, check_ret=0, hidden_ret=3,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=2, d0=9, flags=0, u_c8=0xCDEF0123, table=reviving,
                   path_free_ret=0x57, remove_ret=0x58),        # F11 the table revival
        build_case(machine, game, p=0, dead_ret=3, level_id=7, check_ret=0, hidden_ret=0,
                   alignment=1, monster_bit=0, owner=0, owner_word=0, pet_ret=0,
                   subid=5, cls=2, d0=3, flags=0, u_c8=0xFEDCBA98, table=plain,
                   path_free_ret=0x59, remove_ret=0x5A),        # F12 the dead short-room unit
    ]


MUTATIONS = (
    "dead_check_off",
    "level_check_ignored",
    "hash_keep_never",
    "hidden_gate_off",
    "alignment_gate_off",
    "monster_bit_off",
    "owner_gate_off",
    "pet_result_ignored",
    "table_gate_off",
    "or_flag_off",
)


def hash_words(lo, hi):
    """The (new lo, new hi, keep) the real code computes at the pair's address."""
    t = lo * 0x6AC690C5                      # the first multiply, 64-bit product
    s_full = (t & MASK) + hi                 # low product plus the old high word
    s = s_full & MASK                        # the ADD wraps; the carry goes to ADC
    new_hi = ((t >> 32) + (s_full >> 32)) & MASK   # stored back over the old high word
    r = s * 0xAAAAAAAB                       # the second multiply on the wrapped sum
    q = (((r >> 32) >> 1) * 3) & MASK        # shr 1 then times 3 in one LEA
    return s, new_hi, s == q


def model(case, mutation=None):
    """(call trace, EAX, the hash pair's expected words, the expected +0xc8)."""
    m = mutation or ""
    u, game = case["u"], case["game"]
    machine = case["machine"]
    trace = [("unit_room", (u,))]
    dead_flag = int(bool(case["dead_ret"]) and not (m == "dead_check_off"))
    trace.append(("dead_test", (u,)))
    acc = 0
    if case["check_ret"] and not m == "level_check_ignored":
        acc = 1
    trace.append(("level_id", (case["p"],)))
    trace.append(("level_check", (case["level_id"],)))
    if case["flags"] & 0x2000000:
        acc = 1
    edi = acc
    hash_note = None
    if case["subid"] == 0xC:
        new_lo, new_hi, keep = (hash_words(0, 0) if not case["p"]
                                else hash_words(case["lo"], case["hi"]))
        hash_note = ((case["p"] + 0x6C if case["p"] else 0), new_lo, new_hi)
        if m == "hash_keep_never":
            keep = False
        edi = acc if keep else 0
    if dead_flag:
        trace.append(("hidden_dead", (u,)))
        if case["hidden_ret"] and not m == "hidden_gate_off":
            edi = 0
        trace.append(("alignment", (u,)))
        if case["alignment"] == 2 and not m == "alignment_gate_off":
            edi = 0
    if not case["d0_ge_8"]:
        if dead_flag:
            edi = 0
        else:
            edi = 1
            trace.append(("set_aligned", (u, 0, 1)))
            trace.append(("query_game", (game, u)))
    if case["d0_ge_8"] or dead_flag:
        if case["cls"] in (0x16B, 0x16C):
            edi = 0
    trace.append(("monster_bit", (u, 0x18)))
    if case["monster_bit"] and dead_flag and not m == "monster_bit_off":
        edi = 0
    pet_result = 0
    if case["flags"] & 0x80000000:
        if m == "owner_gate_off":
            pass
        else:
            trace.append(("owner", (u,)))
            if case["owner"] and case["owner_word"] == 0:
                trace.append(("pet_check", (game, case["owner"], u)))
                pet_result = case["pet_ret"] if not m == "pet_result_ignored" else 0
            edi = 0
    if (case["flags"] >> 9) & 1 and not m == "table_bit9_off":
        edi = 0
    table = case["table"]
    limit_a = s32(machine.r32(table + 0xA80))
    limit_b = s32(machine.r32(table + 0xA98))
    base_a, base_b = machine.r32(table + 0xA78), machine.r32(table + 0xA90)
    cls_signed = s32(case["cls"])
    if not m == "table_gate_off":
        # a miss clears the save flag; a byte of 2 sets it, another nonzero keeps it
        verdict = 0                          # 0: clear; 1: set; None: leave as is
        if 0 <= cls_signed < limit_a:
            word = machine.r32(base_a + cls_signed * 0x1A8 + 0x18) & S16_MASK
            value = s16(word)
            if 0 <= value < limit_b:
                ptr = base_b + value * 0x134
                if ptr:
                    byte = machine.mu.mem_read(ptr + 0x130, 1)[0]
                    verdict = 1 if byte == 2 else (None if byte else 0)
        if verdict is not None:
            edi = verdict
    u_c8_expect = case["u_c8"] | (0x100 if pet_result and not m == "or_flag_off" else 0)
    if pet_result:
        if edi:
            trace.append(("monster_save", (u, game)))
        trace.append(("path_free", (u,)))
        return trace, case["path_free_ret"], hash_note, u_c8_expect
    if edi:
        trace.append(("monster_save", (u, game)))
    trace.append(("unit_remove", (game, u)))
    return trace, case["remove_ret"], hash_note, u_c8_expect


def random_case(rng, machine):
    game = rng.randrange(0x20000000, 0x40000000) | 0x100
    p = 0
    lo = hi = 0
    if rng.random() < 0.6:
        p = machine.alloc(0xA0)
        lo, hi = rng.randrange(MASK + 1), rng.randrange(MASK + 1)
    owner = 0
    owner_word = 0
    if rng.random() < 0.4:
        owner = machine.alloc(8)
        owner_word = rng.choice((0, rng.randrange(1, 8)))
        machine.w32(owner, owner_word)
    return dict(build_case(machine, game, p=p, lo=lo, hi=hi,
                           subid=rng.choice((0, 5, 0xC, 0xC, 0x20)),
                           cls=rng.choice((-3, -1, 0, 1, 2, 3, 5, 0x16B, 0x16C,
                                          rng.randrange(-4, 9))),
                           d0=(rng.randrange(0, 8) if rng.random() < 0.5 else rng.randrange(8, 16)),
                           flags=rng.choice((0, 0x200, 0x80000000, 0x2000000,
                                            rng.randrange(MASK + 1))),
                           u_c8=rng.randrange(MASK + 1)),
                dead_ret=rng.choice((0, 0, rng.randrange(1, 8))),
                level_id=rng.randrange(MASK + 1), check_ret=rng.choice((0, 0, rng.randrange(1, 8))),
                hidden_ret=rng.choice((0, 0, rng.randrange(1, 8))),
                alignment=rng.choice((1, 2, 3)), monster_bit=rng.choice((0, 0, rng.randrange(1, 64))),
                owner=owner, owner_word=owner_word,
                pet_ret=rng.choice((0, rng.randrange(1, 8))),
                table=build_table(machine, limit_a=rng.choice((0, 2, 4)),
                                  limit_b=rng.choice((0, 1, 3)),
                                  word_a=[rng.randrange(-2, 6) for _ in range(6)],
                                  byte_b=[rng.choice((0, 2, 5)) for _ in range(6)]),
                path_free_ret=rng.randrange(1, 0x1_0000), remove_ret=rng.randrange(1, 0x1_0000))


def describe(case):
    return (f"unit={case['u']:#x} p={case['p']:#x} subid={case['subid']} cls={case['cls']} "
            f"d0ge8={case['d0_ge_8']} flags={case['flags']:#x} dead={case['dead_ret']:#x}")


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = fixed_cases(rig.machine)
    for _ in range(count):
        cases.append(random_case(rng, rig.machine))
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        if case["p"]:
            rig.machine.w32(case["p"] + 0x6C, case["lo"])
            rig.machine.w32(case["p"] + 0x70, case["hi"])
        rig.machine.mu.mem_write(0, b"\0" * 8)             # the null-path hash reads here
        want_trace, want_ret, hash_note, u_c8_expect = model(case, mutation)
        rig.script = dict(p=case["p"], dead_ret=case["dead_ret"], level_id=case["level_id"],
                          check_ret=case["check_ret"], hidden_ret=case["hidden_ret"],
                          alignment=case["alignment"], monster_bit=case["monster_bit"],
                          owner=case["owner"], pet_ret=case["pet_ret"],
                          path_free_ret=case["path_free_ret"], remove_ret=case["remove_ret"])
        rig.machine.w32(TABLE_SLOT, case["table"])
        desc = f"case {number} {describe(case)}"
        rig.trace = []
        got_ret = rig.machine.call(FUNC, case["game"], ecx=0xFACEFACE, edx=0xBADBAD01, limit=400_000,
                                   regs={"esi": case["u"], "ebx": EBX_KEEP,
                                         "edi": EDI_KEEP})
        if rig.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return f"{desc}: the call did not return"
        got_trace = [tuple(entry) for entry in rig.trace]
        if list(got_trace) != list(want_trace):
            return f"{desc}: calls {got_trace!r}, model says {want_trace!r}"[:400]
        if hash_note is not None:
            ptr, new_lo, new_hi = hash_note
            got_lo, got_hi = rig.machine.r32(ptr), rig.machine.r32(ptr + 4)
            if (got_lo, got_hi) != (new_lo, new_hi):
                return f"{desc}: the hash pair at {ptr:#x} is ({got_lo:#x}, {got_hi:#x}), want ({new_lo:#x}, {new_hi:#x})"
        got_c8 = rig.machine.r32(case["u"] + 0xC8)
        if got_c8 != u_c8_expect:
            return f"{desc}: unit+0xc8 is {got_c8:#x}, want {u_c8_expect:#x}"
        if got_ret != want_ret:
            return f"{desc}: EAX {got_ret:#x}, model says {want_ret:#x}"
        for reg, name, keep in ((UC_X86_REG_EBX, "ebx", EBX_KEEP),
                                (UC_X86_REG_ESI, "esi", case["u"]),
                                (UC_X86_REG_EDI, "edi", EDI_KEEP)):
            got = rig.machine.mu.reg_read(reg) & MASK
            if got != keep:
                return f"{desc}: the call left {name} at {got:#x}, want {keep:#x}"
        sp = rig.machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != base:
            return f"{desc}: ESP {sp:#x}, the RET 0x4 wants {base:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {13 + args.count} cases of the unload monster store")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()