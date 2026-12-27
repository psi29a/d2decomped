# SPDX-License-Identifier: GPL-3.0-or-later
"""Six of SCmd.cpp's senders about a unit (GAME/SCmd.cpp) in game.exe.

    export D2_MPQ_DIR=/path/to/d2
    uv run python scmd_unit_sends.py
    uv run python scmd_unit_sends.py --mutation-check
    uv run python scmd_unit_sends.py --freeze ../../tests/scmd_life_percent_cases.inc

FUN_0053c230 (0x18, the own player's life, mana and position; its bit writer
runs, and so does the client's unpacker FUN_0045d900), FUN_0053cdf0 (0x7f and
0x90, a unit's life percent and place; its FUN_00621f20 runs), FUN_0053cef0
(0x9d, an item a unit holds), FUN_0053d6d0 (7 bytes), FUN_0053d740 (15 bytes)
and FUN_0053d940 (0x61). The queue FUN_0053b280 is hooked and keeps the bytes;
the unit reads under FUN_0053cdf0 and FUN_0053cef0 are hooked, so their
answers aren't claimed. No MPQ data is read. --freeze writes the life percents
tests/game/test_scmd_life_percent.cpp checks d2d's party rows against.
"""
# gaps-runs: 0x53c230 0x53cdf0 0x53cef0 0x53d6d0 0x53d740 0x53d940 0x621f20
import itertools
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX

LIMIT = 100000
MUTANTS = ("life_width", "percent_unclamped", "far_near", "item_header", "result_swap")


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"scmd_unit_sends: {what}")


class Game:
    """game.exe with a client, a unit, a player and an item."""

    def __init__(self, exe=None):
        """Plant the units and hook the queue and the unit reads."""
        e = self.e = emu.Emu(exe=exe)
        self.client, self.player, self.unit, self.item = (e.alloc(0x100) for _ in range(4))
        self.buf, self.out = e.alloc(0x200), e.alloc(0x40)
        self.sent, self.log, self.case = [], [], {}
        reg = e.mu.reg_read

        def queue(_):
            """FUN_0053b280(bytes, length), the client in EDI."""
            need(reg(UC_X86_REG_EDI) == self.client, "queue client")
            self.sent.append(e.read(e.arg(0), e.arg(1)))
            return 0

        def known(_):
            """FUN_0053cd80(area): the player in ECX, the percent in EDX, the unit in EAX."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EAX)) == (self.player, self.unit), "change test units")
            self.log.append(("changed?", reg(UC_X86_REG_EDX), e.arg(0)))
            return int(self.case["changed"])

        def pack(_):
            """FUN_006313e0(item, buffer, 0xf4, 0, 0, flag): the item's bits."""
            need((e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (self.item, 0xF4, 0, 0), "pack args")
            self.log.append(("pack", e.arg(5)))
            e.mu.mem_write(e.arg(1), bytes(range(self.case["bits"])))
            return self.case["bits"]

        e.hook(0x53B280, queue, 2)
        e.hook(0x625480, lambda _: self.case["life"], 3)
        e.hook(0x625D10, lambda _: self.case["most"], 1)
        e.hook(0x620BB0, lambda _: e.arg(0), 1)
        e.hook(0x61A1B0, lambda _: self.case["area"], 1)
        e.hook(0x537860, lambda _: self.player, 2)
        e.hook(0x53CD80, known, 1)
        e.hook(0x6416D0, lambda _: self.case["apart"], 2)
        e.hook(0x45ADF0, lambda _: self.case["x"], 0)
        e.hook(0x45AE20, lambda _: self.case["y"], 0)
        e.hook(0x623D60, lambda _: 0x2B, 2)
        e.hook(0x628110, lambda _: self.log.append(("flags",)) or 0x1234, 1)
        e.hook(0x6280D0, lambda _: self.log.append(("set_flag", e.arg(1), e.arg(2))) or 0, 3)
        e.hook(0x6313E0, pack, 6)
        e.hook(0x53EA50, lambda _: self.log.append(("contents", reg(UC_X86_REG_ECX) == self.client,
                                                    reg(UC_X86_REG_EDX) == self.item, e.arg(0))) or 0, 1)

    def send(self, addr, *args, edx=0, case=None):
        """Call a sender with the client in ECX: the packets it queued."""
        self.sent, self.log, self.case = [], [], case or {}
        self.e.call(addr, *args, ecx=self.client, edx=edx, limit=LIMIT)
        return self.sent

    def life_position(self, values):
        """FUN_0053c230: life in DX, the eight others on the stack; then the client's unpacker."""
        packet = self.send(0x53C230, *values[1:], edx=values[0])[0]
        self.e.mu.mem_write(self.buf, packet)
        self.e.call(0x45D900, regs={"eax": self.buf, "esi": self.out}, limit=LIMIT)
        return packet, struct.unpack("<BHHHBBHHBB", self.e.read(self.out, 15))

    def unit_life(self, case):
        """FUN_0053cdf0(client, unit): the packets and the change test's arguments."""
        self.e.w32(self.unit, case["type"])
        self.e.w32(self.unit + 0xC, 0xABCD)
        return self.send(0x53CDF0, edx=self.unit, case=case), list(self.log)

    def percent(self, life, most):
        """FUN_00621f20(unit) with the two stats."""
        self.case = dict(life=life, most=most)
        return struct.unpack("<i", struct.pack("<I", self.e.call(0x621F20, self.unit, limit=LIMIT)))[0]

    def item_owned(self, case):
        """FUN_0053cef0(client, owner; item, action, flag bit, pack flag)."""
        self.e.w32(self.unit, 0)
        self.e.w32(self.unit + 0xC, 0x11223344)
        self.e.w32(self.item + 0xC, 0x55667788)
        owner = self.unit if case["owner"] else 0
        return self.send(0x53CEF0, self.item, case["action"], 0x20, 1, edx=owner, case=case), list(self.log)


# ---- the readings -----------------------------------------------------
def life_bits(values, mutant):
    """0x18 as the bit writer lays it: the fields LSB first."""
    widths = (8, 15, 15, 15, 7, 7, 16, 16, 8, 8)
    if mutant == "life_width":
        widths = (8, 16, 14, 15, 7, 7, 16, 16, 8, 8)
    word, at = 0, 0
    for value, width in zip((0x18,) + tuple(values), widths):
        word |= (value & ((1 << width) - 1)) << at
        at += width
    return word.to_bytes((at + 7) // 8, "little"), (0x18,) + tuple(v & ((1 << w) - 1) for v, w in zip(values, widths[1:]))


def percent_model(life, most):
    """(stat 6 >> 8) x 100 / (max >> 8), towards zero; 0 with no whole max."""
    points = most >> 8
    return int((life >> 8) * 100 / points) if points else 0


def unit_model(case, mutant):
    """0x7f when the change test says so; then 0x90 for a player more than 50 away."""
    percent = percent_model(case["life"], case["most"])
    word = percent if mutant == "percent_unclamped" else min(percent, 0xFFFF)
    player = case["type"] == 0
    sent = []
    if case["changed"]:
        sent.append(struct.pack("<BBHIH", 0x7F, player, word & 0xFFFF, 0xABCD, case["area"]))
    if player and case["apart"] > (60 if mutant == "far_near" else 50):
        sent.append(struct.pack("<BIII", 0x90, 0xABCD, case["x"], case["y"]))
    return sent, [("changed?", percent, case["area"])]


def item_model(case, mutant):
    """0x9d: action, size, category, item id, owner type and id, then the item's bits."""
    bits = bytes(range(case["bits"]))
    size = 13 + len(bits)
    owner_type, owner_id = (0, 0x11223344) if case["owner"] else (6, 0xFFFFFFFF)
    if mutant == "item_header":
        owner_type = 0
    packet = struct.pack("<BBBBIBI", 0x9D, case["action"], size, 0x2B, 0x55667788, owner_type, owner_id) + bits
    log = [("flags",), ("set_flag", 0x20, 1), ("pack", 1), ("set_flag", 0xFFFFFFFF, 0), ("set_flag", 0x1234, 1),
           ("contents", True, True, 0x20)]
    return [packet], log


def run(game, mutant=""):
    """Every sender against its reading: the case count."""
    count = 0
    random.seed(0)
    for _ in range(300):
        values = [random.getrandbits(w) for w in (15, 15, 15, 7, 7, 16, 16, 8, 8)]
        packet, fields = game.life_position(values)
        want, want_fields = life_bits(values, mutant)
        need((packet, fields) == (want, want_fields), f"0x18 {values}: {packet.hex()} {fields}")
        count += 1
    for kind, changed, apart, life, most in itertools.product(
            (0, 1), (False, True), (0, 50, 51, 55, 200), (0, 255, 256, 25600, 0x7FFF00), (0, 255, 256, 25600)):
        case = dict(type=kind, changed=changed, apart=apart, life=life, most=most, area=0x1234, x=5000, y=6000)
        got, want = game.unit_life(case), unit_model(case, mutant)
        need(got == want, f"unit {case}: game {got}, reading {want}")
        count += 1
    for owner, action, bits in itertools.product((False, True), (0x13, 0x15), (0, 1, 100, 239)):
        case = dict(owner=owner, action=action, bits=bits)
        got, want = game.item_owned(case), item_model(case, mutant)
        need(got == want, f"item {case}: game {got}, reading {want}")
        count += 1
    for ident, byte, word in itertools.product((0x62, 0x11), (0, 1, 0xFF), (0, 7, 0x89ABCDEF)):
        packet = game.send(0x53D6D0, byte, word, 0, edx=ident)[0]
        need(packet[:6] == struct.pack("<BBI", ident, byte, word), f"7 bytes {ident} {byte} {word}: {packet.hex()}")
        need(len(packet) == 7, "7 bytes length")
        count += 1
    for first, second, third, fourth in itertools.product((0, 9), (0, 0x12345678), (0xFFFFFFFF, 3), (2, 0xE)):
        packet = game.send(0x53D740, first, second, third, fourth, edx=0x2A)[0]
        at_7, at_b = (second, third) if mutant == "result_swap" else (third, second)
        need((len(packet), packet[:3], packet[7:]) == (15, bytes((0x2A, fourth, first)), struct.pack("<II", at_7, at_b)),
             f"15 bytes {first} {second} {third} {fourth}: {packet.hex()}")
        count += 1
    for number in (0, 1, 7, 0xFF):
        need(game.send(0x53D940, edx=number) == [bytes((0x61, number))], f"0x61 {number}")
        count += 1
    return count


def freeze(game, path):
    """game.exe's life percents as C++ rows."""
    lines = ["// Made by tools/emu/scmd_unit_sends.py --freeze: game.exe's answers.",
             "// kLifeRows: life and max life (8.8), and FUN_00621f20's percent (S->C 0x7f's).",
             "inline constexpr int kLifeRows[][3] = {"]
    for life, most in itertools.product((0, 255, 256, 1000, 2560, 25600, 38400), (0, 255, 256, 1000, 2560, 25600, 51455)):
        lines.append(f"    {{ {life}, {most}, {game.percent(life, most)} }},")
    lines.append("};")
    with open(path, "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")


def main():
    """Run the readings against game.exe, the mutants against it, or freeze the answers."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    game = Game(exe)
    if args[:1] == ["--freeze"] and len(args) == 2:
        freeze(game, args[1])
    elif args == ["--mutation-check"]:
        print(f"ok: {run(game)} cases")
        for mutant in MUTANTS:
            try:
                run(game, mutant)
            except SystemExit:
                print(f"caught: {mutant}")
                continue
            raise SystemExit(f"scmd_unit_sends: mutant {mutant} was not caught")
    elif not args:
        print(f"ok: {run(game)} cases, game.exe as read")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
