# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c42a0 (item_action_to_cursor) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_action_to_cursor.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c42a0

FUN_004c42a0 (312 bytes, 0x004c42a0..0x004c43d7, fastcall ECX=packet) handles
the client item-to-cursor action packet:
- Unpacks the item header via FUN_0062e410(pkt+8, pkt[2]-8, 0, &hdr).
- Fetches the client player via FUN_00463dd0 (fatal assert line 0x92c if null).
- Looks up the item unit via FUN_00463990(pkt.u32[+4], 4), checks player->+0x60
  inventory (fatal assert line 0x931 if null), and validates ownership via
  FUN_0063ad90(inv, item) (early return if 0; fatal assert line 0x93a if != item).
- Notifies FUN_0063c550(inv, hdr.slot), FUN_00498d60(), FUN_00498d50(hdr.slot, 0),
  and if player->type == 0 calls FUN_0063bef0(inv).
- If FUN_006280a0(item, 0x100, 0x96, 0x6dab78) == 0, calls FUN_006277f0(player, item).
- Queries FUN_006287a0(hdr.type_arg, 0x20):
  - if 0: calls FUN_004c2540 (item_apply_location with ESI=item, EBX=0, EDI=0,
    stack=(hdr.loc, 0, hdr.stamp)), FUN_0063c180(inv, item), FUN_0063c1e0(inv) -> cur,
    FUN_00468070(cur), FUN_004c2180(item);
  - else: calls FUN_00465ee0(pkt.u32[+4], 4), FUN_00468070(0).

Hooked, not claimed: all callees above plus the assert triad (FUN_00408090,
FUN_00408a60, FUN_00681e09). Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import struct
import sys
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_ESI,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C42A0
LIMIT = 100000

MUTANTS = (
    "wrong_assert_line",
    "skip_inv_null_check",
    "skip_owner_mismatch",
    "invert_player_type_check",
    "invert_flag_20_branch",
    "invert_80a0_branch",
    "wrong_hdr_len_sub",
)


class Fatal(Exception):
    """Raised by the hooked fatal exit (FUN_00681e09)."""


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(case, pkt_addr, player_addr, inv_addr, item_addr, mutant=None):
    (
        pkt_len, item_id, slot, loc, type_arg, stamp,
        has_player, player_type, has_inv, owner_mode,
        ret_80a0, ret_87a0, cursor_ret,
    ) = case
    sub_off = 4 if mutant == "wrong_hdr_len_sub" else 8
    events = [("unpack", pkt_addr + 8, (pkt_len - sub_off) & 0xFFFFFFFF, 0)]
    events.append(("client_player",))
    if not has_player:
        line = 0x92D if mutant == "wrong_assert_line" else 0x92C
        events.append(("assert", line))
        return True, events

    events.append(("unit_find", item_id & 0xFFFFFFFF, 4))
    if not has_inv and mutant != "skip_inv_null_check":
        events.append(("assert", 0x931))
        return True, events

    inv_val = inv_addr if has_inv else 0
    events.append(("inv_check", inv_val, item_addr))
    if owner_mode == 0:
        return False, events
    if owner_mode == 2 and mutant != "skip_owner_mismatch":
        events.append(("assert", 0x93A))
        return True, events

    events.append(("inv_nop_2", inv_val, slot & 0xFFFF))
    events.append(("panel_hover_reset",))
    events.append(("panel_flag_set", slot & 0xFFFF, 0))
    take_p0 = (player_type != 0) if mutant == "invert_player_type_check" else (player_type == 0)
    if take_p0:
        events.append(("inv_63bef0", inv_val))
    events.append(("item_80a0", item_addr, 0x100, 0x96, 0x6DAB78))
    take_77f0 = (ret_80a0 != 0) if mutant == "invert_80a0_branch" else (ret_80a0 == 0)
    if take_77f0:
        events.append(("item_77f0", player_addr, item_addr))
    events.append(("type_87a0", type_arg & 0xFFFFFFFF, 0x20))
    take_cursor = (ret_87a0 != 0) if mutant == "invert_flag_20_branch" else (ret_87a0 == 0)
    if take_cursor:
        events.append(("apply_loc", item_addr, 0, 0, loc & 0xFF, 0, stamp & 0xFFFFFFFF))
        events.append(("set_cursor", inv_val, item_addr))
        events.append(("get_cursor", inv_val))
        events.append(("cursor_468070", cursor_ret & 0xFFFFFFFF))
        events.append(("item_4c2180", item_addr))
    else:
        events.append(("remove_unit", item_id & 0xFFFFFFFF, 4))
        events.append(("cursor_468070", 0))
    return False, events


def fixed_cases():
    return [
        # (pkt_len, item_id, slot, loc, type_arg, stamp, has_player, player_type, has_inv, owner_mode, ret_80a0, ret_87a0, cursor_ret)
        (16, 0x11, 3, 2, 0x44, 0x55, False, 0, True, 1, 0, 0, 0x99),  # null player -> 0x92c
        (16, 0x12, 3, 2, 0x44, 0x55, True, 0, False, 1, 0, 0, 0x99),  # null inv -> 0x931
        (16, 0x13, 3, 2, 0x44, 0x55, True, 0, True, 0, 0, 0, 0x99),   # owner returns 0 -> early return
        (16, 0x14, 3, 2, 0x44, 0x55, True, 0, True, 2, 0, 0, 0x99),   # owner mismatch -> 0x93a
        (20, 0x15, 7, 4, 0x10, 0xAA, True, 0, True, 1, 0, 0, 0x777),  # ptype=0, 80a0=0, 87a0=0 (cursor)
        (24, 0x16, 9, 1, 0x20, 0xBB, True, 1, True, 1, 1, 0, 0x888),  # ptype=1, 80a0=1, 87a0=0
        (32, 0x17, 1, 5, 0x30, 0xCC, True, 0, True, 1, 1, 1, 0x999),  # 87a0!=0 (remove)
        (12, 0x18, 0, 0, 0x40, 0xDD, True, 2, True, 1, 0, 1, 0x111),  # ptype=2, 80a0=0, 87a0=1
    ]


def run_suite(engine, cases, mutant=None):
    events = []
    state = {}
    pkt_addr = engine.alloc(0x40)
    player_addr = engine.alloc(0x80)
    inv_addr = engine.alloc(0x40)
    item_addr = engine.alloc(0x40)
    other_item = engine.alloc(0x40)

    def h_unpack(m):
        events.append(("unpack", m.arg(0), m.arg(1), m.arg(2)))
        hdr = m.arg(3)
        m.mu.mem_write(hdr, bytes(0x18))
        m.mu.mem_write(hdr + 4, struct.pack("<H", state["slot"]))
        m.mu.mem_write(hdr + 8, struct.pack("<B", state["loc"]))
        m.w32(hdr + 0xC, state["type_arg"])
        m.w32(hdr + 0x10, state["stamp"])
        return 1

    def h_client_player(_m):
        events.append(("client_player",))
        return player_addr if state["has_player"] else 0

    def h_assert_caller(m):
        state["assert_line"] = m.arg(0)
        return 0xCAFE0001

    def h_assert_msg(_m):
        return 0

    def h_fatal_exit(_m):
        events.append(("assert", state["assert_line"]))
        raise Fatal()

    def h_unit_find(m):
        events.append(("unit_find", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF, m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return item_addr

    def h_inv_check(m):
        events.append(("inv_check", m.arg(0), m.arg(1)))
        if state["owner_mode"] == 0:
            return 0
        if state["owner_mode"] == 2:
            return other_item
        return item_addr

    def h_inv_nop_2(m):
        events.append(("inv_nop_2", m.arg(0), m.arg(1)))
        return 0

    def h_panel_hover(_m):
        events.append(("panel_hover_reset",))
        return 0

    def h_panel_flag(m):
        events.append(("panel_flag_set", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF, m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return 0

    def h_inv_63bef0(m):
        events.append(("inv_63bef0", m.arg(0)))
        return 0

    def h_item_80a0(m):
        events.append(("item_80a0", m.arg(0), m.arg(1), m.arg(2), m.arg(3)))
        return state["ret_80a0"]

    def h_item_77f0(m):
        events.append(("item_77f0", m.arg(0), m.arg(1)))
        return 0

    def h_type_87a0(m):
        events.append(("type_87a0", m.arg(0), m.arg(1)))
        return state["ret_87a0"]

    def h_apply_loc(m):
        events.append((
            "apply_loc",
            m.mu.reg_read(UC_X86_REG_ESI) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDI) & 0xFFFFFFFF,
            m.arg(0), m.arg(1), m.arg(2),
        ))
        return 0

    def h_set_cursor(m):
        events.append(("set_cursor", m.arg(0), m.arg(1)))
        return 0

    def h_get_cursor(m):
        events.append(("get_cursor", m.arg(0)))
        return state["cursor_ret"]

    def h_cursor_468070(m):
        events.append(("cursor_468070", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 0

    def h_item_4c2180(m):
        events.append(("item_4c2180", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 0

    def h_remove_unit(m):
        events.append(("remove_unit", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF, m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return 0

    engine.hook(0x62E410, h_unpack, 4)
    engine.hook(0x463DD0, h_client_player, 0)
    engine.hook(0x408090, h_assert_caller, 0)
    engine.hook(0x408A60, h_assert_msg, 0)
    engine.hook(0x681E09, h_fatal_exit, 0)
    engine.hook(0x463990, h_unit_find, 0)
    engine.hook(0x63AD90, h_inv_check, 2)
    engine.hook(0x63C550, h_inv_nop_2, 2)
    engine.hook(0x498D60, h_panel_hover, 0)
    engine.hook(0x498D50, h_panel_flag, 0)
    engine.hook(0x63BEF0, h_inv_63bef0, 1)
    engine.hook(0x6280A0, h_item_80a0, 4)
    engine.hook(0x6277F0, h_item_77f0, 2)
    engine.hook(0x6287A0, h_type_87a0, 2)
    engine.hook(0x4C2540, h_apply_loc, 3)
    engine.hook(0x63C180, h_set_cursor, 2)
    engine.hook(0x63C1E0, h_get_cursor, 1)
    engine.hook(0x468070, h_cursor_468070, 0)
    engine.hook(0x4C2180, h_item_4c2180, 0)
    engine.hook(0x465EE0, h_remove_unit, 0)

    failures = []
    for idx, case in enumerate(cases):
        (
            pkt_len, item_id, slot, loc, type_arg, stamp,
            has_player, player_type, has_inv, owner_mode,
            ret_80a0, ret_87a0, cursor_ret,
        ) = case
        events.clear()
        state.update({
            "slot": slot & 0xFFFF,
            "loc": loc & 0xFF,
            "type_arg": type_arg & 0xFFFFFFFF,
            "stamp": stamp & 0xFFFFFFFF,
            "has_player": has_player,
            "owner_mode": owner_mode,
            "ret_80a0": ret_80a0,
            "ret_87a0": ret_87a0,
            "cursor_ret": cursor_ret & 0xFFFFFFFF,
            "assert_line": None,
        })
        engine.mu.mem_write(pkt_addr, bytes(0x40))
        engine.mu.mem_write(pkt_addr + 2, struct.pack("<B", pkt_len & 0xFF))
        engine.w32(pkt_addr + 4, item_id)
        engine.w32(player_addr, player_type)
        engine.w32(player_addr + 0x60, inv_addr if has_inv else 0)

        aborted = False
        try:
            engine.call(FUNC, ecx=pkt_addr, limit=LIMIT)
        except Fatal:
            aborted = True

        want = model(case, pkt_addr, player_addr, inv_addr, item_addr, mutant=mutant)
        got = (aborted, list(events))
        if got != want:
            failures.append((idx, got, want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004c42a0 (item_action_to_cursor)")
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
            rng.randint(8, 255),
            rng.getrandbits(32),
            rng.getrandbits(16),
            rng.getrandbits(8),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.random() > 0.15,
            rng.choice([0, 0, 1, 2]),
            rng.random() > 0.15,
            rng.choice([0, 1, 1, 1, 2]),
            rng.choice([0, 1]),
            rng.choice([0, 1]),
            rng.getrandbits(32),
        )
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL item_action_to_cursor: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL item_action_to_cursor: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS item_action_to_cursor: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
