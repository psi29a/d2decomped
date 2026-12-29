# SPDX-License-Identifier: GPL-3.0-or-later
"""A game with several players for the quest_*_steps.py oracles: not run by itself.

game.exe's own code walks it: the players' hash buckets (game +0x1120, unit
+0xe4) under FUN_005537d0, the party list (+0x1d2c) under FUN_00540510, the
quest records (+0x10f4) under FUN_00543640, the lists, the quest and the game
flags under FUN_0065c310 / FUN_0065c360 / FUN_0065c3a0. Hooked: where a player's
data, client, room, level, party id and carried items come from, state 7's test in
the player loop, and whatever sends, plays or makes something: those are
logged in `log` for the oracle to answer with or check.
"""
import sys

import emu

FLAG_BYTES = 96
PLAYER_GUID = 1                    # the first player's; the rest follow
RECORD_SIZE, DATA_SIZE = 0x100, 0x200
CODES = {code: int.from_bytes(code.encode().ljust(4), "little") for code in
         ("bks", "bkd", "ice", "tr2", "vip", "hst", "msf", "gld")}


class Unexpected(Exception):
    """game.exe asked a hooked function for something the claim doesn't."""


class Player:
    """One player's unit, flags and what the hooks answer for them."""

    def __init__(self, world, index):
        """Allocate the unit, its data and its flag bytes."""
        e = world.e
        self.guid = PLAYER_GUID + index
        self.unit, self.data = e.alloc(0x100), e.alloc(0x200)
        self.buffer, self.bytes = e.alloc(16), e.alloc(FLAG_BYTES)
        e.w32(self.buffer, self.bytes)
        for difficulty in range(3):
            e.w32(self.data + 0x10 + 4 * difficulty, self.buffer)
        self.level, self.party, self.busy, self.items = 1, -1, 0, {}
        self.room = e.alloc(0x40)


class World:
    """game.exe with one game, `count` players and the records asked for."""

    def __init__(self, count=1, exe=None):
        """Lay the game out and put the shared hooks in."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.quests, self.parties = e.alloc(0x2000), e.alloc(0x40), e.alloc(0x10)
        self.event = e.alloc(0x40)
        self.game_buffer, self.game_bytes = e.alloc(16), e.alloc(FLAG_BYTES)
        e.w32(self.game_buffer, self.game_bytes)
        e.w32(self.game + 0x10F4, self.quests)
        e.w32(self.game + 0x1D2C, self.parties)
        e.w32(self.quests + 8, 1)
        e.w32(self.quests + 0xC, self.game_buffer)
        e.w32(self.game + 0x70, 1)
        self.players = [Player(self, index) for index in range(count)]
        self.units = {player.unit: player for player in self.players}
        self.rooms = {player.room: player for player in self.players}
        self.pool, self.log, self.records = [], [], {}
        for player in self.players:
            e.w32(player.unit + 0xC, player.guid)
            bucket = self.game + 0x1120 + 4 * (player.guid & 0x7F)
            e.w32(player.unit + 0xE4, e.r32(bucket))
            e.w32(bucket, player.unit)
        self.reg = lambda name: e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))
        e.hook(0x6221A0, lambda e: self.units[e.arg(0)].data, 1)
        e.hook(0x620BB0, lambda e: self.units[e.arg(0)].room if self.units[e.arg(0)].level else 0, 1)
        e.hook(0x61A1B0, lambda e: self.rooms[e.arg(0)].level, 1)
        e.hook(0x639DF0, lambda e: 0, 2)
        e.hook(0x554010, lambda e: self.game, 0)
        e.hook(0x554630, lambda e: self.units[self.reg("ECX")].party & 0xFFFF, 0)
        e.hook(0x558110, lambda e: self.carried(self.reg("EDX"), e.arg(0)), 1)
        e.hook(0x544070, lambda e: 0, 2)                                       # the quest log file's line
        e.hook(0x6823FD, lambda e: 0, 0)                                       # sprintf (cdecl) for it
        self.block = 0                                                         # what the next allocation answers
        e.hook(0x40B430, lambda e: self.block or e.alloc(self.reg("EDX")), 3)
        self.logged("flags", 0x5455B0, 0, "EDX")
        self.logged("sound", 0x553380, 1, "ECX", "EDX")

    def carried(self, unit, code):
        """FUN_00558110: a stand-in item when the player has one of `code`."""
        name = next((key for key, value in CODES.items() if value == code), None)
        return 0x7000 if name and self.units[unit].items.get(name) else 0

    def logged(self, name, addr, nstack, *registers, answer=0):
        """Hook `addr` to log its registers and stack arguments and return `answer`."""
        def hook(e):
            """One line in the log."""
            self.log.append((name, *(self.reg(register) for register in registers), *(e.arg(i) for i in range(nstack))))
            return answer
        self.e.hook(addr, hook, nstack)

    def count(self, name, *head):
        """How often `name` was logged with these leading values."""
        return sum(line[:1 + len(head)] == (name, *head) for line in self.log)

    def reset(self):
        """An empty log and clear flags for the next case."""
        self.log.clear()
        self.e.mu.mem_write(self.game_bytes, bytes(FLAG_BYTES))
        for player in self.players:
            self.e.mu.mem_write(player.bytes, bytes(FLAG_BYTES))
            player.items = {}

    def set_parties(self):
        """The game's party list from each player's `party` (-1 none)."""
        e = self.e
        if not self.pool:
            self.pool = [e.alloc(0x10) for _ in range(2 * len(self.players))]
        free = iter(self.pool)
        head = 0
        for number in sorted({player.party for player in self.players if player.party >= 0}, reverse=True):
            members = 0
            for player in reversed([one for one in self.players if one.party == number]):
                member = next(free)
                e.w32(member, player.guid)
                e.w32(member + 4, members)
                members = member
            party = next(free)
            e.w32(party, number)
            e.w32(party + 4, members)
            e.w32(party + 8, head)
            head = party
        e.w32(self.parties + 4, head)

    def record(self, number, init=0):
        """The game's record `number`, zeroed, then set up by game.exe's `init`."""
        e = self.e
        if number not in self.records:
            self.records[number] = e.alloc(RECORD_SIZE), e.alloc(DATA_SIZE)
        address, data = self.records[number]
        e.mu.mem_write(address, bytes(RECORD_SIZE))
        e.mu.mem_write(data, bytes(DATA_SIZE))
        e.w32(address, number)
        e.w32(address + 4, self.game)
        self.put(address + 9, 1)
        if init:
            self.block = data                                                  # the one kept for this record
            e.call(init, ecx=address, require_return=True)
            self.block = 0
        else:
            e.w32(address + 0x18, data)
        ordered = list(self.records.values())
        e.w32(self.quests, ordered[0][0])
        for (one, _), (after, _) in zip(ordered, ordered[1:]):
            e.w32(one + 0xF4, after)
        return address, data

    def talk_block(self, record, index):
        """The record's talk block `index` (+0xdc, 0xc4 bytes each): the count, then NPC, string and whether it's a
        greeting. FUN_00543790 sends kind 1 as 0, so both are; 2 isn't."""
        block = self.e.r32(record + 0xDC) + 0xC4 * index
        count = self.e.r32(block + 0xC0)
        out = [count]
        for at in range(block, block + 12 * count, 12):
            out += [self.e.r32(at), self.e.r16(at + 4), int(self.e.r32(at + 8) != 2)]
        return out

    def put(self, address, value, size=1):
        """Store `size` bytes."""
        self.e.mu.mem_write(address, value.to_bytes(size, "little"))

    def byte(self, address):
        """One byte."""
        return self.e.read(address, 1)[0]

    def word(self, player, quest, value=None):
        """A player's 16 flags of `quest`, bit n the quest's bit n; or set them."""
        return self.flags_word(player.bytes, quest, value)

    def flags_word(self, base, quest, value=None):
        """The 16 bits of `quest` in the flags at `base`; or set them."""
        if value is not None:
            self.e.mu.mem_write(base + 2 * quest, value.to_bytes(2, "little"))
        return self.e.r16(base + 2 * quest)

    def listed(self, address, player=None):
        """Whether `player` is in the list at `address`; without one, the list emptied."""
        if player is None:
            self.put(address + 0x80, 0, 2)
            return False
        return bool(self.e.call(0x545290, ecx=address, edx=player.guid))

    def enlist(self, address, player):
        """Put `player` in the list at `address` (FUN_00545200)."""
        self.e.call(0x545200, ecx=address, edx=player.guid)

    def operate(self, player, target, fields=()):
        """The event record: the game, the unit at +4 and the player, with `fields` {offset: value} on top."""
        e = self.e
        e.mu.mem_write(self.event, bytes(0x40))
        e.w32(self.event, self.game)
        e.w32(self.event + 4, target)
        for offset, value in dict(fields).items():
            e.w32(self.event + offset, value)
        return self.event

    def each_player(self, callback):
        """FUN_005537d0 over the players with game.exe's `callback`."""
        self.e.call(0x5537D0, 0, callback, ecx=self.game, edx=0, require_return=True)


def patch(e, mutant):
    """One defect put in game.exe's code: (address, the bytes there, the bytes instead)."""
    address, old, new = mutant
    if e.read(address, len(old)) != old:
        raise SystemExit(f"{address:#x}: not the bytes expected")
    e.mu.mem_write(address, new)
    e.mu.ctl_remove_cache(address, address + len(new))


def run_cli(doc, name, gen, answers, mutants, differs=lambda case, answer: False):
    """gen N SEED / game CASES / inc N SEED / --mutation-check, with --exe GAME.

    `differs` names the cases d2d is known to answer otherwise: `inc` leaves them out."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(3000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in mutants.items():
            wrong = 0
            try:
                for got, want in zip(answers(cases, exe, mutant), base):
                    wrong += got != want
            except Unexpected as error:
                print(f"caught: {what}: {wrong} cases, then {error}")
                continue
            if not wrong:
                raise SystemExit(f"{name}: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        cases = list(gen(int(args[1]), int(args[2])))
        rows = [(case, answer) for case, answer in zip(cases, answers(cases, exe)) if not differs(case, answer)]
        print(f"// tools/emu/{name} inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        print(f"// {len(cases) - len(rows)} left out: the differences docs/research/re/quest-oracles-verified.md lists.")
        for case, answer in rows:
            print(f'    {{ "{case}", "{answer}" }},')
    else:
        sys.exit(doc)
