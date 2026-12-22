# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's throne entry flag at FUN_0046bf30 against a model of it.

Run: cd tools/emu && ./.venv/bin/python throne_entry_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0046bf30

    0046bf30  TEST ECX,ECX                   ; no frame and no stack word: ECX it is, alone
    0046bf32  JZ 0x0046bf84                  ; a null one returns without touching anything
    0046bf34  PUSH ECX                       ; room_level_id takes that pointer as its one word
    0046bf35  CALL 0x0061a1b0                ; ... (names.tsv:3239, stdcall) and its answer is a level id
    0046bf3a  ADD EAX,0xffffff7d             ; 0x83 off it ...
    0046bf3f  CMP EAX,0x1                    ; ... so only the levels 0x83 and 0x84 go on
    0046bf42  JA 0x0046bf7a                  ; any other level clears the flag at 0x7a746c and returns
    0046bf44  CMP dword ptr [0x007a746c],0x0 ; already flagged, it returns as it is
    0046bf4b  JNZ 0x0046bf84
    0046bf4d  CMP dword ptr [0x007a7468],0x0 ; and with that word clear it returns too
    0046bf54  JZ 0x0046bf84
    0046bf56  CALL 0x00463de0                ; client_player_bno: no argument, the local player (names.tsv:718)
    0046bf5b  TEST EAX,EAX                   ; a null one returns without firing and without flagging
    0046bf5d  JZ 0x0046bf84
    0046bf5f  PUSH 0x1                       ; the level ...
    0046bf61  PUSH 0x0                       ; ... and the skill, on the stack in that order
    0046bf63  MOV EDX,0x27f                  ; the missile id of the default point
    0046bf68  MOV ECX,EAX                    ; ... that helper's unit is the player just found
    0046bf6a  CALL 0x004c5420                ; missile_make_default_point, RET 0x8 (names.tsv:1379)
    0046bf6f  MOV dword ptr [0x007a746c],0x1 ; and only now the flag goes up
    0046bf79  RET
    0046bf7a  MOV dword ptr [0x007a746c],0x0 ; the other level's exit: the flag comes down
    0046bf84  RET

(`Disasm 0046BF30..0046BFC0` read on 2026-12-22. The three callees' stack
discipline is their own rows in names.tsv: `room_level_id` stdcall with one word,
`client_player_bno` with none and `missile_make_default_point` `RET 0x8`. The two
words are read there and in unnamed-frontier.md:89, which has this row and names
the callers.)

The claim is that `FUN_0046bf30` takes a unit in ECX with no stack word, hands it to
`FUN_0061a1b0` and lets only the level ids 0x83 and 0x84 past the comparison; any
other answer clears the dword at `0x7a746c` and returns. Past that a set `0x7a746c`
or a clear `0x7a7468` returns as it is, and only then does `FUN_00463de0` run: its
answer becomes the unit of `FUN_004c5420(0, 1)` with the missile id `0x27f`, and the
flag goes up after that call. EAX leaves with whatever the last thing it reached
answered — the shifted level id on one path, zero from a null player, the default
point's answer on the last — while ECX leaves holding the pointer it was given or
that player, and EDX the incoming value or `0x27f`. `0x7a7468` is never written.
What a hooked helper does beyond answering is outside this oracle. Observables are
every call in order with the words each is given, the seven registers, `ESP`, the
whole data block around the two dwords, whose neighbours are witnesses that only
those two move. `--mutation-check` plants one defect at a time in the model:
`null_unit_not_tested`, `level_range_ignored`, `level_range_off_by_one`,
`flag_test_dropped`, `out_of_range_does_not_clear`, `other_word_test_dropped`,
`player_answer_not_tested`, `fire_skill_and_level_swapped`, `missile_id_untouched`,
`flag_not_set_on_the_way_out`, `ecx_left_as_it_came`, `eax_is_the_player_not_the_fire`,
`registers_not_restored`, `witness_word_written` and `return_word_double_popped`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x46BF30                             # a unit in ECX and no stack word
ROOM_LEVEL_ID = 0x61A1B0                    # (the pointer), one word: its answer is a level id
PLAYER_BNO = 0x463DE0                       # no argument: the local player, or none
MISSILE_DEFAULT_POINT = 0x4C5420            # (ECX the unit, EDX the missile id, skill and level), RET 0x8
FLAG_WORD = 0x7A746C                        # set once the default point has been made, cleared off those levels
OTHER_WORD = 0x7A7468                       # read only; nothing here writes it
MISSILE_ID = 0x27F                          # MOV EDX,0x27f at 0x46bf63
TRIGGER_LEVELS = (0x83, 0x84)               # the two CMP EAX,0x1 lets past
DATA_BASE = 0x7A7440                        # a block around both dwords; the rest are witnesses
DATA_DEPTH = 0x40
STACK_DEPTH = 0x10                          # nothing of this call's is below its entry, but it is checked
ARGUMENT_WORDS = 0
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFF_FFFF


def pattern(size, seed):
    """Bytes with no zero in them, so a written byte shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def incoming_of(case):
    """The registers its caller leaves behind; ECX is the unit and EDX is overwritten only on one path."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed),
            "ecx": mask(case["unit"]), "edx": mask(0x5500_0000 + seed), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def outcome_of(case, mutation=None):
    """Every call it reaches with its words, the three registers it leaves and what its flag ends as."""
    incoming = incoming_of(case)
    registers = dict(incoming)
    calls, unit = [], mask(case["unit"])
    flag, other = mask(case["flag"]), mask(case["other"])
    if unit or mutation == "null_unit_not_tested":
        calls.append(("level", (unit,)))
        shifted = mask(mask(case["level_answer"]) - 0x83)                # ADD EAX,0xffffff7d at 0x46bf3a
        registers["eax"] = shifted
        if mutation == "level_range_off_by_one":
            accepted = mask(mask(case["level_answer"]) - 0x84) <= 1      # one level either side of the pair
        else:
            accepted = True if mutation == "level_range_ignored" \
                else mask(case["level_answer"]) in TRIGGER_LEVELS
        if not accepted:
            flag = flag if mutation == "out_of_range_does_not_clear" else 0
        elif not (flag and mutation != "flag_test_dropped"):
            if not (other == 0 and mutation != "other_word_test_dropped"):
                calls.append(("player", ()))                             # a call with no word at all
                registers["eax"] = mask(case["player_answer"])
                if case["player_answer"] or mutation == "player_answer_not_tested":
                    skill, level = (1, 0) if mutation == "fire_skill_and_level_swapped" else (0, 1)
                    calls.append(("fire", (mask(skill), mask(level))))   # PUSH 0x1 then PUSH 0x0
                    if mutation != "ecx_left_as_it_came":
                        registers["ecx"] = mask(case["player_answer"])   # MOV ECX,EAX at 0x46bf68
                    if mutation != "missile_id_untouched":
                        registers["edx"] = MISSILE_ID
                    if mutation != "eax_is_the_player_not_the_fire":
                        registers["eax"] = mask(case["fire_answer"])
                    flag = flag if mutation == "flag_not_set_on_the_way_out" else 1
    if mutation == "registers_not_restored":
        for name in ("ebx", "esi", "edi", "ebp"):
            registers[name] = 0
    return {"calls": calls, "registers": registers, "flag": flag}


def expected_block(case, outcome, mutation=None):
    """The data block with the two dwords where they end up and every other byte a witness."""
    image = bytearray(pattern(DATA_DEPTH, case["seed"]))
    for address, value in ((FLAG_WORD, outcome["flag"]), (OTHER_WORD, mask(case["other"]))):
        offset = address - DATA_BASE
        if not 0 <= offset <= DATA_DEPTH - 4:
            raise AssertionError(f"0x{address:x} outside the block")
        image[offset:offset + 4] = mask(value).to_bytes(4, "little")
    if mutation == "witness_word_written":
        image[DATA_DEPTH - 4:DATA_DEPTH] = (0).to_bytes(4, "little")     # a witness word it never writes
    return bytes(image)


def fixed_cases():
    """A null unit, a level off the pair, each of the two returns and the way through."""
    def case(number, unit, level, flag, other, player, fire):
        seed = mask(0x330 * number + 61)
        return {"seed": seed, "unit": mask(unit), "level_answer": mask(level), "flag": mask(flag),
                "other": mask(other), "player_answer": mask(player), "fire_answer": mask(fire)}

    heap = emu.HEAP + 0x2000_0000
    return (case(0, 0, 0x83, 1, 7, heap + 4, 0xABCD_EF01),                # a null unit reaches nothing
            case(1, heap + 1, 0x85, 1, 7, heap + 4, 0xABCD_EF01),         # one level past the pair
            case(2, heap + 2, 0x83, 1, 5, heap + 4, 0xABCD_EF01),         # already flagged, all else in range
            case(3, heap + 3, 0x84, 0, 0, heap + 4, 0xABCD_EF01),         # that other word clear
            case(4, heap + 4, 0x83, 0, 5, 0, 0x0000_1234),                # no player after the two tests
            case(5, heap + 5, 0x84, 0, 5, heap + 8, 0xDEAD_BEEF))         # the way through


def random_case(rng):
    """Any unit or none, any of the four answers and either value for both words."""
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x2000_0000
    return {"seed": seed, "unit": rng.choice((0, mask(heap + 4), rng.getrandbits(32))),
            "level_answer": rng.choice(TRIGGER_LEVELS + (0, 1, 0x82, 0x85, rng.getrandbits(32))),
            "flag": rng.choice((0, 1, rng.getrandbits(32))), "other": rng.choice((0, 1, rng.getrandbits(32))),
            "player_answer": rng.choice((0, mask(heap + 8), rng.getrandbits(32))),
            "fire_answer": rng.getrandbits(32)}


class Rig:
    """One emulator with the three helpers hooked; each answers what its case says."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.level_answer = 0
        self.player_answer = 0
        self.fire_answer = 0
        for address, name, words in ((ROOM_LEVEL_ID, "level", 1), (PLAYER_BNO, "player", 0),
                                     (MISSILE_DEFAULT_POINT, "fire", 2)):
            self.machine.hook(address, lambda machine, label=name: self.on_helper(machine, label), words)

    def on_helper(self, machine, name):
        """Each answers from the case; only the last two answers are ever read back."""
        if name == "level":
            given = (machine.arg(0),)
            answer = self.level_answer
        elif name == "player":
            given, answer = (), self.player_answer
        else:
            given = (machine.arg(0), machine.arg(1))
            answer = self.fire_answer
        self.calls.append((name, tuple(mask(word) for word in given)))
        return answer

    def plant(self, case):
        """The two dwords among witnesses and the three answers."""
        machine = self.machine
        self.level_answer = mask(case["level_answer"])
        self.player_answer = mask(case["player_answer"])
        self.fire_answer = mask(case["fire_answer"])
        machine.mu.mem_write(DATA_BASE, pattern(DATA_DEPTH, case["seed"]))
        machine.w32(FLAG_WORD, mask(case["flag"]))
        machine.w32(OTHER_WORD, mask(case["other"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: incoming[name] for name in REGISTERS})
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "flag": mask(int.from_bytes(mu.mem_read(FLAG_WORD, 4), "little")),
                "other": mask(int.from_bytes(mu.mem_read(OTHER_WORD, 4), "little")),
                "block": bytes(mu.mem_read(DATA_BASE, DATA_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} unit={'null' if not case['unit'] else 'set'} "
                 f"level={case['level_answer']:#x} flag={case['flag']:#x} other={case['other']:#x}")
        want = outcome_of(case, mutation)
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={got['calls']} want={want['calls']}"
        for name, expected_word in want["registers"].items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = mask(ENTRY_ESP + 4) if mutation != "return_word_double_popped" else mask(ENTRY_ESP)
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_flag, want_other = want["flag"], mask(case["other"])
        if (got["flag"], got["other"]) != (want_flag, want_other):
            return (f"{where} words: flag {got['flag']:#x}/{want_flag:#x}, "
                    f"0x7a7468 {got['other']:#x}/{want_other:#x}")
        want_block = expected_block(case, want, mutation)
        if got["block"] != want_block:
            found = got["block"]
            position = next(offset for offset in range(len(want_block))
                            if found[offset] != want_block[offset])
            return (f"{where} block at 0x{DATA_BASE + position:x}: got={found[position]:#02x} "
                    f"want={want_block[position]:#02x}")
    return None


MUTATIONS = ("null_unit_not_tested", "level_range_ignored", "level_range_off_by_one",
             "flag_test_dropped", "out_of_range_does_not_clear", "other_word_test_dropped",
             "player_answer_not_tested", "fire_skill_and_level_swapped", "missile_id_untouched",
             "flag_not_set_on_the_way_out", "ecx_left_as_it_came", "eax_is_the_player_not_the_fire",
             "registers_not_restored", "witness_word_written", "return_word_double_popped")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} throne_entry_check ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()