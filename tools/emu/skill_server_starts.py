# SPDX-License-Identifier: GPL-3.0-or-later
"""Run server skill functions of game.exe 1.14d against models of their disassembly.

Usage: uv run python skill_server_starts.py --exe /path/to/Game.exe [--mutation-check]

- FUN_005da8f0, srvstfunc 5 (Jab): a skill id inside the Skills table, then
  whether the caster has a target (FUN_00553540(game, unit)).
- FUN_005db020, srvstfunc 10 (Lightning Strike): the selected skill node
  (FUN_00620250) and a target; a zeroed 0x70-byte record, its +4 the to-hit
  roll FUN_0057ec10(target, 0, 0); on a hit (bit 0) +0x1c = min + rand(max - min)
  on the caster's seed (FUN_00644d50 / FUN_00644e40 with flag 1, FUN_0045c3e0
  with ECX unit + 0x20), +0xc = calc1 (+0x138), and with an EType (+0x1dc),
  +0x68 = calc4 (+0x144) and, when that is above 0, +0x65 = the EType. Then
  FUN_0057dbf0(target, record, HitClass +0x1a5 or 0x80) and 1, hit or miss.
- FUN_005c9220, srvstfunc 14 (Hydra): the caster's room (FUN_00620bb0), the
  target point (FUN_0056d2c0), the point's room from the caster's
  (FUN_00463740(ECX room, EDX x, y)) and that room not a town's (FUN_0061ab00).
- FUN_005c9640, srvdofunc 19 (Inferno, Arctic Blast): with a skill inside the
  table and its srvmissilea (+0x48, signed) inside Missiles.txt (+0xb6c),
  FUN_005c8ca0(skill, level, missile) with ECX / EDX passed on, its answer
  returned; else 0.
- FUN_005c91c0, srvstfunc 13 (Thunder Storm): with a skill inside the table,
  the unit's node for it (FUN_006439f0(ECX unit, EDX skill)); with one,
  skill_set_18(node, -1), skill_set_1c(node, 1) and 1; else 0.

Every callee is hooked and logged; the checks cover return values, call order,
arguments and the record handed to FUN_0057dbf0, not d2d parity (d2d's side:
components/game/world/commands.cpp, fight/strike.cpp skill_swing,
fight/summons.cpp cast_summon, fight/missiles.cpp breath_do, fight/tick.cpp cast).
No MPQs, network, native game processes or OS input are used.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = '631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf'
MUTATION = None
M32 = 0xFFFFFFFF
ROW = 0x23C
CASES = 2000
# gaps-runs: 005da8f0 005db020 005c9220 005c9640 005c91c0


def equal(actual, expected, label):
    """Reject a mismatch with enough context to reproduce the case."""
    if actual != expected:
        raise AssertionError(f'{label}: {actual!r} != {expected!r}')


def s16(value):
    """A word read as signed."""
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def s32(value):
    """A dword read as signed."""
    value &= M32
    return value - 0x100000000 if value & 0x80000000 else value


class Rig:
    """game.exe in Unicorn with the callees scripted and logged."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        self.log = []
        self.answers = {}
        self.record = None
        self.rows = self.machine.alloc(ROW * 4)
        self.table = self.machine.alloc(0xBA4)
        self.machine.w32(0x744304, self.table)
        for addr, nargs in ((0x553540, 2), (0x620250, 1), (0x57EC10, 3), (0x644D50, 4), (0x644E40, 4), (0x45C3E0, 0),
                            (0x646CA0, 4), (0x620BB0, 1), (0x463740, 1), (0x61AB00, 1), (0x5C8CA0, 3),
                            (0x6439F0, 0), (0x644560, 2), (0x6445A0, 2)):
            self.machine.hook(addr, self.stub(addr, nargs), nargs)
        self.machine.hook(0x57DBF0, self.apply, 3)
        self.machine.hook(0x56D2C0, self.target_point, 2)

    def stub(self, addr, nargs):
        """A hook logging (addr, ECX, EDX, stack args) and answering from self.answers."""
        def record(machine):
            args = tuple(machine.arg(index) for index in range(nargs))
            self.log.append((addr, machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX), args))
            answer = self.answers.get(addr, 0)
            return answer(args) if callable(answer) else answer
        return record

    def apply(self, machine):
        """FUN_0057dbf0: log its target and HitClass byte, keep a copy of the record."""
        self.record = machine.read(machine.arg(1), 0x70)
        self.log.append((0x57DBF0, machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX),
                         (machine.arg(0), machine.arg(2) & 0xFF)))
        return 0

    def target_point(self, machine):
        """FUN_0056d2c0(game, unit, &x, &y): the scripted point, and whether it's there."""
        x_out, y_out = machine.arg(0), machine.arg(1)
        found, x, y = self.answers.get(0x56D2C0, (0, 0, 0))
        machine.w32(x_out, x)
        machine.w32(y_out, y)
        self.log.append((0x56D2C0, machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX), ()))
        return found

    def tables(self, count, base, missiles):
        """The Skills count (+0xba0), base (+0xb98) and Missiles.txt count (+0xb6c)."""
        self.machine.w32(self.table + 0xBA0, count)
        self.machine.w32(self.table + 0xB98, base)
        self.machine.w32(self.table + 0xB6C, missiles)

    def run(self, addr, *args, ecx=0, edx=0):
        """A bounded call; the return address and the callee's stack cleanup are checked."""
        self.log.clear()
        self.record = None
        result = self.machine.call(addr, *args, ecx=ecx, edx=edx, limit=100_000)
        equal(self.machine.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC, 'return address')
        equal(self.machine.mu.reg_read(UC_X86_REG_ESP), emu.STACK + emu.STACK_SIZE - 0x1000, 'stack cleanup')
        return result


def skill_case(rig, rng):
    """A random Skills table (count, base, row bytes) and a skill id; returns (id, row address or None)."""
    count = rng.choice((0, 1, 2, 4, -1, 0x7FFFFFFF))
    base = rig.rows
    if rng.random() < 0.05:
        base, count = 0, 1                           # a null base: only row 0 is in range, and its address is null
    rig.machine.mu.mem_write(rig.rows, bytes(rng.getrandbits(8) for _ in range(ROW * 4)))
    rig.tables(count & M32, base, rng.choice((0, 1, 50, 400, 0x7FFF)))
    skill = rng.choice((0, 1, 2, 3, -1, -2, count, rng.getrandbits(32)))
    valid = 0 <= s32(skill) < s32(count) and base != 0
    if valid and s32(count) > 4:
        skill = rng.randrange(4)                     # keep the row inside the arena
    return skill & M32, (rig.rows + ROW * s32(skill)) if valid else None


def jab(rig, rng):
    """FUN_005da8f0: only the id check, then whether there's a target."""
    for _ in range(CASES):
        skill, row = skill_case(rig, rng)
        target = rng.choice((0, 0x1234, 0x80000000))
        rig.answers = {0x553540: target}
        game, unit = rng.getrandbits(32), rng.getrandbits(32)
        got = rig.run(0x5DA8F0, skill, rng.getrandbits(32), ecx=game, edx=unit)
        equal([(entry[0], entry[3]) for entry in rig.log], [(0x553540, (game, unit))] if row else [], 'jab calls')
        equal(got, int(bool(row) and target != 0) if MUTATION != 'jab-any' else int(bool(row)), 'jab result')
    return CASES


def lightning_strike(rig, rng):
    """FUN_005db020: the record built from the to-hit roll, the element, calc1 and calc4."""
    for _ in range(CASES):
        skill, row = skill_case(rig, rng)
        node, target = rng.choice((0, 0x5000)), rng.choice((0, 0x6000))
        roll = rng.getrandbits(16)
        lo, hi, draw = rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)
        calcs = {}

        def calc(args, calcs=calcs):
            calcs.setdefault(args[1], rng.choice((0, 5, -3, rng.getrandbits(32))) & M32)
            return calcs[args[1]]
        rig.answers = {0x620250: node, 0x553540: target, 0x57EC10: roll, 0x644D50: lo, 0x644E40: hi, 0x45C3E0: draw, 0x646CA0: calc}
        game, unit, level = rng.getrandbits(32), rng.getrandbits(31), rng.getrandbits(32)
        got = rig.run(0x5DB020, skill, level, ecx=game, edx=unit)
        calls = [(entry[0], entry[3]) for entry in rig.log]
        if not row or not node or not target:
            equal(got, 0, 'lightning strike refusal')
            refused = [(0x620250, (unit,)), (0x553540, (game, unit))][:0 if not row else 1 if not node else 2]
            equal(calls, refused, 'lightning strike refusal calls')
            continue
        equal(got, 1, 'lightning strike result')
        raw = rig.machine.read(row, ROW)                 # the whole row: every offset read below is under ROW

        def word(off, raw=raw):
            return struct.unpack_from('<I', raw, off)[0]
        expected = bytearray(0x70)
        struct.pack_into('<H', expected, 4, roll)
        order = [(0x620250, (unit,)), (0x553540, (game, unit)), (0x57EC10, (target, 0, 0))]
        roll_call = next(entry for entry in rig.log if entry[0] == 0x57EC10)
        equal((roll_call[1], roll_call[2]), (game, unit), 'to-hit roll registers')
        if roll & 1:
            order += [(0x644D50, (unit, skill, level, 1)), (0x644E40, (unit, skill, level, 1)), (0x45C3E0, ()),
                      (0x646CA0, (unit, word(0x138), skill, level))]
            seed_call = next(entry for entry in rig.log if entry[0] == 0x45C3E0)
            equal((seed_call[1], seed_call[2]), ((unit + 0x20) & M32, (hi - lo) & M32), 'element draw')
            struct.pack_into('<I', expected, 0x1C, (draw + lo) & M32 if MUTATION != 'ls-max' else (draw + hi) & M32)
            struct.pack_into('<I', expected, 0xC, calcs[word(0x138)])
            if raw[0x1DC]:
                order.append((0x646CA0, (unit, word(0x144), skill, level)))
                conv = calcs[word(0x144)]
                struct.pack_into('<I', expected, 0x68, conv)    # stored before its test (0x5db104)
                if s32(conv) > 0:
                    expected[0x65] = raw[0x1DC]
        order.append((0x57DBF0, (target, raw[0x1A5] or 0x80)))
        equal(calls, order, 'lightning strike calls')
        equal(rig.log[-1][1:3], (game, unit), 'lightning strike apply registers')
        equal(rig.record, bytes(expected), 'lightning strike record')
    return CASES


def hydra(rig, rng):
    """FUN_005c9220: the caster's room, the point, its room from the caster's, not a town."""
    for _ in range(CASES):
        room, found, point_room, town = (rng.choice((0, 0x7000)), rng.choice((0, 1)), rng.choice((0, 0x7100)), rng.choice((0, 1, 7)))
        x, y = rng.getrandbits(32), rng.getrandbits(32)
        rig.answers = {0x620BB0: room, 0x56D2C0: (found, x, y), 0x463740: point_room, 0x61AB00: town}
        game, unit = rng.getrandbits(32), rng.getrandbits(32)
        got = rig.run(0x5C9220, rng.getrandbits(32), rng.getrandbits(32), ecx=game, edx=unit)
        order = [0x620BB0]
        if room:
            order.append(0x56D2C0)
            if found:
                order.append(0x463740)
                if point_room:
                    order.append(0x61AB00)
        equal([entry[0] for entry in rig.log], order, 'hydra call order')
        fastcalls = {0x56D2C0: (game, unit), 0x463740: (room, x)}
        stacks = {0x620BB0: (unit if MUTATION != 'hydra-unit' else game,), 0x463740: (y,), 0x61AB00: (point_room if MUTATION != 'hydra-room' else room,)}
        if MUTATION == 'hydra-point':
            fastcalls[0x56D2C0] = (unit, game)
        for addr, ecx, edx, args in rig.log:
            equal((ecx, edx), fastcalls.get(addr, (ecx, edx)), f'hydra {addr:x} registers')
            equal(args, stacks.get(addr, ()), f'hydra {addr:x} args')
        open_point = room and found and point_room and (town == 0 or MUTATION == 'hydra-town')
        equal(got, int(bool(open_point)), 'hydra result')
    return CASES


def inferno_slot(rig, rng):
    """FUN_005c9640: srvmissilea inside Missiles.txt, then FUN_005c8ca0's answer."""
    for _ in range(CASES):
        skill, row = skill_case(rig, rng)
        answer = rng.getrandbits(32)
        rig.answers = {0x5C8CA0: answer}
        game, unit, level = rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)
        got = rig.run(0x5C9640, skill, level, ecx=game, edx=unit)
        missiles = s32(rig.machine.r32(rig.table + 0xB6C))
        missile = s16(struct.unpack_from('<H', rig.machine.read(row, 0x4A), 0x48)[0]) if row else -1   # 0x4a bytes: the word at 0x48 fits
        runs = row is not None and 0 <= missile < missiles if MUTATION != 'inferno-bound' else row is not None and 0 <= missile
        if runs:
            equal(rig.log, [(0x5C8CA0, game, unit, (skill, level, missile & M32))], 'inferno slot call')
            equal(got, answer, 'inferno slot result')
        else:
            equal(rig.log, [], 'inferno slot no call')
            equal(got, 0, 'inferno slot refusal')
    return CASES


def thunder_storm(rig, rng):
    """FUN_005c91c0: the unit's node for the skill gets +0x18 = -1 and +0x1c = 1."""
    for _ in range(CASES):
        skill, row = skill_case(rig, rng)
        node = rng.choice((0, 0x9000))
        rig.answers = {0x6439F0: node}
        game, unit = rng.getrandbits(32), rng.getrandbits(32)
        got = rig.run(0x5C91C0, skill, rng.getrandbits(32), ecx=game, edx=unit)
        expected = []
        if row:
            expected.append((0x6439F0, unit, skill, ()))
            if node:
                last = M32 if MUTATION != 'storm-zero' else 0
                expected += [(0x644560, unit, skill, (node, last)), (0x6445A0, unit, skill, (node, 1))]
        equal([(entry[0], entry[3]) for entry in rig.log], [(entry[0], entry[3]) for entry in expected], 'thunder storm calls')
        if expected:
            equal(rig.log[0][1:3], (unit, skill), 'thunder storm node args')
        equal(got, int(bool(row and node)), 'thunder storm result')
    return CASES


GROUPS = (jab, lightning_strike, hydra, inferno_slot, thunder_storm)


def main():
    """Check the image, run every group, and optionally prove the model's checks bite."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--mutation-check', action='store_true', help='verify deliberate model defects are caught')
    options = parser.parse_args()
    equal(hashlib.sha256(options.exe.read_bytes()).hexdigest(), GAME_SHA256, 'game.exe SHA-256')
    rig = Rig(options.exe)
    for group in GROUPS:
        print(f'{group.__name__}: {group(rig, random.Random(group.__name__))} cases passed', flush=True)
    if options.mutation_check:
        global MUTATION
        for mutation, group, label in (('jab-any', jab, 'jab result'), ('ls-max', lightning_strike, 'lightning strike record'),
                                       ('hydra-town', hydra, 'hydra result'), ('hydra-unit', hydra, 'hydra 620bb0 args'),
                                       ('hydra-point', hydra, 'hydra 56d2c0 registers'), ('hydra-room', hydra, 'hydra 61ab00 args'), ('inferno-bound', inferno_slot, 'inferno slot'),
                                       ('storm-zero', thunder_storm, 'thunder storm calls')):
            MUTATION = mutation
            try:
                group(rig, random.Random(group.__name__))
            except AssertionError as error:
                if not str(error).startswith(label):
                    raise
                print(f'caught model mutation: {mutation}', flush=True)
            else:
                raise AssertionError(f'missed model mutation: {mutation}')
            finally:
                MUTATION = None
    print('ok')


if __name__ == '__main__':
    main()
