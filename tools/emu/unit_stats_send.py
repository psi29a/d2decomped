# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's stat broadcast at FUN_005489f0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python unit_stats_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005489f0

    005489f0  PUSH EBP                       ; a frame of its own, EDI := ECX and EDX kept
    005489f1  MOV EBP,ESP
    005489f3  PUSH ECX
    005489f4  PUSH EDI
    005489f5  PUSH 0x0                       ; client_player_unit(client, force): the client in EDX
    005489f7  PUSH EDX
    005489f8  MOV EDI,ECX                    ; and the unit it is asked about in ECX
    005489fa  CALL 0x00537860
    005489ff  CMP EAX,EDI                    ; that client's own player against the unit
    00548a01  MOV dword ptr [EBP + -0x4],EAX ; kept for every send below
    00548a04  JZ 0x00548a3d                  ; the same unit: nothing is sent at all
    00548a06  PUSH EBX
    00548a07  PUSH ESI
    00548a08  MOV ESI,dword ptr [0x00731ad8] ; the first stat of that table
    00548a0e  XOR EBX,EBX                    ; and its index, from zero
    00548a10  CMP ESI,-0x1
    00548a13  JZ 0x00548a3b                  ; the table's -1 at once: nothing sent
    00548a15  PUSH 0x0                       ; per stat: unit, that stat and 0 ...
    00548a17  PUSH ESI
    00548a18  PUSH EDI
    00548a19  CALL 0x006253b0                ; ... its value
    00548a1e  MOV ECX,dword ptr [EBP + -0x4]
    00548a21  PUSH ECX                       ; that value and the client's own player ...
    00548a22  PUSH EAX
    00548a23  MOV EDX,ESI
    00548a25  MOV ECX,EDI
    00548a27  CALL 0x00548520                ; ... one stat update for that unit
    00548a2c  MOV ESI,dword ptr [EBX*0x4 + 0x731adc] ; the next stat, by that index
    00548a33  ADD EBX,0x1
    00548a39  JNZ 0x00548a15                 ; (CMP ESI,-0x1 there; the disassembly lists it)
    00548a3b  POP ESI
    00548a3c  POP EBX
    00548a3d  POP EDI                        ; and an ESP the frame makes pointless anyway
    00548a3e  MOV ESP,EBP
    00548a40  POP EBP
    00548a41  RET

(`Disasm 005489F0..00548AC0`, read on 2026-12-22; `Disasm 00537860..005378A0`
shows `client_player_unit` reading its first stack word at `[EBP+8]` and leaving
with `RET 0x8`, `Disasm 006253B0..00625410` shows the stat reader leaving with
`RET 0xc`, and names.tsv:2423 has `scmd_stat_update` taking a value word then the
client's own player. `DumpBytes 00731AD8..00731B40` gives that table's real five
entries, 0x43, 0x44, 0xc, 0 and 2, then -1; exp-to-level-target.md:47 reads the
same reader as "(unit, stat, 0)". `XrefsTo 005489f0` gives one caller, 0x5721fd
in `FUN_00571f90`; `XrefsTo 00731ad8` this function alone.)

The claim is that EDX is the client and ECX the unit: it asks
`client_player_unit(EDX, 0)` for that client's own player and sends nothing when
that answer is the unit itself. Otherwise it walks the -1-ended table at
0x731ad8 — the first entry there, then 0x731adc onward by its own index — and for
each stat asks `FUN_006253b0(unit, stat, 0)` for its value, then sends
`scmd_stat_update(unit, stat, that value, the client's own player)`. At exit EAX
is whatever the last call it made answered, and EDX the last stat on the loop path
only; that last `POP EDI` reads its own saved word, so EDI keeps what it came in
with on all three paths. All three callees are hooked, so their own register use is
outside this claim; the observables are every call in order with its arguments,
the seven registers, `ESP`, the twelve words below the entry and that table left
as planted. `--mutation-check` plants one defect at a time in the model:
`unit_not_compared`, `player_answer_not_saved`, `head_skipped`,
`index_restart_each_stat`, `force_word_not_zero`, `client_word_not_passed`,
`stat_callee_order`, `send_stack_order`, `send_edx_the_client`,
`last_answer_not_returned`, `edx_left_as_incoming`, `edi_popped_as_the_force_word`,
`saves_not_restored`, `stack_word_left_behind` and `window_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5489F0                            # EDX the client and ECX the unit, nothing else
PLAYER_OF = 0x537860                       # client_player_unit: (client, force), pops two words
STAT_VALUE = 0x6253B0                      # FUN_006253b0: (unit, stat, 0), pops three words
STAT_SEND = 0x548520                       # scmd_stat_update: (unit, stat, value, player)
TABLE = 0x731AD8                           # the -1-ended table of stat ids; entries at +4 each
PLAYER_RETURN = 0x5489FF                   # where its own CALL returns to; those words outlive it
STAT_RETURN = 0x548A1E
SEND_RETURN = 0x548A2C
VALUE_BASE = 0xAAAA_0000                   # what the stat reader answers, by the call's number
SEND_BASE = 0xBBBB_0000                    # and what the sender answers
WITNESS = (0xD00, 0xE00)                   # two words past that table, which nothing reads here
WINDOW_DEPTH = 0x30                        # the twelve words below this call's entry
CALL_LIMIT = 20_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # this call's own return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFFFFFF


def signed(value):
    value &= 0xFFFFFFFF
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def table_of(case):
    """The words that table holds for this case: its stats, its -1 and two witnesses."""
    stats = list(case["stats"])
    return [(TABLE + 4 * index, stat) for index, stat in enumerate(stats)] + [
        (TABLE + 4 * len(stats), -1)] + [
            (TABLE + 4 * (len(stats) + 1 + offset), witness) for offset, witness in enumerate(WITNESS)]


def walk_of(case, mutation=None):
    """Which of its three paths a case takes and the stat ids that loop reaches."""
    if case["player"] == case["unit"] and mutation != "unit_not_compared":
        return "same", []
    stats = []                                           # the entries up to that -1
    for stat in case["stats"]:
        if signed(stat) == -1:
            break
        stats.append(stat)
    if mutation == "head_skipped":                       # its first entry taken as absent
        stats = stats[1:]
    elif mutation == "index_restart_each_stat" and stats:   # every read back at the first one
        stats = [stats[0]] * len(stats)
    return ("empty" if not stats else "loop"), stats


def calls_of(case, mutation=None):
    """Every call it makes, in order, with what it puts in front of each."""
    client = case["client"] if mutation != "client_word_not_passed" else case["unit"]
    force = 0 if mutation != "force_word_not_zero" else mask(0xFACE_0000 + case["seed"])
    records = [("player", mask(client), mask(force))]
    path, stats = walk_of(case, mutation)
    if path != "same":
        for index, stat in enumerate(stats):
            unit = case["unit"]
            value = VALUE_BASE + 4 * index
            first, second = mask(unit), mask(stat)       # its stack words: the unit and the stat ...
            if mutation == "stat_callee_order":           # ... swapped
                first, second = second, first
            records.append(("stat", mask(unit), first, second, 0))
            player = case["player"]
            stack = (value, player)
            if mutation == "send_stack_order":
                stack = (player, value)
            edx = stat if mutation != "send_edx_the_client" else case["client"]
            records.append(("send", mask(unit), mask(edx), mask(stack[0]), mask(stack[1])))
    return records


def incoming_of(case):
    """The registers its caller leaves behind: the client in EDX and the unit in ECX."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed), "ecx": mask(case["unit"]),
            "edx": mask(case["client"]), "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def registers_of(case, mutation=None):
    """Its registers at exit: EAX the last answer, and what those pops leave."""
    outgoing = incoming_of(case)
    path, stats = walk_of(case, mutation)
    outgoing["eax"] = (SEND_BASE + 4 * (len(stats) - 1)) if path == "loop" else mask(case["player"])
    if mutation == "last_answer_not_returned":            # the first answer, whatever came after
        outgoing["eax"] = mask(case["player"])
    if path == "loop" and mutation != "edx_left_as_incoming":
        outgoing["edx"] = mask(stats[-1])                 # the stat of that last send
    if mutation == "edi_popped_as_the_force_word":
        outgoing["edi"] = 0                                 # as if that POP read the force word
    if mutation == "saves_not_restored":                  # what the loop's registers keep instead
        outgoing["ebx"] = mask(len(stats))
        outgoing["esi"] = -1
    return outgoing


def expected_window(case, mutation=None):
    """The words below the entry: its pattern with the pushes and the CALL words in it."""
    image = bytearray(pattern(WINDOW_DEPTH + 4, case["seed"]))
    if mutation == "window_unmodelled":
        return bytes(image)
    incoming = incoming_of(case)

    def put(offset_below, value):
        start = WINDOW_DEPTH - offset_below
        image[start:start + 4] = dword(value)

    path, stats = walk_of(case, mutation)
    player = incoming["ecx"] if mutation == "player_answer_not_saved" else mask(case["player"])
    put(4, incoming["ebp"])                               # PUSH EBP and the frame's own words ...
    put(8, player)                                        # ... then that one local of the answer
    put(12, incoming["edi"])                              # ... which every path pops last
    if path == "same":
        put(16, 0)                                        # the force word, and nothing pushed over it
        put(20, incoming["edx"])                          # so those two hold the client ...
        put(24, PLAYER_RETURN)                            # ... and that CALL's return word
    else:
        put(16, incoming["ebx"])                          # PUSH EBX and PUSH ESI over both of them
        put(20, incoming["esi"])
        if path == "loop":
            put(24, player)                               # each send reuses those slots and leaves ...
            put(28, VALUE_BASE + 4 * (len(stats) - 1))    # ... its value, then both CALL words
            put(32, SEND_RETURN)
            put(36, STAT_RETURN)
        else:
            put(24, PLAYER_RETURN)
    image[WINDOW_DEPTH:WINDOW_DEPTH + 4] = dword(emu.RET_MAGIC)      # this call's own return word
    if mutation == "stack_word_left_behind":
        image[WINDOW_DEPTH + 4:WINDOW_DEPTH + 8] = dword(0)
    return bytes(image)


def fixed_cases():
    """The unit itself, an empty table, one stat, three, a -1 in the middle and six of them."""
    def case(number, unit, client, player, stats):
        seed = mask(0x900 * number + 13)
        return {"seed": seed, "unit": mask(unit), "client": mask(client), "player": mask(player),
                "stats": list(stats)}

    return (case(0, emu.HEAP + 0x900000, emu.HEAP + 0x910000, emu.HEAP + 0x900000, [0x43, 0x44, 0xC]),
            case(1, emu.HEAP + 0x900004, emu.HEAP + 0x910000, emu.HEAP + 0x901000, []),
            case(2, emu.HEAP + 0x900008, emu.HEAP + 0x910004, emu.HEAP + 0x901004, [0xC]),
            case(3, emu.HEAP + 0x90000C, emu.HEAP + 0x910008, emu.HEAP + 0x901008, [0x43, 0x44, 0xC]),
            case(4, emu.HEAP + 0x900010, emu.HEAP + 0x91000C, emu.HEAP + 0x90100C, [5, -2, -1, 0x44]),
            case(5, emu.HEAP + 0x900014, emu.HEAP + 0x910010, emu.HEAP + 0x901010,
                 [0, 1, 2, -3, 0x43, 6]))


def random_case(rng):
    """Any unit, client and player, and any run of stat ids ending in that -1."""
    base = emu.HEAP + 0x90_0000
    stats = [rng.choice((rng.randrange(-4, 0x80), rng.randrange(-8, 8))) for _ in range(rng.randrange(7))]
    unit = base + rng.randrange(16) * 4
    client = base + 0x1000 + rng.randrange(16) * 4
    player = rng.choice((unit, base + 0x2000 + rng.randrange(16) * 4))
    seed = mask(rng.getrandbits(24))
    return {"seed": seed, "unit": mask(unit), "client": mask(client), "player": mask(player),
            "stats": stats}


class Rig:
    """One emulator with the three callees hooked; each answers by its own call number."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.turns = {"stat": 0, "send": 0}
        self.machine.hook(PLAYER_OF, lambda machine: self.on_player(machine), 2)
        self.machine.hook(STAT_VALUE, lambda machine: self.on_stat(machine), 3)
        self.machine.hook(STAT_SEND, lambda machine: self.on_send(machine), 2)

    def record(self, label, arguments):
        self.calls.append((label,) + tuple(mask(argument) for argument in arguments))

    def on_player(self, machine):
        """client_player_unit: the client and its force word; the answer is a unit pointer."""
        self.record("player", (machine.arg(0), machine.arg(1)))
        return self.planted["player"]

    def on_stat(self, machine):
        """The stat reader: the unit in ECX, the stat and 0; its answer is that stat's value."""
        mu = machine.mu
        index = self.turns["stat"]
        self.turns["stat"] += 1
        self.record("stat", (mu.reg_read(CONSTANTS["ecx"]), machine.arg(0), machine.arg(1),
                             machine.arg(2)))
        return VALUE_BASE + 4 * index

    def on_send(self, machine):
        """scmd_stat_update: the unit in ECX, the stat in EDX and its two stack words."""
        mu = machine.mu
        index = self.turns["send"]
        self.turns["send"] += 1
        self.record("send", (mu.reg_read(CONSTANTS["ecx"]), mu.reg_read(CONSTANTS["edx"]),
                             machine.arg(0), machine.arg(1)))
        return SEND_BASE + 4 * index

    def plant(self, case):
        """That table for the case and a fresh window under this call's entry."""
        machine = self.machine
        for address, value in table_of(case):
            machine.w32(address, mask(value))
        machine.mu.mem_write(ENTRY_ESP - WINDOW_DEPTH, pattern(WINDOW_DEPTH + 4, case["seed"]))
        self.planted = case
        self.calls = []
        self.turns = {"stat": 0, "send": 0}

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: incoming[name] for name in REGISTERS})
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "table": {address: read_word(mu, address) for address, value in table_of(case)},
                "window": bytes(mu.mem_read(ENTRY_ESP - WINDOW_DEPTH, WINDOW_DEPTH + 4))}


def read_word(mu, address):
    return int.from_bytes(mu.mem_read(address, 4), "little")


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} unit={'self' if case['player'] == case['unit'] else 'other'} "
                 f"stats={len(case['stats'])}")
        want_calls = calls_of(case, mutation)
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = ENTRY_ESP + 8 if mutation == "stack_word_left_behind" else ENTRY_ESP + 4
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        for address, planted in table_of(case):
            if got["table"][address] != mask(planted):
                return (f"{where} {address & 0xFF_FFFF:#x}: got={got['table'][address]:#x} "
                        f"want={mask(planted):#x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("unit_not_compared", "player_answer_not_saved", "head_skipped",
             "index_restart_each_stat", "force_word_not_zero", "client_word_not_passed",
             "stat_callee_order", "send_stack_order", "send_edx_the_client",
             "last_answer_not_returned", "edx_left_as_incoming", "edi_popped_as_the_force_word",
             "saves_not_restored", "stack_word_left_behind", "window_unmodelled")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(arguments.seed)
    rig = Rig(str(exe))
    fixed = fixed_cases()
    cases = list(fixed)
    while len(cases) < arguments.count:
        cases.append(random_case(rng))
    difference = check(rig, cases)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_stats_send ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()