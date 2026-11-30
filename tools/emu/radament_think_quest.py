# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_00599420
"""Verify Radament's Sewers 3 quest hook (FUN_00599420 and mark callback 0x5989e0) in game.exe 1.14d.

    uv run python radament_think_quest.py [--exe /path/to/game.exe] [--mutation-check] [--inc]

Runs stock game.exe's FUN_00599420 (called from Radament's GreaterMummy think
FUN_005f2b10 at 0x5f2c47 past the A1/A2 melee branches) and its player-marking
callback 0x5989e0 across all combinations of quest open flag, state (0..5),
log (0..3), data+9 notified byte (0/1), level id (Sewers 3 = 0x31 vs another
level), and player quest bits (bit 0 / bit 1).

Proves against game.exe:
  1. Returns with no changes unless open == 1, (state < 3 or log < 2), and
     unit's level == 0x31 (Sewers Level 3).
  2. Clears record +0xa8 (talk-closed callback / pending), raises state < 3
     to 3 (FUN_00544350), and if log < 2 sets log = 2 via FUN_00544300 with
     news flag 1 the first time (data +9 == 0 -> 1) and flag 0 thereafter.
  3. Invokes FUN_005537d0(..., 0x5989e0) whenever log moved to 2 or state
     moved to 3, which sets bit 4 on any player lacking bits 0 and 1 (or bit 3
     if state == 3 && log == 1, bit 2 if state == 2).

Hooked (inputs / engine helpers, not the claim): FUN_00543640 (record lookup),
FUN_00620bb0 / FUN_0061a1b0 (unit room -> level id), FUN_00544350 (state store),
FUN_00544300 (log send), FUN_005537d0 (each-player callback dispatch),
FUN_006221a0 (player data), and FUN_0065c310 / FUN_0065c360 (quest bit get/set).
"""
import argparse
import hashlib
import itertools
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
RADAMENT_THINK_QUEST = 0x599420
MARK_CALLBACK = 0x5989E0
SEWERS_LEVEL_3 = 0x31
QUEST_RECORD_ID = 8
QUEST_WORD = 9

MUTATIONS = (
    "ignore-open",
    "ignore-level",
    "require-both-low",
    "always-news",
    "never-news",
    "keep-pending",
    "skip-mark-on-state-only",
)


def model_step(open_flag, state, log, notified, pending, level_id, player_bits, mutation=None):
    """Reference model of FUN_00599420 + 0x5989e0."""
    if open_flag != 1 and mutation != "ignore-open":
        return state, log, notified, pending, 0, 0, player_bits
    if mutation == "require-both-low":
        if state >= 3 or log >= 2:
            return state, log, notified, pending, 0, 0, player_bits
    elif state >= 3 and log >= 2:
        return state, log, notified, pending, 0, 0, player_bits
    if level_id != SEWERS_LEVEL_3 and mutation != "ignore-level":
        return state, log, notified, pending, 0, 0, player_bits

    if mutation != "keep-pending":
        pending = 0
    changed = False
    if state < 3:
        state = 3
        changed = True
    news = 0
    marked = 0
    if log < 2:
        log = 2
        if mutation == "always-news":
            notified = 1
            news = 1
        elif mutation == "never-news":
            notified = 1
            news = 0
        elif notified == 0:
            notified = 1
            news = 1
        marked = 1
    elif changed and mutation != "skip-mark-on-state-only":
        marked = 1

    if marked and (player_bits & 0x3) == 0:
        if state == 2:
            player_bits |= 1 << 2
        elif state == 3:
            player_bits |= 1 << (3 if log == 1 else 4)
    return state, log, notified, pending, news, marked, player_bits


class Rig:
    """Runs game.exe's FUN_00599420 and 0x5989e0 natively."""

    def __init__(self, exe):
        self.e = e = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.game = e.alloc(0x100)
        self.radament = e.alloc(0x80)
        self.player = e.alloc(0x80)
        self.player_data = e.alloc(0x40)
        self.bits_ptr = e.alloc(0x40)
        self.record = e.alloc(0x100)
        self.data = e.alloc(0x40)
        self.room = e.alloc(0x40)

        e.w32(self.game + 0x6C, 0)              # difficulty = 0 (byte +0x6d)
        e.w32(self.record + 4, self.game)
        e.w32(self.record + 0x18, self.data)
        e.w32(self.player_data + 0x10, self.bits_ptr)

        self.level_id = SEWERS_LEVEL_3
        self.news = 0
        self.marked_cb = 0
        self.bits = 0

        e.hook(0x543640, self._get_record, 0)
        e.hook(0x620BB0, lambda _e: self.room, 1)
        e.hook(0x61A1B0, lambda _e: self.level_id, 1)
        e.hook(0x544350, self._set_state, 2)
        e.hook(0x544300, self._send_log, 3)
        e.hook(0x5537D0, self._each_player, 2)
        e.hook(0x6221A0, lambda _e: self.player_data, 1)
        e.hook(0x65C310, self._get_bit, 3)
        e.hook(0x65C360, self._set_bit, 3)

    def _get_record(self, e):
        assert e.mu.reg_read(UC_X86_REG_EDX) == QUEST_RECORD_ID
        return self.record

    def _set_state(self, e):
        rec = e.mu.reg_read(UC_X86_REG_ECX)
        new_state = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        e.mu.mem_write(rec + 0xC, bytes([new_state]))
        return 0

    def _send_log(self, e):
        rec = e.mu.reg_read(UC_X86_REG_ECX)
        new_log = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        flag = e.arg(2) & 0xFF
        assert e.arg(1) == 0x5988B0
        e.mu.mem_write(rec + 0xB, bytes([new_log]))
        if flag:
            self.news = 1
        return 0

    def _each_player(self, e):
        self.marked_cb = e.arg(1)
        return 0

    def _get_bit(self, e):
        assert e.arg(1) == QUEST_WORD
        return int(bool(self.bits & (1 << e.arg(2))))

    def _set_bit(self, e):
        assert e.arg(1) == QUEST_WORD
        self.bits |= 1 << e.arg(2)
        return 0

    def _call(self, addr, *args, ecx=0, edx=0):
        res = self.e.call(addr, *args, ecx=ecx, edx=edx, limit=100_000)
        if self.e.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{addr:08x} did not return within budget")
        esp = self.e.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(f"FUN_{addr:08x} left stack dirty: {esp:08x} != {self.base:08x}")
        return res

    def run_case(self, open_flag, state, log, notified, pending, level_id, player_bits):
        e = self.e
        e.mu.mem_write(self.record + 9, bytes([open_flag]))
        e.mu.mem_write(self.record + 0xB, bytes([log]))
        e.mu.mem_write(self.record + 0xC, bytes([state]))
        e.mu.mem_write(self.record + 0x14, bytes([1]))
        e.w32(self.record + 0xA8, 0x598990 if pending else 0)
        e.mu.mem_write(self.data + 9, bytes([notified]))
        self.level_id = level_id
        self.news = 0
        self.marked_cb = 0
        self.bits = player_bits

        self._call(RADAMENT_THINK_QUEST, ecx=self.game, edx=self.radament)
        marked = int(self.marked_cb == MARK_CALLBACK)
        if marked:
            self._call(MARK_CALLBACK, 0, ecx=self.game, edx=self.player)

        got_state = e.mu.mem_read(self.record + 0xC, 1)[0]
        got_log = e.mu.mem_read(self.record + 0xB, 1)[0]
        got_notified = e.mu.mem_read(self.data + 9, 1)[0]
        got_pending = int(e.r32(self.record + 0xA8) != 0)
        return got_state, got_log, got_notified, got_pending, self.news, marked, self.bits


def all_cases():
    return itertools.product(
        (0, 1),          # open
        (0, 1, 2, 3, 4), # state
        (0, 1, 2, 3),    # log
        (0, 1),          # notified (data +9)
        (0, 1),          # pending (+0xa8)
        (40, SEWERS_LEVEL_3),  # Lut Gholein vs Sewers Level 3
        (0, 1, 2),       # player quest bits: none, bit 0 (done), bit 1 (reward due)
    )


def run_suite(rig, mutation=None):
    checked = 0
    for params in all_cases():
        got = rig.run_case(*params)
        want = model_step(*params, mutation=mutation)
        if got != want:
            raise AssertionError(f"params={params}: got={got} != want={want}")
        checked += 1
    return checked


def emit_inc(rig):
    print("// Stock game.exe 1.14d, FUN_00599420 + 0x5989e0; generated by tools/emu/radament_think_quest.py --inc.")
    print("// { open, state, log, notified, pending, level_id, in_bits, out_state, out_log, out_notified, out_pending, news, marked, out_bits }")
    for open_flag, state, log, notified, pending, level_id, bits in itertools.product(
        (0, 1), (1, 2, 3, 4), (0, 1, 2), (0, 1), (0, 1), (40, SEWERS_LEVEL_3), (0, 1, 2)
    ):
        # Skip redundant non-open/wrong-level permutations beyond representative checks.
        if open_flag == 0 and (state != 1 or log != 0 or notified != 0 or pending != 1 or level_id != SEWERS_LEVEL_3 or bits != 0):
            continue
        if level_id != SEWERS_LEVEL_3 and (state != 1 or log != 0 or notified != 0 or pending != 1 or bits != 0):
            continue
        if bits != 0 and (open_flag == 0 or level_id != SEWERS_LEVEL_3 or pending != 0 or notified != 0 or state != 1 or log != 0):
            continue
        got = rig.run_case(open_flag, state, log, notified, pending, level_id, bits)
        print(
            f"    {{ {open_flag}, {state}, {log}, {notified}, {pending}, {level_id}, {bits},"
            f" {got[0]}, {got[1]}, {got[2]}, {got[3]}, {got[4]}, {got[5]}, {got[6]} }},"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true", help="verify every deliberate model mutation fails")
    parser.add_argument("--inc", action="store_true", help="emit C++ oracle table for tests/radament_think_quest_cases.inc")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    if args.inc:
        emit_inc(rig)
        return 0

    checked = run_suite(rig)
    print(f"ok: {checked} FUN_00599420 + 0x5989e0 cases match game.exe")
    if args.mutation_check:
        for name in MUTATIONS:
            try:
                run_suite(rig, mutation=name)
            except AssertionError as exc:
                print(f"caught mutation {name}: {exc}")
            else:
                print(f"FAIL: mutation {name} was not caught", file=sys.stderr)
                return 1
        print(f"ok: {len(MUTATIONS)}/{len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
