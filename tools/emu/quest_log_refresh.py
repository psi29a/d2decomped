# SPDX-License-Identifier: GPL-3.0-or-later
"""Run stock game.exe 1.14d's C->S 0x40 handler (FUN_0054c0c0 -> FUN_00546040) and keep the S->C 0x52 it sends.

Run: export D2_MPQ_DIR=/path/to/the/local/game/data
     .venv/bin/python quest_log_refresh.py [--mutation-check]
     .venv/bin/python quest_log_refresh.py inc --out ../../tests/game/quest_log_refresh_cases.inc

The records are game.exe's own: each row of the init table 0x731510 runs its initializer on a fresh record, as
FUN_00545d80 does. Only the records with no log function of their own (+0xe8 null: FUN_00543f90 answers) are
claimed; the rest are left out of the list. The client's half, that opening the log sends 0x40, is run too:
FUN_004a3fe0 with the log shut.
"""
import argparse
import hashlib
import itertools
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu
from quest_log_act import GAME_SHA256, write_fixture

INIT_TABLE, INIT_ROWS = 0x731510, 0x731888
REFRESH, OPEN_LOG, SEND_BYTE = 0x54C0C0, 0x4A3FE0, 0x478590
WORDS = 41


class Game:
    """The handler with game.exe's quest records and one player."""

    def __init__(self, exe):
        """Make the records and hook what the handler calls outside the quest code."""
        self.machine = machine = emu.Emu(str(exe))
        self.game, self.player, self.player_data = machine.alloc(0x1200), machine.alloc(0x100), machine.alloc(0x200)
        self.bits, bit_array, quest_data = machine.alloc(0x60), machine.alloc(0x10), machine.alloc(0x100)
        self.packet = None
        machine.w32(self.game + 0x10F4, quest_data)
        machine.w32(bit_array, self.bits)
        machine.w32(self.player_data + 0x10, bit_array)
        machine.hook(0x40B430, lambda current: machine.alloc(current.mu.reg_read(UC_X86_REG_EDX)), 3)
        machine.hook(0x5531C0, lambda current: 0x12345678, 1)
        machine.hook(0x6221A0, lambda current: self.player_data, 1)
        machine.hook(0x53D670, lambda current: 0, 4)
        machine.hook(0x53D7E0, lambda current: 0, 0)
        machine.hook(0x5901E0, lambda current: 0, 0)
        machine.hook(0x588C50, lambda current: 0, 0)

        def send(current):
            """FUN_0053d840: the 42 bytes at EDX."""
            self.packet = bytes(current.mu.mem_read(current.mu.reg_read(UC_X86_REG_EDX), WORDS + 1))
            return 0

        machine.hook(0x53D840, send, 0)
        self.records = {}
        following = 0
        for row in range(machine.r32(INIT_ROWS)):
            entry = INIT_TABLE + 0x18 * row
            record = machine.alloc(0x100)
            machine.w32(record, machine.r32(entry + 0x10))
            machine.w32(record + 4, self.game)
            machine.call(machine.r32(entry), ecx=record, limit=10000)
            word = machine.r32(record + 0xE0)
            if machine.r32(record + 0xE8) or not 0 < word < WORDS:
                continue
            machine.w32(record + 0xF4, following)
            following = self.records[word] = record
        machine.w32(quest_data, following)

    def answer(self, case):
        """Every record in one state: the 41 log bytes sent."""
        state, log, bits = case
        for word, record in self.records.items():
            self.machine.mu.mem_write(record + 0xC, bytes([state]))
            self.machine.mu.mem_write(record + 0xB, bytes([log]))
            self.machine.mu.mem_write(self.bits + 2 * word, bits.to_bytes(2, "little"))
        self.packet = None
        self.machine.call(REFRESH, 0, 1, ecx=self.game, edx=self.player, limit=200000)
        assert self.packet is not None and self.packet[0] == 0x52
        return self.packet[1:]

    def done_state(self, word):
        """The state the record is over from (+0xd)."""
        return self.machine.mu.mem_read(self.records[word] + 0xD, 1)[0]


def opening_sends(exe):
    """The byte FUN_004a3fe0 hands FUN_00478590 as the log opens."""
    machine = emu.Emu(str(exe))
    sent = []
    machine.w32(0x7BF298, 1)
    machine.hook(0x483350, lambda current: 0, 0)
    for callee, value in ((0x463DF0, 0), (0x4A23D0, 0), (0x4A2300, 0)):
        machine.hook(callee, lambda current, value=value: value, 0)
    machine.hook(0x455F20, lambda current: 1, 1)
    machine.hook(0x4A3220, lambda current: 0, 2)
    machine.hook(SEND_BYTE, lambda current: sent.append(current.mu.reg_read(UC_X86_REG_ECX) & 0xFF) or 0, 0)
    machine.call(OPEN_LOG, ecx=0, limit=10000)
    return sent


def model(word, done, case, mutation=None):
    """d2d's rule (rules::quest_log) behind the zero-log gate, with negative controls."""
    state, log, bits = case
    own, other = bool(bits >> 13 & 1), bool(bits >> 14 & 1)
    if log == 0 and mutation != "no_gate":
        return 0
    if state < done:
        return 12 if other or (word == 4 and log == 6 and not own) else log
    if own:
        return log
    if word == 4 and other:
        return 12 if state == 6 else log
    return 4 if word == (10 if mutation == "word_ten" else 11) and log == 4 else 12


def main():
    """Check the answer against the model, or write the fixture (`inc`)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--out")
    args = parser.parse_args()
    exe = Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    if opening_sends(exe) != [0x40]:
        raise SystemExit("FAIL: opening the log doesn't send 0x40")
    game = Game(exe)
    rows = []
    for case in itertools.product(range(8), (0, 1, 4, 6, 13), (0, 1 << 13, 1 << 14, 3 << 13)):
        sent = game.answer(case)
        rows.extend((word, *case, sent[word]) for word in sorted(game.records))
    differ = {mutation: [row for row in rows if model(row[0], game.done_state(row[0]), row[1:4], mutation) != row[4]]
              for mutation in (None, "no_gate", "word_ten")}
    if differ[None]:
        raise SystemExit(f"FAIL: {len(differ[None])} of {len(rows)} differ, first {differ[None][:5]}")
    if args.mode == "inc":
        text = "// Stock game.exe 1.14d, FUN_0054c0c0; generated by tools/emu/quest_log_refresh.py inc.\n"
        text += "// quest word, record state, record log, the player's quest bits, the 0x52's byte\n"
        text += "".join("    {{ {}, {}, {}, {:#x}, {} }},\n".format(*row) for row in rows)
        if args.out:
            write_fixture(args.out, text)
        else:
            sys.stdout.write(text)
        return
    print(f"ok: opening the log sends 0x40; {len(rows)} states of {len(game.records)} quests answered (words {sorted(game.records)})")
    if args.mutation_check:
        for mutation in ("no_gate", "word_ten"):
            if not differ[mutation]:
                raise SystemExit(f"mutation {mutation}: NOT caught")
            print(f"mutation {mutation}: caught ({len(differ[mutation])} differ)")


if __name__ == "__main__":
    main()
