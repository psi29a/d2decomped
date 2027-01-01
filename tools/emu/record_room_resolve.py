# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00553720 (record_room_resolve) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_room_resolve.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00553720

FUN_00553720 takes the game in ECX and a record in EDX (a plain `ret`; the
caller pushes nothing). A null record is fatal: it fetches the message for id
0x78a through FUN_00408090, hands it with 0x6cc837 to the internal error at
FUN_00408a60 (which does not return) and exits with -1 through FUN_00681E09.
Otherwise it reads X = record[+0x14], asks FUN_006427f0 about the byte at
X + 4 and keeps only the answer's low byte as an act index, takes x = X[+0x18]
and y = X[+0x1c], and looks the game's per-act room-list word up at
game[0xbc + act * 4]. It searches that list with FUN_00619da0(list, x, y); a
zero answer sends the same three words to the alternate finder FUN_0061a140,
and a non-zero one calls FUN_0052d0f0(game, result). Either way it finishes
with FUN_00552f60(game, record[+0x94], record[+0x98]) — the last word on the
stack, so that helper's ret 4 pops it.

The oracle plants a game buffer with 257 per-act words, an X object and a
record in guest memory and hooks all eight helpers as scripted black boxes:
the act query returns a planted word (only its low byte is used), the two
finders plant their answers, and every call is logged with its arguments.
Each case diffs the ordered log and the final registers against an
independent model; the null-record case stops the run at the exit hook.
`--mutation-check` plants one defect at a time in the model; every mutant
must be caught by a fixed case. No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from dataclasses import dataclass
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x553720
STR_QUERY_F = 0x408090          # message text for an error id (the caller pops its push)
FATAL_F = 0x408A60              # the internal error: never returns in game.exe
EXIT_F = 0x681E09               # exit(-1)
ACT_QUERY_F = 0x6427F0          # level_act_index-style: byte in, low byte of the answer used
ROOM_AT_F = 0x619DA0            # (room list, x, y), ret 0xc
ROOM_ALT_F = 0x61A140           # the alternate finder, same three words, ret 0xc
FOLLOW_UP_F = 0x52D0F0          # (game, the alt answer) in registers
RESOLVE_F = 0x552F60            # (game, type, id): ret 4 pops the pushed id

M32 = 0xFFFFFFFF
TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call places its words just below here
ERROR_ID = 0x78A
FATAL_OBJECT = 0x6CC837
ACT_WORDS = 257                 # the per-act words planted at game + 0xbc, indices 0..256


class CaseFailure(Exception):
    pass


@dataclass
class Case:
    null_record: bool           # EDX = 0: the fatal path
    id_byte: int                # the byte at X + 4 handed to the act query
    act_answer: int             # what the act query returns; only its low byte is used
    x_coord: int
    y_coord: int
    room_words: tuple           # the per-act words planted in the game buffer
    first_answer: int           # FUN_00619da0's answer
    alt_answer: int             # FUN_0061a140's answer
    type_word: int              # record + 0x94
    id_word: int                # record + 0x98

    game: int = 0               # filled in by prepare()
    x_obj: int = 0
    record: int = 0


def simulate(case, mutation=None):
    """Expected ordered log from the case description alone."""
    log = []
    if case.null_record and mutation != "the_null_check_is_dropped":
        log.append(("str_id", ERROR_ID))
        log.append(("fatal", FATAL_OBJECT, 0xF00D))       # whatever STR_QUERY returns
        log.append(("exit", -1 if mutation != "the_exit_code_is_not_minus_one" else 0))
        return tuple(log), True                            # the run stops at the exit hook

    act = case.act_answer & 0xFF if mutation != "the_act_index_keeps_the_high_byte" else case.act_answer & 0xFFFF
    room_list = case.room_words[act] if act < len(case.room_words) else 0xDEAD
    first_x, first_y = (case.x_coord, case.y_coord) if mutation != "the_x_and_y_are_swapped" else (case.y_coord, case.x_coord)
    log.append(("act_of", case.id_byte))
    log.append(("room_at", room_list, first_x, first_y))
    found = case.first_answer != 0
    if not found or mutation == "the_first_answer_is_ignored":
        log.append(("room_alt", room_list, first_x, first_y))
        alt = case.alt_answer
        if alt != 0:
            game_word = 0 if mutation == "the_follow_up_drops_the_game" else case.game
            log.append(("follow_up", game_word, alt))
    if mutation != "the_final_lookup_is_skipped":
        type_word, id_word = (case.type_word, case.id_word) if mutation != "the_final_lookup_words_are_swapped" else (case.id_word, case.type_word)
        log.append(("resolve", case.game, type_word, id_word))
    return tuple(log), False


class Rig:
    """Hooks the eight helpers and scripts what they answer."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.stopped = False
        self.act_answer = 0
        self.first_answer = 0
        self.alt_answer = 0
        machine.hook(STR_QUERY_F, self.str_query, 0)      # the caller pops its pushes
        machine.hook(FATAL_F, self.fatal, 0)
        machine.hook(EXIT_F, self.exit_process, 0)
        machine.hook(ACT_QUERY_F, self.act_query, 1)      # the pushed byte is popped by ret 4
        machine.hook(ROOM_AT_F, self.room_at, 3)          # their own ret 0xc pops them
        machine.hook(ROOM_ALT_F, self.room_alt, 3)
        machine.hook(FOLLOW_UP_F, self.follow_up, 0)      # its arguments are in registers
        machine.hook(RESOLVE_F, self.resolve, 1)

    def str_query(self, e):
        self.log.append(("str_id", e.arg(0)))
        return 0xF00D                                     # the fatal hook logs this pointer back

    def fatal(self, e):
        self.log.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def exit_process(self, e):
        self.stopped = True
        self.log.append(("exit", struct.unpack("<i", struct.pack("<I", e.arg(0)))[0]))
        e.mu.emu_stop()
        return 0

    def act_query(self, e):
        self.log.append(("act_of", e.arg(0)))
        return self.act_answer & M32

    def room_at(self, e):
        self.log.append(("room_at", e.arg(0), e.arg(1), e.arg(2)))
        return self.first_answer

    def room_alt(self, e):
        self.log.append(("room_alt", e.arg(0), e.arg(1), e.arg(2)))
        return self.alt_answer

    def follow_up(self, e):
        self.log.append(("follow_up", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def resolve(self, e):
        # the type travels in EDX and the pushed id is the only stack word
        self.log.append(("resolve", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0


def prepare(machine, case):
    """Plant the game buffer, the X object and the record; fill in the pointers."""
    words = list(case.room_words) + [0xC0DE] * (ACT_WORDS - len(case.room_words))
    game = bytearray(0x600)
    for index, word in enumerate(words[:ACT_WORDS]):
        struct.pack_into("<I", game, 0xBC + 4 * index, word & M32)
    case.game = machine.put(game)
    x_obj = bytearray(0x30)
    x_obj[4] = case.id_byte & 0xFF
    struct.pack_into("<I", x_obj, 0x18, case.x_coord & M32)
    struct.pack_into("<I", x_obj, 0x1C, case.y_coord & M32)
    case.x_obj = machine.put(x_obj)
    record = bytearray(0xA0)
    struct.pack_into("<I", record, 0x14, case.x_obj)
    struct.pack_into("<I", record, 0x94, case.type_word & M32)
    struct.pack_into("<I", record, 0x98, case.id_word & M32)
    case.record = machine.put(record)
    return case


def run_case(machine, rig, case, mutation=None):
    want_log, stops_early = simulate(case, mutation)

    rig.log.clear()
    rig.stopped = False
    rig.act_answer = case.act_answer & M32
    rig.first_answer = case.first_answer & M32
    rig.alt_answer = case.alt_answer & M32

    record_pointer = 0 if case.null_record else case.record
    machine.call(ADDR, ecx=case.game, edx=record_pointer, limit=100_000)

    if rig.log != list(want_log):
        raise CaseFailure(f"log differs:\n  got  {rig.log}\n  want {want_log}")
    if stops_early:
        if not rig.stopped:
            raise CaseFailure("the run did not stop at the exit hook")
        return
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != TOP:                                   # no stack words: a plain ret leaves them all
        raise CaseFailure(f"stack after return: ESP = {esp:#x}, want {TOP:#x}")


MUTATIONS = [
    "the_null_check_is_dropped",
    "the_exit_code_is_not_minus_one",
    "the_act_index_keeps_the_high_byte",
    "the_x_and_y_are_swapped",
    "the_first_answer_is_ignored",
    "the_follow_up_drops_the_game",
    "the_final_lookup_words_are_swapped",
    "the_final_lookup_is_skipped",
]


def fixed_cases():
    return [
        # The first finder answers: no alternate search, no follow-up.
        Case(False, 3, 2, 0x1111_0000, 0x2222_0000, tuple(0x5100 + i for i in range(260)), 0xBEEF, 0, 0x64, 0x98),
        # The first misses, the alternate finds: a follow-up runs with the game.
        # The act answer keeps high bits (0x104): only its low byte is an index.
        Case(False, 200, 0x0104, 0x3333_0000, 0x4444_0000, tuple(0x5100 + i for i in range(260)), 0, 0xCAFE, 0x64, 0x98),
        # Both miss: no follow-up, the resolve still runs.
        Case(False, 5, 1, 0x5555_0000, 0x6666_0000, tuple(0x5100 + i for i in range(260)), 0, 0, 0x64, 0x98),
        # The null record: the fatal path stops the run at exit(-1).
        Case(True, 0, 0, 0, 0, tuple(0x5100 + i for i in range(260)), 0, 0, 0x64, 0x98),
    ]


def random_case(rng):
    return Case(
        rng.random() < 0.05,
        rng.randrange(0, 256),
        rng.choice([rng.randrange(0, 300), rng.randrange(256, 65536)]),
        rng.randrange(0, M32),
        rng.randrange(0, M32),
        tuple(rng.randrange(0, M32) for _ in range(260)),
        rng.choice([0, 0, rng.randrange(1, M32)]),
        rng.choice([0, 0, rng.randrange(1, M32)]),
        rng.randrange(0, 400),
        rng.randrange(0, 400),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    specs = [prepare(machine, case) for case in fixed_cases()]
    rng = random.Random(args.seed)
    for _ in range(max(0, args.count - len(specs))):
        specs.append(prepare(machine, random_case(rng)))

    failures = 0
    for index, case in enumerate(specs):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as error:
            failures += 1
            print(f"case {index} null={case.null_record}: FAIL: {error}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"ok: {len(specs)} cases for FUN_553720 (record_room_resolve)")

    if args.mutation_check:
        fixed_count = len(fixed_cases())
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(specs):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= fixed_count:
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"caught {mutation} at case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"ok: {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()