# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c9db0 (client_sequence_step) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_sequence_step.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c9db0

FUN_004c9db0 (587 bytes, 0x004c9db0..0x004c9ffa, fastcall ECX=unit, 1 unused
stack arg ret 4) advances a client unit's melee sequence state:
- Looks up the active skill via FUN_00620250(unit); returns 0 if null.
- Reads skill flags (FUN_006446a0), frame cap (0xf or FUN_006633f0 if
  FUN_006633b0 is non-zero), and sequence index (FUN_004c9d70).
- If unit->type in (0, 1) and byte[unit+0x4e] == 3, calls FUN_004cb6a0(unit,
  unit->mode, 0) and returns 0.
- Resolves target from skill +0x18/+0x1c via FUN_00463990 (skipped when type == 6).
- Dispatches on flags bit 0 and bit 1, updating unit+0x48, unit+0xc4 (&= ~0x40),
  skill flags/+0x18/+0x1c/+0x20, frame, or aiming path via FUN_00649ef0.

Hooked, not claimed: all 22 callees. Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import struct
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C9DB0
LIMIT = 100000

MUTANTS = (
    "wrong_default_cap",
    "skip_byte4e_guard",
    "wrong_type6_skip",
    "wrong_monster_exempt_441",
    "wrong_v20_clamp",
    "drop_c4_mask",
    "wrong_frame_sub",
)


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(case, unit_addr, skill_addr, target_addr, cand_addr, mutant=None):
    (
        has_skill, flags, has_cap, cap_val, seq_idx,
        u_type, u_mode, u_4e, u_38, u_48, u_c4, u_2c,
        t_type, t_id, has_target, los1, has_cand, los2,
        cand_type, cand_id, mon_cls, v20, tx, ty,
    ) = case
    events = [("skill_list", unit_addr)]
    out_48 = u_48 & 0xFFFFFFFF
    out_c4 = u_c4 & 0xFFFFFFFF
    if not has_skill:
        return 0, out_48, out_c4, events

    events.append(("get_flags", skill_addr))
    cap = 0xE if mutant == "wrong_default_cap" else 0xF
    events.append(("has_cap", unit_addr))
    if has_cap:
        events.append(("get_cap", unit_addr))
        cap = cap_val & 0xFFFFFFFF
    events.append(("seq_idx", unit_addr))

    if mutant != "skip_byte4e_guard" and u_type in (0, 1) and (u_4e & 0xFF) == 3:
        events.append(("cb6a0", unit_addr, u_mode & 0xFFFFFFFF, 0))
        return 0, out_48, out_c4, events

    events.append(("get_18", skill_addr))
    events.append(("get_1c", skill_addr))
    tgt = 0
    skip_t = (t_type == 5) if mutant == "wrong_type6_skip" else (t_type == 6)
    if not skip_t:
        events.append(("unit_find", t_id & 0xFFFFFFFF, t_type & 0xFFFFFFFF))
        tgt = target_addr if has_target else 0

    if flags & 1:
        if tgt != 0:
            events.append(("los", unit_addr, tgt, 0))
            if los1:
                events.append(("set_flags", skill_addr, 0))
                events.append(("set_frame", unit_addr, (seq_idx + 1) & 0xFFFFFFFF))
                out_48 = (cap << 8) & 0xFFFFFFFF
                return 1, out_48, out_c4, events
        if flags & 2:
            events.append(("nearest", unit_addr, 0, 0, 3, 3, t_id & 0xFFFFFFFF, 0))
            cand = cand_addr if has_cand else 0
            if cand != 0:
                events.append(("los", unit_addr, cand, 0))
                if los2:
                    events.append(("set_flags", skill_addr, 0))
                    events.append(("set_18", skill_addr, cand_type & 0xFFFFFFFF))
                    events.append(("set_1c", skill_addr, cand_id & 0xFFFFFFFF))
                    return 1, out_48, out_c4, events
            events.append(("set_flags", skill_addr, 0))
            if u_type == 1:
                events.append(("get_cls_id", unit_addr))
                events.append(("mon_cls_valid", mon_cls & 0xFFFFFFFF))
                exempt = (0x1B4,) if mutant == "wrong_monster_exempt_441" else (0x1B4, 0x1B9)
                if (mon_cls & 0xFFFFFFFF) in exempt:
                    return 1, out_48, out_c4, events
            out_48 = 0x100
            return 1, out_48, out_c4, events
        if (s32(u_38) >> 8) >= s32(seq_idx):
            events.append(("set_frame", unit_addr, 0))
            out_48 = (cap << 8) & 0xFFFFFFFF
            events.append(("set_flags", skill_addr, 1))
        if mutant != "drop_c4_mask":
            out_c4 &= 0xFFFFFFBF
        events.append(("get_20", skill_addr))
        limit_v20 = 3 if mutant == "wrong_v20_clamp" else 2
        nv20 = (v20 + 1) if s32(v20) < limit_v20 else v20
        events.append(("set_20", skill_addr, nv20 & 0xFFFFFFFF))
        return 1, out_48, out_c4, events

    events.append(("set_flags", skill_addr, 0))
    events.append(("set_18", skill_addr, 0))
    events.append(("set_1c", skill_addr, 0))
    shift_38 = s32(u_38) >> 8
    diff = (cap + shift_38) if mutant == "wrong_frame_sub" else (cap - shift_38)
    out_48 = (diff << 8) & 0xFFFFFFFF
    if tgt == 0:
        events.append(("nearest", unit_addr, 0, 0, 3, 3, 0xFFFFFFFF, 0))
        tgt = cand_addr if has_cand else 0
        if tgt == 0:
            return 0, out_48, out_c4, events
    events.append(("get_y", tgt))
    events.append(("get_x", tgt))
    events.append(("aim_649ef0", u_2c & 0xFFFFFFFF, tx & 0xFFFFFFFF, ty & 0xFFFFFFFF, 0))
    return 1, out_48, out_c4, events


def fixed_cases():
    # (has_skill, flags, has_cap, cap_val, seq_idx, u_type, u_mode, u_4e, u_38, u_48, u_c4, u_2c,
    #  t_type, t_id, has_target, los1, has_cand, los2, cand_type, cand_id, mon_cls, v20, tx, ty)
    return [
        (False, 0, False, 0, 0, 0, 1, 0, 0, 0x55, 0xFF, 0x100, 1, 10, False, 0, False, 0, 1, 20, 0, 0, 1, 2),
        (True, 1, False, 0, 3, 0, 7, 3, 0, 0x55, 0xFF, 0x100, 1, 10, True, 1, False, 0, 1, 20, 0, 0, 1, 2),   # byte4e==3 early exit
        (True, 1, False, 0, 4, 0, 7, 0, 0, 0x55, 0xFF, 0x100, 1, 10, True, 1, False, 0, 1, 20, 0, 0, 1, 2),   # flags&1, los1=1, default cap=0xf
        (True, 1, True, 12, 4, 0, 7, 0, 0, 0x55, 0xFF, 0x100, 6, 10, True, 1, False, 0, 1, 20, 0, 0, 1, 2),   # type==6 skips find -> falls to else
        (True, 3, False, 0, 4, 1, 7, 0, 0, 0x55, 0xFF, 0x100, 1, 10, False, 0, True, 1, 1, 99, 0x1B9, 0, 1, 2), # flags=3, cand los2=1
        (True, 3, False, 0, 4, 1, 7, 0, 0, 0x55, 0xFF, 0x100, 1, 10, False, 0, False, 0, 1, 99, 0x1B9, 0, 1, 2), # flags=3, exempt monster 0x1b9
        (True, 3, False, 0, 4, 1, 7, 0, 0, 0x55, 0xFF, 0x100, 1, 10, False, 0, False, 0, 1, 99, 0x1B4, 0, 1, 2), # flags=3, exempt monster 0x1b4
        (True, 3, False, 0, 4, 1, 7, 0, 0, 0x55, 0xFF, 0x100, 1, 10, False, 0, False, 0, 1, 99, 0x100, 0, 1, 2), # flags=3, non-exempt -> 0x100
        (True, 1, True, 9, 3, 2, 7, 3, 0x500, 0x55, 0xFF, 0x100, 1, 10, False, 0, False, 0, 1, 99, 0, 2, 1, 2), # flags=1, u38>>8 >= seq, v20==2 clamp
        (True, 1, False, 0, 5, 0, 7, 0, 0x200, 0x55, 0xFF, 0x100, 1, 10, False, 0, False, 0, 1, 99, 0, 1, 1, 2), # flags=1, u38>>8 < seq, v20==1->2
        (True, 0, True, 20, 3, 0, 7, 0, 0x300, 0x55, 0xFF, 0x999, 1, 10, True, 0, False, 0, 1, 99, 0, 0, 11, 22), # flags=0, target exists
        (True, 0, False, 0, 3, 0, 7, 0, 0x400, 0x55, 0xFF, 0x999, 1, 10, False, 0, True, 0, 1, 99, 0, 0, 33, 44), # flags=0, fallback nearest found
        (True, 0, False, 0, 3, 0, 7, 0, 0x400, 0x55, 0xFF, 0x999, 1, 10, False, 0, False, 0, 1, 99, 0, 0, 33, 44), # flags=0, fallback nearest null -> 0
    ]


def run_suite(engine, cases, mutant=None):
    events = []
    st = {}
    unit_addr = engine.alloc(0x100)
    skill_addr = engine.alloc(0x40)
    target_addr = engine.alloc(0x40)
    cand_addr = engine.alloc(0x40)

    def h_skill_list(m):
        events.append(("skill_list", m.arg(0)))
        return skill_addr if st["has_skill"] else 0

    def h_get_flags(m):
        events.append(("get_flags", m.arg(0)))
        return st["flags"]

    def h_has_cap(m):
        events.append(("has_cap", m.arg(0)))
        return 1 if st["has_cap"] else 0

    def h_get_cap(m):
        events.append(("get_cap", m.arg(0)))
        return st["cap_val"]

    def h_seq_idx(m):
        events.append(("seq_idx", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return st["seq_idx"]

    def h_cb6a0(m):
        events.append(("cb6a0", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF, m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF, m.arg(0)))
        return 0

    def h_get_18(m):
        events.append(("get_18", m.arg(0)))
        return st["t_type"]

    def h_get_1c(m):
        events.append(("get_1c", m.arg(0)))
        return st["t_id"]

    def h_unit_find(m):
        events.append(("unit_find", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF, m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return target_addr if st["has_target"] else 0

    def h_los(m):
        events.append(("los", m.arg(0), m.arg(1), m.arg(2)))
        return st["los1"] if m.arg(1) == target_addr else st["los2"]

    def h_set_flags(m):
        events.append(("set_flags", m.arg(0), m.arg(1)))
        return 0

    def h_set_frame(m):
        events.append(("set_frame", m.arg(0), m.arg(1)))
        return 0

    def h_nearest(m):
        events.append((
            "nearest",
            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            m.arg(0), m.arg(1), m.arg(2), m.arg(3), m.arg(4),
        ))
        return cand_addr if st["has_cand"] else 0

    def h_set_18(m):
        events.append(("set_18", m.arg(0), m.arg(1)))
        return 0

    def h_set_1c(m):
        events.append(("set_1c", m.arg(0), m.arg(1)))
        return 0

    def h_get_cls_id(m):
        events.append(("get_cls_id", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return st["mon_cls"]

    def h_mon_cls_valid(m):
        events.append(("mon_cls_valid", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return st["mon_cls"]

    def h_get_20(m):
        events.append(("get_20", m.arg(0)))
        return st["v20"]

    def h_set_20(m):
        events.append(("set_20", m.arg(0), m.arg(1)))
        return 0

    def h_get_y(m):
        events.append(("get_y", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return st["ty"]

    def h_get_x(m):
        events.append(("get_x", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return st["tx"]

    def h_aim(m):
        events.append(("aim_649ef0", m.arg(0), m.arg(1), m.arg(2), m.arg(3)))
        return 0

    engine.hook(0x620250, h_skill_list, 1)
    engine.hook(0x6446A0, h_get_flags, 1)
    engine.hook(0x6633B0, h_has_cap, 1)
    engine.hook(0x6633F0, h_get_cap, 1)
    engine.hook(0x4C9D70, h_seq_idx, 0)
    engine.hook(0x4CB6A0, h_cb6a0, 1)
    engine.hook(0x6444A0, h_get_18, 1)
    engine.hook(0x6444D0, h_get_1c, 1)
    engine.hook(0x463990, h_unit_find, 0)
    engine.hook(0x622C40, h_los, 3)
    engine.hook(0x644660, h_set_flags, 2)
    engine.hook(0x6212C0, h_set_frame, 2)
    engine.hook(0x4C5EB0, h_nearest, 5)
    engine.hook(0x644560, h_set_18, 2)
    engine.hook(0x6445A0, h_set_1c, 2)
    engine.hook(0x463860, h_get_cls_id, 0)
    engine.hook(0x463900, h_mon_cls_valid, 0)
    engine.hook(0x644500, h_get_20, 1)
    engine.hook(0x6445E0, h_set_20, 2)
    engine.hook(0x45AE20, h_get_y, 0)
    engine.hook(0x45ADF0, h_get_x, 0)
    engine.hook(0x649EF0, h_aim, 4)

    failures = []
    for idx, case in enumerate(cases):
        (
            has_skill, flags, has_cap, cap_val, seq_idx,
            u_type, u_mode, u_4e, u_38, u_48, u_c4, u_2c,
            t_type, t_id, has_target, los1, has_cand, los2,
            cand_type, cand_id, mon_cls, v20, tx, ty,
        ) = case
        events.clear()
        st.update({
            "has_skill": has_skill, "flags": flags, "has_cap": has_cap,
            "cap_val": cap_val & 0xFFFFFFFF, "seq_idx": seq_idx & 0xFFFFFFFF,
            "t_type": t_type & 0xFFFFFFFF, "t_id": t_id & 0xFFFFFFFF,
            "has_target": has_target, "los1": los1, "has_cand": has_cand,
            "los2": los2, "mon_cls": mon_cls & 0xFFFFFFFF,
            "v20": v20 & 0xFFFFFFFF, "tx": tx & 0xFFFFFFFF, "ty": ty & 0xFFFFFFFF,
        })
        engine.mu.mem_write(unit_addr, bytes(0x100))
        engine.w32(unit_addr, u_type)
        engine.w32(unit_addr + 0x10, u_mode)
        engine.w32(unit_addr + 0x2C, u_2c)
        engine.w32(unit_addr + 0x38, u_38)
        engine.w32(unit_addr + 0x48, u_48)
        engine.mu.mem_write(unit_addr + 0x4E, struct.pack("<B", u_4e & 0xFF))
        engine.w32(unit_addr + 0xC4, u_c4)
        engine.w32(cand_addr, cand_type)
        engine.w32(cand_addr + 0xC, cand_id)

        got_ret = engine.call(FUNC, 0, ecx=unit_addr, limit=LIMIT) & 0xFFFFFFFF
        got = (got_ret, engine.r32(unit_addr + 0x48), engine.r32(unit_addr + 0xC4), list(events))
        want = model(case, unit_addr, skill_addr, target_addr, cand_addr, mutant=mutant)
        if got != want:
            failures.append((idx, got, want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004c9db0 (client_sequence_step)")
    parser.add_argument("--exe", required=True, help="Path to stock 1.14d game.exe")
    parser.add_argument("--count", type=int, default=64, help="Number of random cases")
    parser.add_argument("--seed", type=int, default=1, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="Verify model mutants fail")
    args = parser.parse_args()

    check_sha256(args.exe)
    engine = emu.Emu(args.exe)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    rand = [
        (
            rng.random() > 0.1,
            rng.choice([0, 1, 2, 3]),
            rng.choice([False, True]),
            rng.randint(1, 30),
            rng.randint(-1, 10),
            rng.choice([0, 1, 2]),
            rng.randint(0, 15),
            rng.choice([0, 1, 3]),
            rng.randint(-2048, 4096),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, 1, 6]),
            rng.getrandbits(32),
            rng.choice([False, True]),
            rng.choice([0, 1]),
            rng.choice([False, True]),
            rng.choice([0, 1]),
            rng.randint(0, 5),
            rng.getrandbits(32),
            rng.choice([0x100, 0x1B4, 0x1B9, 0x200]),
            rng.randint(-1, 4),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL client_sequence_step: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL client_sequence_step: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS client_sequence_step: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
