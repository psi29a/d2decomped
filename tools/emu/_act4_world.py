# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared world for the act4_quest_*.py oracles: not run by itself.

A game (difficulty +0x6d, expansion +0x70), a quest record, a player, an NPC
and the player's quest flags, laid out where game.exe's quest callbacks read
them. FUN_006221a0 (the player's data) is hooked; the flag bits are set and
read by game.exe's own FUN_0065c360 / FUN_0065c310.
"""
import emu

BIT_SET, BIT_TEST = 0x65C360, 0x65C310
PLAYER_DATA = 0x6221A0
ALLOC = 0x40B430
ADD_LINE = 0x6612F0
INITS = {"a4q0": 0x5B3780, "a4q1": 0x5B42B0, "a4q2": 0x5B54C0}
TYRAEL, CAIN, GHOST = 367, 246, 406
PLAYER_ID = 7
FLAG_BYTES = 96
WORDS = range(0x18, 0x1D)
RECORD_SIZE = 0x100


class World:
    """game.exe with one game, record, player and flag set."""

    def __init__(self, exe=None):
        """Allocate the structs and hook the player's data and the allocator."""
        e = self.e = emu.Emu(exe=exe)
        self.game = e.alloc(0x2000)
        self.record = e.alloc(RECORD_SIZE)
        self.player = e.alloc(0x100)
        self.npc = e.alloc(0x100)
        self.event = e.alloc(0x40)
        self.data = e.alloc(0x100)
        self.pdata = e.alloc(0x100)
        self.flags = e.alloc(16)
        self.bytes = e.alloc(FLAG_BYTES)
        e.w32(self.flags, self.bytes)
        for difficulty in range(3):
            e.w32(self.pdata + 0x10 + 4 * difficulty, self.flags)
        e.w32(self.player + 0xC, PLAYER_ID)
        e.hook(PLAYER_DATA, lambda e: self.pdata, 1)
        e.hook(ALLOC, lambda e: e.alloc(e.mu.reg_read(emu.UC_X86_REG_EDX)), 3)

    def set_bits(self, bits):
        """Zero the flags, then set each (word, bit) with FUN_0065c360."""
        self.e.mu.mem_write(self.bytes, bytes(FLAG_BYTES))
        for word, bit in bits:
            self.e.call(BIT_SET, self.flags, word, bit)

    def bits(self):
        """The set (word, bit) pairs of the act 4 words, read by FUN_0065c310."""
        raw = self.e.read(self.bytes, FLAG_BYTES)
        return [(word, bit) for word in WORDS for bit in range(16) if raw[(word * 16 + bit) // 8] >> (word * 16 + bit) % 8 & 1]

    def init(self, quest):
        """The record as its init function leaves it."""
        self.e.mu.mem_write(self.record, bytes(RECORD_SIZE))
        self.e.w32(self.record + 4, self.game)                                  # the init reads the game's pool at +0x1c
        self.e.call(INITS[quest], ecx=self.record)

    def byte(self, offset, value=None):
        """Read or write one byte of the record."""
        if value is None:
            return self.e.read(self.record + offset, 1)[0]
        self.e.mu.mem_write(self.record + offset, bytes([value]))
        return value

    def game_is(self, difficulty, expansion):
        """The game's difficulty and expansion flag."""
        self.e.mu.mem_write(self.game + 0x6D, bytes([difficulty]))
        self.e.w32(self.game + 0x70, expansion)


def fmt_bits(bits):
    """`q.b,q.b` or `-`."""
    return ",".join(f"{q}.{b}" for q, b in bits) or "-"


def parse_bits(text):
    """The inverse of fmt_bits."""
    return [] if text == "-" else [tuple(map(int, one.split("."))) for one in text.split(",")]


def run_cli(doc, name, gen, answers, mutation_check, header):
    """The shared command line: gen / game / inc / --mutation-check."""
    import sys

    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        cases = list(gen(int(args[1]), int(args[2])))
        print(f"// {header} (tools/emu/{name} inc {args[1]} {args[2]}): a case line, then game.exe's answer.")
        for case, answer in zip(cases, answers(cases, exe)):
            print(f'    {{ "{case}",\n      "{answer}" }},')
    else:
        sys.exit(doc)
