# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's packet decoders of GAME/SCmd.cpp that d2d has a version of, run in stock game.exe 1.14d.

    export D2_MPQ_DIR=/path/to/data
    .venv/bin/python scmd_client.py                       # check game.exe against the model
    .venv/bin/python scmd_client.py --mutation-check      # the check catches each mutant
    .venv/bin/python scmd_client.py --cases > ../../tests/scmd_client_cases.inc

# gaps-runs: 0045efa0 0045da90 0045dbe0 0045c620 0045c8b0

- FUN_0045efa0 (0xaa, ECX the packet), bit reader real, ItemStatCost replaced by the table below:
  every state it sets (FUN_004d9b20), stat it adds (FUN_004d9d70) and state it closes (FUN_004d9e60).
- FUN_0045da90 (0x95) and FUN_0045dbe0 (0x96), EAX the packet, ESI the record.
- FUN_0045c8b0 (0x01, ECX the packet), its setters stubbed.
- FUN_0045c620 (0xb3, ESI the packet): its buffer, its allocations and FUN_0045c520 (the write) stubbed.
"""
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

# stat: (ItemStatCost Send Bits, Send Param Bits, Signed); 67, 68, 93 and 96 are signed in 1.14d's table.
STATS = {0: (11, 0, 0), 31: (16, 0, 1), 67: (10, 0, 1), 68: (10, 0, 1), 93: (9, 0, 1), 96: (9, 0, 1),
         107: (6, 9, 0), 350: (9, 0, 0), 351: (8, 0, 0)}
STAT_ROWS = 359
READ_STATS = (67, 68, 93, 96, 350, 351)   # what d2d's StateStats keeps
MUTANTS = ("stats_unsigned", "level_is_skill", "x_is_stamina", "mana_is_life", "append_without_restart", "complete_early",
           "flags_from_difficulty")


class Fail(Exception):
    """A difference between game.exe and the model."""


def want(got, expected, what):
    """Raise when game.exe (got) differs from the model (expected)."""
    if got != expected:
        raise Fail(f"{what}: game.exe {got!r}, model {expected!r}")


class Bits:
    """An LSB-first bit writer, game.exe's packet order."""

    def __init__(self):
        """Start empty."""
        self.value, self.count = 0, 0

    def put(self, value, width):
        """Append the low `width` bits of `value`."""
        self.value |= (value & ((1 << width) - 1)) << self.count
        self.count += width

    def bytes(self):
        """The bytes, the last one zero-padded."""
        return self.value.to_bytes((self.count + 7) // 8, "little")


class Game:
    """game.exe with the hooks the decoders need."""

    def __init__(self):
        """Load it and hook what the handlers call outside their own reading."""
        self.e = e = emu.Emu()
        self.log, self.writes = [], []
        self.unit, self.asked = 0x1234, None
        reg = e.mu.reg_read
        def fatal(_e):
            """Fail at game.exe's fatal error."""
            raise Fail("game.exe reached its fatal error")
        e.hook(0x408A60, fatal, 0)

        def note(address, nstack, fn, value=0):
            """Hook `address` to run `fn` and return `value`."""
            def run(_e):
                """The hooked function."""
                fn()
                return value
            e.hook(address, run, nstack)

        def lookup():
            """FUN_00463990's id and type."""
            self.asked = (reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX))
        note(0x463990, 0, lookup, self.unit)
        note(0x4D9B20, 0, lambda: self.log.append(("set", reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX))))
        note(0x4D9E60, 0, lambda: self.log.append(("done", reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX))))
        note(0x4D9D70, 4, lambda: self.log.append(("stat", reg(UC_X86_REG_ECX), e.arg(0), e.arg(1), e.arg(2), e.arg(3))), 0x77)

        # ItemStatCost: the data tables' +0xbcc rows of 0x144 (+4 flags, bit 1 Signed; +8 bits; +9 param bits).
        tables, rows = e.alloc(0x2000), e.alloc(STAT_ROWS * 0x144)
        e.w32(0x744304, tables)
        e.w32(tables + 0xBCC, rows)
        e.w32(tables + 0xBD4, STAT_ROWS)
        for stat, (bits, param, signed) in STATS.items():
            e.mu.mem_write(rows + stat * 0x144 + 4, bytes([2 if signed else 0]))
            e.mu.mem_write(rows + stat * 0x144 + 8, bytes([bits, param]))
        self.packet = e.alloc(0x400)

        def alloc():
            """Storm's allocation, logged."""
            buffer = e.alloc(0x2000)
            self.log.append(("alloc", reg(UC_X86_REG_ECX)))
            return buffer
        e.hook(0x40B380, lambda _e: alloc(), 2)
        note(0x40B3C0, 2, lambda: self.log.append(("free",)))

        def write():
            """Keep what FUN_0045c520 would have written."""
            self.writes.append(e.read(e.r32(0x7A5224), e.r32(0x7A5228)))
        note(0x45C520, 0, write)

    def load(self, data):
        """Put a packet in emulated memory."""
        self.e.mu.mem_write(self.packet, data + bytes(16))
        return self.packet


def state_packet(rng, states):
    """A 0xaa packet: each state's id, whether it has stats, then (stat, param, value) until 0x1ff."""
    bits = Bits()
    for state, stats in states:
        bits.put(state, 8)
        bits.put(stats is not None, 1)
        if stats is not None:
            for stat, param, value in stats:
                width, param_width, _ = STATS[stat]
                bits.put(stat, 9)
                bits.put(param, param_width)
                bits.put(value, width)
            bits.put(0x1FF, 9)
    bits.put(0xFF, 8)
    body = bits.bytes()
    return bytes([0xAA, rng.randrange(2)]) + struct.pack("<I", rng.getrandbits(32)) + bytes([7 + len(body)]) + body


def state_text(states, mutant):
    """What d2d keeps of a snapshot: `state:velocity,attack rate,ias,frw,skill,level;` per state."""
    out = []
    for state, stats in states:
        kept = {67: 0, 68: 0, 93: 0, 96: 0, 350: -1, 351: 0}
        for stat, _, value in stats or ():
            width, _, signed = STATS[stat]
            value &= (1 << width) - 1
            if signed and mutant != "stats_unsigned" and value >> (width - 1):
                value -= 1 << width
            if stat in READ_STATS:
                kept[stat] = value
        if mutant == "level_is_skill":
            kept[351] = kept[350]
        out.append(f"{state}:" + ",".join(str(kept[stat]) for stat in READ_STATS) + ";")
    return "".join(out)


def snapshots(game, rng, mutant):
    """0xaa: the states and their stats."""
    e, out = game.e, []
    for index in range(80):
        states = []
        for state in rng.sample(range(0xBC), index % 5):
            chosen = [rng.choice(list(STATS)) for _ in range(rng.randrange(7))]
            stats = [(stat, rng.getrandbits(STATS[stat][1]), rng.getrandbits(STATS[stat][0])) for stat in chosen]
            states.append((state, stats if rng.random() < 0.75 else None))
        packet = state_packet(rng, states)
        game.log.clear()
        e.call(0x45EFA0, ecx=game.load(packet), limit=10_000_000)
        want(game.asked, (struct.unpack("<I", packet[2:6])[0], packet[1]), "0xaa unit")
        read, open_state = [], None
        for entry in game.log:
            want(entry[1], game.unit, "0xaa handed unit")
            if entry[0] == "set":
                open_state = entry[2]
                read.append((open_state, []))
            elif entry[0] == "stat":
                _, _, state, stat, value, param = entry
                want(state, open_state, "0xaa stat's state")
                read[-1][1].append((stat, param, value))
            else:
                want(entry[2], open_state, "0xaa closed state")
        sent = [(state, [(stat, param, value) for stat, param, value in stats or []]) for state, stats in states]
        # game.exe hands a signed stat's value on sign-extended, and the param sign-extended and cut to 16 bits.
        widened = []
        for state, stats in sent:
            row = []
            for stat, param, value in stats:
                width, param_width, signed = STATS[stat]
                if signed and value >> (width - 1):
                    value |= 0xFFFFFFFF << width
                if param_width and param >> (param_width - 1):   # FUN_00411030: the param is read signed
                    param |= 0xFFFFFFFF << param_width
                row.append((stat, param & 0xFFFF, value & 0xFFFFFFFF))
            widened.append((state, row))
        want(read, widened, "0xaa calls")
        out.append(("s", packet, state_text(states, mutant)))
    return out


def vitals(game, rng, mutant):
    """0x95 and 0x96: life, mana, stamina and the spot."""
    e, out = game.e, []
    record = e.alloc(0x20)
    for index in range(80):
        opcode = 0x95 if index % 2 else 0x96
        fields = [rng.getrandbits(15) for _ in range(3 if opcode == 0x95 else 1)]
        spot = [rng.getrandbits(16), rng.getrandbits(16)]
        bits = Bits()
        bits.put(opcode, 8)
        for value in fields:
            bits.put(value, 15)
        for value in spot:
            bits.put(value, 16)
        bits.put(rng.getrandbits(16), 16)
        size = 13 if opcode == 0x95 else 9
        packet = bits.bytes().ljust(size, b"\0")
        e.mu.mem_write(record, b"\xa7" * 0x20)
        e.call(0x45DA90 if opcode == 0x95 else 0x45DBE0, regs={"eax": game.load(packet), "esi": record}, limit=1_000_000)
        got = e.read(record + 1, 2 * (len(fields) + 2))
        want(list(struct.unpack(f"<{len(fields) + 2}H", got)), fields + spot, f"{opcode:#x} record")
        life, mana, stamina = (fields if opcode == 0x95 else ["-", "-", fields[0]])
        x, y = spot
        if mutant == "x_is_stamina":
            x = stamina
        if mutant == "mana_is_life":
            mana = life
        out.append(("v", packet, f"{life} {mana} {stamina} {x} {y}"))
    return out


def saves(game, rng, mutant):
    """0xb3: the save's chunks, joined until the total; game.exe writes and frees it there."""
    e, out = game.e, []
    for _ in range(24):
        total = rng.randrange(1, 600)
        data = bytes(rng.randrange(256) for _ in range(total))
        chunks, at = [], 0
        while at < total:
            size = min(rng.randrange(1, 256), total - at)
            if size == total - at and size > 1 and rng.random() < 0.5:
                size -= 1   # one byte short of the total: not yet written
            chunks.append((data[at:at + size], at == 0))
            at += size
        if len(chunks) > 1 and rng.random() < 0.4:   # a transfer begun and never finished: the next first chunk drops it
            chunks = chunks[:1] + chunks
        e.w32(0x7A5224, 0)
        e.w32(0x7A5228, 0)
        held = b""
        for chunk, first in chunks:
            packet = bytes([0xB3, len(chunk), int(first)]) + struct.pack("<I", total) + chunk
            game.writes.clear()
            e.mu.mem_write(game.packet, packet)
            e.call(0x45C620, regs={"esi": game.packet}, limit=1_000_000)
            held = chunk if first and mutant != "append_without_restart" else held + chunk
            done = len(held) >= total - (1 if mutant == "complete_early" else 0)
            expected = [held] if done else []
            want(game.writes, expected, "0xb3 write")
            out.append(("b", packet, held.hex() if done else "-"))
        want((e.r32(0x7A5224), e.r32(0x7A5228)), (0, 0), "0xb3 after the last chunk")
    return out


def flags(game, rng, mutant):
    """0x01: the difficulty (+1), the game's flags (+2), expansion (+6) and ladder (+7), each handed to its setter."""
    e, out = game.e, []
    seen = {}

    def setter(address, register):
        """Hook one of 0x01's setters to keep `register`."""
        def hooked(_e):
            """The hooked setter."""
            seen[address] = e.mu.reg_read(register)
            return 0
        e.hook(address, hooked, 0)
    for address in (0x44DC70, 0x44DC80, 0x44DC90, 0x47A9A0, 0x456970):
        setter(address, UC_X86_REG_ECX)
    for _ in range(12):
        packet = bytes([0x01] + [rng.randrange(256) for _ in range(7)])
        seen.clear()
        e.call(0x45C8B0, ecx=game.load(packet), limit=100_000)
        word = struct.unpack("<I", packet[2:6])[0]
        got = (seen[0x44DC70] & 0xFF, seen[0x44DC80] & 0xFF, seen[0x44DC90] & 0xFF, seen[0x47A9A0])
        want(got, (packet[1], packet[6], packet[7], word), "0x01 setters")
        want(0x456970 in seen, True, "0x01 last call")
        if mutant == "flags_from_difficulty":
            word = struct.unpack("<I", packet[1:5])[0]
        out.append(("g", packet, f"{packet[1]} {word}"))
    return out


def run(mutant=None):
    """The hooked function."""
    """Every handler's cases; raises Fail where game.exe and the model differ."""
    game, rng, cases = Game(), random.Random(29), []
    for handler in (snapshots, vitals, saves, flags):
        cases += handler(game, rng, mutant)
    return cases


def main():
    """Check, mutation-check or print the cases."""
    if sys.argv[1:] not in ([], ["--cases"], ["--mutation-check"]):
        print("usage: scmd_client.py [--cases | --mutation-check]", file=sys.stderr)
        return 2
    try:
        cases = run()
    except Fail as failure:
        print(f"FAIL {failure}")
        return 1
    if sys.argv[1:] == ["--cases"]:
        print("// Stock game.exe 1.14d, FUN_0045efa0 / FUN_0045da90 / FUN_0045dbe0 / FUN_0045c620 / FUN_0045c8b0;")
        print("// generated by tools/emu/scmd_client.py.")
        print("// { stat, send bits, send param bits }")
        print("constexpr int kStatRows = %d;" % STAT_ROWS)
        print("constexpr StatBits kStatBits[] = {")
        for stat, (bits, param, _) in STATS.items():
            print(f"    {{ {stat}, {bits}, {param} }},")
        print("};")
        print('// kind (s 0xaa, v 0x95 / 0x96, b 0xb3 in order, g 0x01), packet, what game.exe made of it')
        print("constexpr ClientCase kCases[] = {")
        for kind, packet, text in cases:
            print(f"    {{ '{kind}', \"{packet.hex()}\", \"{text}\" }},")
        print("};")
        return 0
    print(f"ok: {len(cases)} cases, game.exe as the model")
    if sys.argv[1:] == ["--mutation-check"]:
        missed = []
        for mutant in MUTANTS:
            try:
                run(mutant)
                # A mutant that only changes what is printed shows as cases that differ from game.exe's.
                if run(mutant) == cases:
                    missed.append(mutant)
            except Fail:
                pass
        if missed:
            print(f"FAIL mutants not caught: {', '.join(missed)}")
            return 1
        print(f"ok: {len(MUTANTS)} mutants caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
