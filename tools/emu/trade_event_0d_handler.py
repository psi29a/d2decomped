# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005689d0 (trade_event_0d_handler) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_event_0d_handler.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005689d0

FUN_005689d0 (787 bytes, 0x005689d0..0x00568ce2, fastcall ECX=game, EDX=unit,
2 unused stack args ret 8) drives the server trade-event (type 0xd) state
machine on player_data->+0x50:
- states <= 4 or > 16: no-op.
- states 5, 7, 9, 12, 14: advance state (5->6 +1, 7->8 +1, 9->10 +1, 12->13 +4,
  14->15 +1) and schedule event 0xd via FUN_005417d0.
- states 6, 10, 13: transition to 3 (for 6) or 0 (for 10, 13) and clear
  unit+0xc8 bits 0x00c00000.
- state 8: clear unit+0xc8 bit 0x00400000; if trade_buf+0x14 != 0 set state 0xb
  and schedule +0x7d, else set state 3.
- state 11 (0xb): compare trade_buf+0x14 < GetTickCount() (unsigned); if
  expired set state 3, clear unit+0xc8 & 0xff3fffff, zero trade_buf+0x14, send
  scmd 0x77(0xf); else reschedule +0x19.
- state 15 (0xf): clear unit+0xc8 bit 0x00400000, set state 0x10, schedule +5.
- state 16 (0x10): look up interact target via FUN_00554100/FUN_00552f60; when
  both players are in states (1, 2) or neither has pending inventory changes
  (FUN_00597a20), commit via FUN_005679e0(..., 0xc) and stamp GetTickCount() to
  both player_data+0x58; otherwise reschedule +5.

Hooked, not claimed: FUN_006221a0, FUN_005417d0, FUN_00554100, FUN_00552f60,
FUN_00597a20, FUN_005679e0, FUN_005531c0, FUN_0053cab0, and GetTickCount IAT
slot 0x6cc260. Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005689D0
IAT_GET_TICK_COUNT = 0x006CC260
LIMIT = 100000

MUTANTS = (
    "wrong_state8_delay",
    "wrong_state11_cmp_le",
    "wrong_state12_delay",
    "wrong_state15_mask",
    "wrong_state6_mask",
    "skip_inv_pending_check",
    "wrong_state16_stamp",
)


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def make_slot_stub(engine, handler, nstack=0):
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (f"slot_{addr:x}", lambda m: (handler(m), nstack))
    return addr


def model(case, game_addr, unit_addr, pd1_addr, partner_addr, pd2_addr, mutant=None):
    (
        state_val, game_frame, unit_c8, buf14, tick_now,
        interact_ok, interact_type, interact_id, has_partner,
        pd1_s16, pd2_s16, pend1, pend2, client_ptr,
    ) = case
    events = [("player_data", unit_addr)]
    out_state = state_val & 0xFFFFFFFF
    out_c8 = unit_c8 & 0xFFFFFFFF
    out_buf14 = buf14 & 0xFFFFFFFF
    out_stamp1 = 0x11111111
    out_stamp2 = 0x22222222

    s = state_val
    if s <= 4:
        return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events
    if s == 7:
        out_state = 8
        events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 1) & 0xFFFFFFFF, 0, 0))
        return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events
    if s == 14:
        out_state = 15
        events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 1) & 0xFFFFFFFF, 0, 0))
        return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events
    if s == 8:
        out_c8 &= 0xFFBFFFFF
        if buf14 != 0:
            out_state = 0xB
            delay = 0x7C if mutant == "wrong_state8_delay" else 0x7D
            events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + delay) & 0xFFFFFFFF, 0, 0))
        else:
            out_state = 3
        return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events
    if s == 15:
        if mutant != "wrong_state15_mask":
            out_c8 &= 0xFFBFFFFF
        out_state = 0x10
        events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 5) & 0xFFFFFFFF, 0, 0))
        return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events
    if s == 16:
        events.append(("interact_get", unit_addr))
        resched = True
        if interact_ok and interact_type == 0:
            events.append(("unit_find", game_addr, 0, interact_id & 0xFFFFFFFF))
            if has_partner:
                events.append(("player_data", unit_addr))
                out_state = pd1_s16 & 0xFFFFFFFF
                events.append(("player_data", partner_addr))
                fast_ok = (pd1_s16 in (1, 2)) and (pd2_s16 in (1, 2))
                ready = fast_ok
                if not fast_ok:
                    events.append(("inv_pend", game_addr, unit_addr))
                    if mutant == "skip_inv_pending_check":
                        ready = True
                    elif not pend1:
                        events.append(("inv_pend", game_addr, partner_addr))
                        if not pend2:
                            ready = True
                if ready:
                    events.append(("commit", game_addr, unit_addr, partner_addr, pd1_addr, pd2_addr, 0xC))
                    events.append(("tick",))
                    out_stamp1 = tick_now & 0xFFFFFFFF
                    out_stamp2 = (tick_now ^ 1) & 0xFFFFFFFF if mutant == "wrong_state16_stamp" else (tick_now & 0xFFFFFFFF)
                    resched = False
        if resched:
            events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 5) & 0xFFFFFFFF, 0, 0))
        return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events

    if s == 5:
        out_state = 6
        events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 1) & 0xFFFFFFFF, 0, 0))
    elif s == 6:
        out_state = 3
        mask = 0xFFBFFFFF if mutant == "wrong_state6_mask" else 0xFF3FFFFF
        out_c8 &= mask
    elif s == 9:
        out_state = 10
        events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 1) & 0xFFFFFFFF, 0, 0))
    elif s in (10, 13):
        out_state = 0
        out_c8 &= 0xFF3FFFFF
    elif s == 11:
        events.append(("tick",))
        expired = ((buf14 & 0xFFFFFFFF) <= (tick_now & 0xFFFFFFFF)) if mutant == "wrong_state11_cmp_le" else ((buf14 & 0xFFFFFFFF) < (tick_now & 0xFFFFFFFF))
        if expired:
            out_state = 3
            out_c8 &= 0xFF3FFFFF
            out_buf14 = 0
            events.append(("get_client", unit_addr, 0x6E11D8, 0xE95))
            events.append(("scmd_77", client_ptr & 0xFFFFFFFF, 0xF))
        else:
            events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + 0x19) & 0xFFFFFFFF, 0, 0))
    elif s == 12:
        out_state = 13
        delay = 5 if mutant == "wrong_state12_delay" else 4
        events.append(("sched", game_addr, unit_addr, 0xD, (game_frame + delay) & 0xFFFFFFFF, 0, 0))

    return out_state, out_c8, out_buf14, out_stamp1, out_stamp2, events


def fixed_cases():
    # (state_val, game_frame, unit_c8, buf14, tick_now,
    #  interact_ok, interact_type, interact_id, has_partner,
    #  pd1_s16, pd2_s16, pend1, pend2, client_ptr)
    return [
        (0, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (4, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (5, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (6, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (7, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (8, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (8, 100, 0x00C00001, 999, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (9, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (10, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (11, 100, 0x00C00001, 500, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),   # equal -> not expired
        (11, 100, 0x00C00001, 499, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),   # < -> expired
        (12, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (13, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (14, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (15, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
        (16, 100, 0x00C00001, 0, 777, 1, 0, 42, True, 1, 2, 1, 1, 0x700),     # fast_ok -> commit
        (16, 100, 0x00C00001, 0, 888, 1, 0, 42, True, 3, 3, 0, 0, 0x700),     # neither pending -> commit
        (16, 100, 0x00C00001, 0, 888, 1, 0, 42, True, 3, 3, 1, 0, 0x700),     # pend1 -> reschedule
        (16, 100, 0x00C00001, 0, 888, 1, 0, 42, True, 3, 3, 0, 1, 0x700),     # pend2 -> reschedule
        (16, 100, 0x00C00001, 0, 888, 0, 0, 42, True, 1, 1, 0, 0, 0x700),     # interact fail -> reschedule
        (17, 100, 0x00C00001, 0, 500, 0, 0, 0, False, 0, 0, 0, 0, 0x700),
    ]


def run_suite(engine, cases, mutant=None):
    events = []
    st = {}
    game_addr = engine.alloc(0x100)
    unit_addr = engine.alloc(0x100)
    partner_addr = engine.alloc(0x100)
    pd1_addr = engine.alloc(0x80)
    pd2_addr = engine.alloc(0x80)
    buf_addr = engine.alloc(0x40)

    def h_player_data(m):
        u = m.arg(0)
        events.append(("player_data", u))
        if u == partner_addr:
            return pd2_addr
        st["pd_calls"] += 1
        if st["pd_calls"] == 2 and st["state_val"] == 16:
            engine.w32(pd1_addr + 0x50, st["pd1_s16"])
        return pd1_addr

    def h_sched(m):
        events.append((
            "sched",
            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            m.arg(0), m.arg(1), m.arg(2), m.arg(3),
        ))
        return 0

    def h_interact(m):
        events.append(("interact_get", m.arg(0)))
        m.w32(m.arg(1), st["interact_type"])
        m.w32(m.arg(2), st["interact_id"])
        return st["interact_ok"]

    def h_unit_find(m):
        events.append((
            "unit_find",
            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            m.arg(0),
        ))
        return partner_addr if st["has_partner"] else 0

    def h_inv_pend(m):
        u = m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("inv_pend", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF, u))
        return st["pend1"] if u == unit_addr else st["pend2"]

    def h_commit(m):
        events.append((
            "commit",
            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            m.arg(0), m.arg(1), m.arg(2), m.arg(3),
        ))
        return 0

    def h_get_client(m):
        events.append((
            "get_client",
            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            m.arg(0),
        ))
        return st["client_ptr"]

    def h_scmd_77(m):
        events.append((
            "scmd_77",
            m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            m.mu.reg_read(UC_X86_REG_EDX) & 0xFF,
        ))
        return 0

    def h_tick(_m):
        events.append(("tick",))
        return st["tick_now"]

    engine.hook(0x6221A0, h_player_data, 1)
    engine.hook(0x5417D0, h_sched, 4)
    engine.hook(0x554100, h_interact, 3)
    engine.hook(0x552F60, h_unit_find, 1)
    engine.hook(0x597A20, h_inv_pend, 0)
    engine.hook(0x5679E0, h_commit, 4)
    engine.hook(0x5531C0, h_get_client, 1)
    engine.hook(0x53CAB0, h_scmd_77, 0)
    engine.w32(IAT_GET_TICK_COUNT, make_slot_stub(engine, h_tick, nstack=0))

    failures = []
    for idx, case in enumerate(cases):
        (
            state_val, game_frame, unit_c8, buf14, tick_now,
            interact_ok, interact_type, interact_id, has_partner,
            pd1_s16, pd2_s16, pend1, pend2, client_ptr,
        ) = case
        events.clear()
        st.update({
            "state_val": state_val, "pd_calls": 0, "tick_now": tick_now & 0xFFFFFFFF,
            "interact_ok": interact_ok, "interact_type": interact_type & 0xFFFFFFFF,
            "interact_id": interact_id & 0xFFFFFFFF, "has_partner": has_partner,
            "pd1_s16": pd1_s16 & 0xFFFFFFFF, "pend1": pend1, "pend2": pend2,
            "client_ptr": client_ptr & 0xFFFFFFFF,
        })
        engine.w32(game_addr + 0xA8, game_frame)
        engine.w32(unit_addr + 0xC8, unit_c8)
        engine.w32(buf_addr + 0x14, buf14)
        engine.w32(pd1_addr + 0x50, state_val)
        engine.w32(pd1_addr + 0x58, 0x11111111)
        engine.w32(pd1_addr + 0x5C, buf_addr)
        engine.w32(pd2_addr + 0x50, pd2_s16)
        engine.w32(pd2_addr + 0x58, 0x22222222)

        engine.call(FUNC, 0, 0, ecx=game_addr, edx=unit_addr, limit=LIMIT)
        out_state = engine.r32(pd1_addr + 0x50)
        got = (
            out_state,
            engine.r32(unit_addr + 0xC8),
            engine.r32(buf_addr + 0x14),
            engine.r32(pd1_addr + 0x58),
            engine.r32(pd2_addr + 0x58),
            list(events),
        )
        want = model(case, game_addr, unit_addr, pd1_addr, partner_addr, pd2_addr, mutant=mutant)
        if got != want:
            failures.append((idx, got, want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_005689d0 (trade_event_0d_handler)")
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
            rng.randint(-1, 18),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, rng.getrandbits(32)]),
            rng.getrandbits(32),
            rng.choice([0, 1]),
            rng.choice([0, 0, 1]),
            rng.getrandbits(32),
            rng.choice([False, True]),
            rng.choice([0, 1, 2, 3]),
            rng.choice([0, 1, 2, 3]),
            rng.choice([0, 1]),
            rng.choice([0, 1]),
            rng.getrandbits(32),
        )
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL trade_event_0d_handler: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL trade_event_0d_handler: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS trade_event_0d_handler: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
