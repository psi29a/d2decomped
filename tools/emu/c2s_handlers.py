# SPDX-License-Identifier: GPL-3.0-or-later
"""The C->S packets d2d builds for a game.exe host, read back by game.exe 1.14d's own handlers.

    export D2_MPQ_DIR=/path/to/d2
    uv run python c2s_handlers.py                    # game.exe against the values the bytes stand for
    uv run python c2s_handlers.py --cases            # the rows of tests/c2s_handlers_cases.inc
    uv run python c2s_handlers.py --mutation-check

Each case lays a packet out from its values, and the handler must act on exactly those values;
tests/test_c2s_handlers.cpp then asks d2d's builders (d2gs/c2s.hpp) for the same bytes. Handlers:
the skills at a spot 0x05 FUN_00549d00 / 0x0c FUN_00549fc0 (their check FUN_005496f0) and on a unit
0x06 FUN_00549d80, 0x07 FUN_00549e00, 0x0d FUN_0054a040, 0x0e FUN_0054a0c0 (their check
FUN_00549830), chat 0x15 FUN_0054a5d0, 0x18 FUN_0054abb0, 0x20 FUN_0054b1e0, 0x26 FUN_0054b560,
0x38 FUN_0054bca0, 0x44 FUN_0054c380 (its check FUN_00549520) and 0x59 FUN_0054ca10. FUN_00548f80 and
FUN_00548ef0 (the reach) run for real under them: a target 50 off on both axes is taken, 51 off on
either is refused with 1 and nothing done; a packet a byte short or long is refused with 3 (chat: too
short 2).

Hooked, their arguments checked, their work not claimed: what each handler ends in (the casts
FUN_00549ad0 / FUN_00549ba0, FUN_00560200, FUN_0055e170, FUN_00562390, FUN_00579d60, FUN_005852e0,
FUN_0058ec00) and the lookups on the way (units, rooms, acts, skills, stats, the item checks
FUN_005490e0 / FUN_00549150 / FUN_005492f0, busy, MonStats' row).
"""
# gaps-runs: 0x5496f0 0x549830 0x549d00 0x549fc0 0x549d80 0x549e00 0x54a040 0x54a0c0 0x54a5d0 0x54abb0
# gaps-runs: 0x54b1e0 0x54b560 0x54bca0 0x549520 0x54c380 0x54ca10
import struct
import sys

import _monster_world as mw
from _monster_world import require

GAME_FRAME = 1000
REACH = 50
SPOTS = ((60, 60), (0x100, 0xFF), (0x1234, 0x5678), (0x7FFF, 0x8000), (0xFFFF, 0xFFCD))
IDS = (0, 1, 0xFF, 0x100, 0x12345678, 0x80000000, 0xFFFFFFFE)
CHATS = (("hello", ""), ("a", ""), ("hi there", "Bob"), ("x", "A"), ("to fifteen", "ABCDEFGHIJKLMNO"),
         ("m" * 254, ""), ("m" * 255, ""), ("w" * 255, "ABCDEFGHIJKLMNO"), ("@Bob typed", "Al"))
MUTATIONS = ("spot-swapped", "spot-left-right", "unit-type-id-swapped", "stand-ignored", "stand-inverted", "reach-51",
             "use-swapped", "belt-flag-last", "page-first", "npc-swapped", "object-order", "object-player-id",
             "position-swapped", "chat-target-first", "chat-language-type", "short-taken")
mutation = None


def mut(name):
    """True while the reading carries the deliberate defect `name` (--mutation-check)."""
    return mutation == name


def check(got, want, what):
    """Mismatch unless they're equal."""
    require(got == want, f"{what}: game.exe {got}, read as {want}")


class Rig:
    """One game.exe with a player and a target unit, everything the handlers end in logged."""

    def __init__(self):
        """Lay out the units and hook the callees."""
        self.w = mw.World()
        self.m = self.w.m
        self.game, self.data, self.row = self.m.alloc(0x200), self.m.alloc(0x200), self.m.alloc(0x40)
        self.player, self.player_path = self.m.alloc(0x100), self.m.alloc(0x40)
        self.target, self.target_path = self.m.alloc(0x100), self.m.alloc(0x40)
        self.name = self.m.put(b"Speaker\0")
        self.m.w32(self.game + 0xA8, GAME_FRAME)
        self.m.w32(self.player + 0xC, 0x4321)
        self.m.w32(self.player + 0x2C, self.player_path)
        self.m.w32(self.target + 0x2C, self.target_path)
        self.w.write(self.row + 0xD, b"\xff")
        self.chat = None
        self.distance = 0
        for address, nstack, value in (
                (0x62_21A0, 1, self.data), (0x55_31C0, 1, 0x7000), (0x53_BC10, 5, 0), (0x62_0190, 1, 0x1EF7),
                (0x62_01D0, 1, 0x4167), (0x62_53B0, 3, 0), (0x62_7260, 4, 0), (0x62_0BB0, 1, 1), (0x61_A1B0, 1, 1),
                (0x64_27F0, 1, 0), (0x61_AB00, 1, 1), (0x56_78A0, 1, 1), (0x54_90E0, 2, 0),
                (0x54_9150, 2, 0), (0x54_92F0, 2, 0), (0x55_7FF0, 1, 0), (0x45_1F80, 0, self.row), (0x64_8730, 1, 0),
                (0x54_0E60, 2, 0), (0x54_17D0, 4, 0), (0x53_8830, 0, self.name), (0x62_5480, 3, 9)):
            self.m.hook(address, lambda _c, answer=value: answer, nstack)
        self.busy = 0   # FUN_00535060: 1 with an item in hand
        self.m.hook(0x53_5060, lambda _c: self.busy, 0)
        self.m.hook(0x64_1530, lambda _c: self.distance, 2)
        self.w.logger(0x55_2F60, 1, "unit", ret=self.target, regs=("edx",))
        self.w.logger(0x54_9AD0, 3, "at", regs=("eax",))
        self.w.logger(0x54_9BA0, 4, "on", regs=("eax",))
        self.w.logger(0x62_8280, 2, "page")
        self.w.logger(0x56_0200, 8, "put", ret=1, regs=())
        self.w.logger(0x55_E170, 4, "use", ret=1, regs=("edx",))
        self.w.logger(0x56_2390, 5, "belt", ret=1, regs=("edx",))
        self.w.logger(0x57_9D60, 3, "npc", regs=("edx",))
        self.w.logger(0x58_52E0, 3, "object", regs=("edx",))
        self.w.logger(0x58_EC00, 1, "order", regs=("ecx", "edx"))
        self.m.hook(0x52_DED0, self.hear, 1)
        self.m.hook(0x53_C750, lambda _c: 0, 0)
        self.m.hook(0x53_C850, lambda _c: 0, 0)

    def hear(self, current):
        """The walk over the clients: keep the S->C 0x26 and the target name its callback would get."""
        record, packet, _speaker = self.w.read_words(current.arg(0), 3)
        self.chat = (current.read(record, 0x11A), current.cstr(packet + 0x103))
        return 0

    def stand(self, kind, player_spot, target_spot):
        """Both units' places; `kind` the target's unit type (2 and 5 keep theirs as dwords)."""
        self.m.w32(self.target, kind)
        for path, (x, y) in ((self.player_path, player_spot), (self.target_path, target_spot)):
            self.w.write(path, struct.pack("<HHHHII", 0, x, 0, y, 0, 0))
        if kind in (2, 4, 5):
            self.w.write(self.target_path + 0xC, struct.pack("<II", *target_spot))

    def send(self, handler, packet):
        """The handler's answer and what it did."""
        value = self.w.run(handler, self.m.put(packet), len(packet), ecx=self.game, edx=self.player, nstack=2)
        return value, [entry for entry in self.w.log if entry[0] != "unit"], [entry for entry in self.w.log if entry[0] == "unit"]


def reach_cases(place):
    """(player's place, taken) round `place`: on it, and 50 and 51 off on each axis, where that stays a word."""
    x, y = place
    for dx, dy in ((0, 0), (REACH, REACH), (-REACH, REACH), (REACH + 1, 0), (0, REACH + 1), (-REACH - 1, 0), (0, -REACH - 1)):
        if 0 <= x + dx <= 0xFFFF and 0 <= y + dy <= 0xFFFF:
            yield (x + dx, y + dy), max(abs(dx), abs(dy)) <= (REACH + 1 if mut("reach-51") else REACH)


def taken(rig, handler, packet, kind, place, want, what, reach=True):
    """The handler takes `packet` as `want`, only in reach of `place`, and only at its own length."""
    count = 0
    for spot, close in reach_cases(place) if reach else ((place, True),):
        rig.stand(kind, spot, place)
        value, did, _looked = rig.send(handler, packet)
        check((value, did), (0, want) if close else (1, []), f"{what} from {spot}")
        count += 1
    rig.stand(kind, place, place)
    for wrong in (packet[:-1], packet + b"\0"):
        value, did, _looked = rig.send(handler, wrong)
        check((value, did), (0 if mut("short-taken") else 3, []), f"{what}, {len(wrong)} bytes")
        count += 1
    return count


def spots(rig, rows):
    """0x05 / 0x0c."""
    count = 0
    for left, opcode, handler, skill in ((1, 0x05, 0x549D00, 0x1EF7), (0, 0x0C, 0x549FC0, 0x4167)):
        for x, y in SPOTS:
            packet = struct.pack("<BHH", opcode, x, y)
            want = (y, x) if mut("spot-swapped") else (x, y)
            hand = 0x1EF7 + 0x4167 - skill if mut("spot-left-right") else skill
            count += taken(rig, handler, packet, 1, (x, y), [("at", hand, rig.game, *want)], f"0x{opcode:02x} {x}, {y}")
            rows.append((opcode, (left, x, y), packet, "", ""))
    return count


def units(rig, rows):
    """0x06 / 0x07 / 0x0d / 0x0e."""
    count = 0
    for left, stand, opcode, handler, skill in ((1, 0, 0x06, 0x549D80, 0x1EF7), (1, 1, 0x07, 0x549E00, 0x1EF7),
                                                (0, 0, 0x0D, 0x54A040, 0x4167), (0, 1, 0x0E, 0x54A0C0, 0x4167)):
        for kind in (0, 1, 2, 4, 5):
            for unit in IDS:
                packet = struct.pack("<BII", opcode, kind, unit)
                walk = 1 if mut("stand-ignored") else stand if mut("stand-inverted") else 1 - stand
                want = (unit, kind) if mut("unit-type-id-swapped") else (kind, unit)
                count += taken(rig, handler, packet, kind, (200, 300), [("on", skill, rig.game, *want, walk)],
                               f"0x{opcode:02x} {kind}, {unit:#x}")
                rows.append((opcode, (left, kind, unit, stand), packet, "", ""))
        value, did, _looked = rig.send(handler, struct.pack("<BII", opcode, 6, 1))
        check((value, did), (2, []), f"0x{opcode:02x} type 6")
        count += 1
    return count


def without_out(did):
    """The log with the out pointer (the use calls' fourth stack argument) dropped."""
    return [entry[:5] + entry[6:] if entry[0] == "belt" else entry[:5] if entry[0] == "use" else entry for entry in did]


def items(rig, rows):
    """0x18, 0x20 and 0x26."""
    count = 0
    for unit in IDS:
        for x, y in SPOTS:                                            # 0x20: the place comes from the packet
            packet = struct.pack("<BIII", 0x20, unit, x, y)
            for spot, close in reach_cases((x, y)):
                rig.stand(1, spot, spot)
                value, did, _looked = rig.send(0x54B1E0, packet)
                want = [("use", rig.player, unit, *((y, x) if mut("use-swapped") else (x, y)))] if close else []
                check((value, without_out(did)), (0 if close else 1, want), f"0x20 {unit:#x} at {x}, {y} from {spot}")
                count += 1
            rows.append((0x20, (unit, x, y), packet, "", ""))
        for merc in (0, 1):                                           # 0x26: the player's own place
            packet = struct.pack("<BIII", 0x26, unit, merc, 0)
            rig.stand(1, (70, 80), (0, 0))
            value, did, _looked = rig.send(0x54B560, packet)
            flag = 0 if mut("belt-flag-last") else merc
            check((value, without_out(did)), (0, [("belt", rig.player, unit, 70, 80, flag)]), f"0x26 {unit:#x}, {merc}")
            check(rig.send(0x54B560, packet[:-1])[0], 3, "0x26 short")
            rows.append((0x26, (unit, merc), packet, "", ""))
            count += 2
        rig.busy = 1
        for page in (0, 2, 3, 4):
            for x, y in ((0, 0), (9, 3), (0x100, 0x7F)):
                packet = struct.pack("<BIIII", 0x18, unit, x, y, page)
                value, did, _looked = rig.send(0x54ABB0, packet)
                put = ("put", rig.game, rig.player, unit, *((page, x) if mut("page-first") else (x, y)), 0, 1, 0)
                check((value, [entry[-1:] if entry[0] == "page" else entry for entry in did]), (0, [(page,), put]), f"0x18 {unit:#x}")
                check(rig.send(0x54ABB0, packet[:-1])[0], 3, "0x18 short")
                rows.append((0x18, (unit, x, y, page), packet, "", ""))
                count += 2
        rig.busy = 0
    return count


def people(rig, rows):
    """0x38, 0x44 and 0x59."""
    count = 0
    for unit in IDS:
        for action, extra in ((1, 0), (2, 0), (3, 0x89ABCDEF), (0x100, 1)):
            packet = struct.pack("<BIII", 0x38, action, unit, extra)
            want = (unit, action) if mut("npc-swapped") else (action, unit)
            count += taken(rig, 0x54BCA0, packet, 1, (200, 300), [("npc", rig.player, *want, extra)], f"0x38 {action}, {unit:#x}")
            rows.append((0x38, (action, unit, extra), packet, "", ""))
        for item, action in ((0, 2), (0x55667788, 3)):
            packet = struct.pack("<BIIII", 0x44, 0x4321, unit, item, action)
            want = (item, unit) if mut("object-order") else (unit, item)
            who = 0 if mut("object-player-id") else 0x4321
            count += taken(rig, 0x54C380, packet, 2, (200, 300), [("object", who, *want, action)], f"0x44 {unit:#x}, {item:#x}")
            rows.append((0x44, (0x4321, unit, item, action), packet, "", ""))
        for x, y in SPOTS:
            packet = struct.pack("<BIIII", 0x59, 1, unit, x, y)
            goal = (y, x) if mut("position-swapped") else (x, y)
            orders = [("order", rig.target, 1, 0x28), ("order", rig.target, 2, goal[0]), ("order", rig.target, 3, goal[1])]
            for rig.distance in (0, 50, 51):
                value, did, looked = rig.send(0x54CA10, packet)
                check((value, did, looked), (0, orders, [("unit", 1, unit)]) if rig.distance <= 50 else (1, [], [("unit", 1, unit)]),
                      f"0x59 {unit:#x} at {x}, {y}, {rig.distance} off")
                count += 1
            rig.distance = 0
            check(rig.send(0x54CA10, packet[:-1])[0], 3, "0x59 short")
            rows.append((0x59, (1, unit, x, y), packet, "", ""))
    return count


def chat(rig, rows):
    """0x15: the S->C 0x26 it makes: type 1, or 2 with a target; the language, level, name and message."""
    count = 0
    for message, target in CHATS:
        for language in (0, 7):
            packet = bytes([0x15, 2 if target else 1, language]) + message.encode() + b"\0" + target.encode() + b"\0\0"
            rig.chat = None
            check(rig.send(0x54A5D0, packet)[0], 0, "0x15")
            require(rig.chat is not None, "0x15 reached nobody")
            line, name = rig.chat
            name = name if isinstance(name, bytes) else name.encode()
            read = (line[0], line[1], line[2], line[9], line[10:18], line[0x1A:].split(b"\0")[0], name)
            kind = 2 if target else 1
            want = (0x26, kind, kind if mut("chat-language-type") else language, 9, b"Speaker\0", message.encode(), target.encode())
            if mut("chat-target-first"):
                want = (*want[:5], want[6], want[5])
            check(read, want, f"0x15 {message[:12]!r} to {target!r}")
            check(rig.send(0x54A5D0, packet[:len(message) + 4])[0], 2, "0x15 with no target's end")
            rows.append((0x15, (language,), packet, message, target))
            count += 2
    return count


def run_rows():
    """Run every check: the count and the rows for d2d's test."""
    rig, rows = Rig(), []
    return spots(rig, rows) + units(rig, rows) + items(rig, rows) + people(rig, rows) + chat(rig, rows), rows


def run_all():
    """The count alone (the harness's hook)."""
    return run_rows()[0]


if __name__ == "__main__":
    if "--cases" in sys.argv[1:]:
        print("// tools/emu/c2s_handlers.py --cases: opcode, values, the packet game.exe's handler reads them from, message, target")
        for opcode, values, packet, message, target in run_rows()[1]:
            numbers = ", ".join(f"{value:#x}" for value in (*values, 0, 0, 0, 0)[:4])
            print(f'{{ 0x{opcode:02x}, {{ {numbers} }}, "{packet.hex()}", "{message}", "{target}" }},')
        sys.exit()
    mw.drive(__doc__, sys.modules[__name__], run_all, "C->S packets read by game.exe's handlers")
