# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's object-event retry FUN_005956c0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python object_event_retry.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005956c0

    005956c0  PUSH ESI
    005956c1  MOV ESI,ECX                  ; the record
    005956c3  MOV EAX,[ESI + 0x18]         ; its quest data block
    005956c6  PUSH EDI
    005956c7  PUSH EAX
    005956c8  PUSH ESI
    005956c9  MOV EDI,EDX                  ; the word this call carries
20→   005956cb  CALL 0x005954f0              ; (record, data block): `MOV ESP,EBP / POP EBP / RET 0x8`
    005956d0  MOV EAX,[ESI + 0x18]
    005956d3  CMP byte ptr [EAX + 0x118],0x0
    005956da  JZ 0x005956ff                ; either of those two bytes ends it here
    005956dc  CMP byte ptr [EAX + 0x119],0x0
    005956e3  JNZ 0x005956ff
    005956e5  MOV ECX,[ESI + 0x4]          ; the game block behind the record
    005956e8  MOV EDX,[ECX + 0xa8]         ; its frame word ...
    005956ee  PUSH 0x0
    005956f0  PUSH 0x0
    005956f2  ADD EDX,0xa                  ; ... plus ten is the third word
25→   005956f5  PUSH EDX
    005956f6  PUSH 0x7                     ; event 7, and two more zeros with it
    005956f8  MOV EDX,EDI
    005956fa  CALL 0x005417d0              ; ECX the game block, EDX that word, RET 0x10
    005956ff  POP EDI
    00595700  POP ESI
    00595701  RET                          ; and its answer is what this function answers

(`Disasm 005956C0..00595780`, 43 instructions, read on 2026-12-21; the next function starts at
0x595710. Both callees were read the same day: FUN_005954f0 ends `MOV ESP,EBP / POP EBP / RET 0x8`
at 0x5956b6 so it takes two words and cleans them itself, and FUN_005417d0 is the thirty bytes at
0x5417d0 ending `RET 0x10`, so it takes four. quests-act1.md:875 and quest-object-event-dispatch.md:36
carry this name as the object-event-7 retry.) XrefsTo lists no reference outside the event dispatch;
d2d has no counterpart compared here (not compared).

Both callees are hooked, so the claim is their argument lists, the two flag bytes that gate the retry,
the frame word's ten and the answer this function hands back: that callee's own when the retry runs
and the quest data block's pointer when it does not. Observables: those two logs, the record block,
the quest data block and the game block whole, both stack windows either side of the entry `ESP` (the
words each call pushed stay there once it has returned), seven registers and `ESP`. Fixed cases walk
a record whose retry runs, one stopped by its first flag byte, one stopped by its second and one where
that retry answers nothing over a frame word of -10. `--mutation-check` plants one defect at a time in
the model: `first_call_skipped`, `first_call_arguments_swapped`, `first_call_data_word_is_the_game_block`,  # noqa: E501
`retry_test_inverted`, `retry_uses_one_byte_only`, `event_number_wrong`, `frame_bias_wrong`,
`frame_read_one_offset_up`, `frame_read_one_offset_down`, `second_call_registers_swapped`,
`second_call_words_short`, `answer_is_the_data_block`, `answer_normalised_to_one`, `esi_not_restored`,
`edi_not_restored`, `ecx_left_as_it_came`, `edx_clobbered`, `ebx_clobbered`, `ebp_touched`,
`record_written`, `data_block_written`, `game_block_written`, `leftover_words_missing` and
`esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x5956C0                          # the retry: ECX a record, EDX the word it carries
FIRST = 0x5954F0                         # (record, data block), two words it cleans itself
RETRY = 0x5417D0                         # ECX and EDX plus four words, RET 0x10
EVENT = 7                                # the object event number of that retry
FLAG_ONE_OFF = 0x118                     # either byte of the quest data block stops it
FLAG_TWO_OFF = 0x119
RECORD_GAME_OFF = 0x4                    # the game block behind a record
RECORD_DATA_OFF = 0x18                   # and its quest data block
GAME_FRAME_OFF = 0xA8                    # that block's frame word
FRAME_BIAS = 0xA
FIRST_RETURNS_TO = 0x5956D0              # the words those two calls leave below the entry ESP
RETRY_RETURNS_TO = 0x5956FF

RECORD = emu.HEAP + 0x50000              # the record these cases pass
DATA = emu.HEAP + 0x60000                # its quest data block
GAME = emu.HEAP + 0x70000                # the game block behind it
RECORD_SIZE = 0x40
DATA_SIZE = 0x180
GAME_SIZE = 0xC0
STACK_DEPTH = 0x30                       # deep enough for every word this function pushes below it
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word; this function takes none
ESP_AFTER_RET = SP_INIT                  # a bare RET puts it back where it was
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read signed."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(seed, carried):
    """The registers a caller leaves behind; this function saves ESI and EDI only."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": RECORD, "edx": carried,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


class Case:
    """A record, the two flag bytes of its quest data block and what that retry answers."""

    def __init__(self, seed=1, flag_one=1, flag_two=0, frame_word=0x14, answer=0x1234, carried=0xE7):
        self.seed = seed
        self.flag_one = flag_one & 0xFF
        self.flag_two = flag_two & 0xFF
        self.frame_word = mask(frame_word)
        self.answer = mask(answer)
        self.carried = mask(carried)

    def __repr__(self):
        return (f"seed {self.seed} flags {self.flag_one:#x}/{self.flag_two:#x} "
                f"frame {signed(self.frame_word)} answer {self.answer:#x}")


def fixed_cases():
    """A record whose retry runs, one stopped by its first flag byte being clear, one stopped by its
    second being set and one where that retry answers nothing over a frame word of -10."""
    return (Case(1), Case(2, flag_one=0), Case(3, flag_two=1),
            Case(4, frame_word=-FRAME_BIAS, answer=0))


def random_case(rng):
    """Either flag set and words of either sign."""
    return Case(rng.getrandbits(24), rng.choice((0, 0, 1, 0x80)), rng.choice((0, 0, 1, 0xFF)),
                rng.choice((0, 0x14, -FRAME_BIAS, rng.getrandbits(32))),
                rng.choice((0, 1, 0x1234, rng.getrandbits(32))), rng.getrandbits(16))


def record_bytes(case):
    """The planted record: pattern everywhere and the two blocks this function reads behind it."""
    body = bytearray(pattern(RECORD_SIZE, mask(case.seed)))
    body[RECORD_GAME_OFF: RECORD_GAME_OFF + 4] = dword(GAME)
    body[RECORD_DATA_OFF: RECORD_DATA_OFF + 4] = dword(DATA)
    return bytes(body)


def data_bytes(case):
    """The planted quest data block, with those two flag bytes and pattern everywhere else."""
    body = bytearray(pattern(DATA_SIZE, mask(case.seed + DATA)))
    body[FLAG_ONE_OFF] = case.flag_one
    body[FLAG_TWO_OFF] = case.flag_two
    return bytes(body)


def game_bytes(case):
    """The planted game block, with that frame word and pattern everywhere else."""
    body = bytearray(pattern(GAME_SIZE, mask(case.seed + GAME)))
    body[GAME_FRAME_OFF: GAME_FRAME_OFF + 4] = dword(case.frame_word)
    return bytes(body)


def retried(case, mutation=None):
    """Whether that retry runs as this implementation reads it: its first flag byte set and its
    second clear.

    `retry_test_inverted` answers the opposite and `retry_uses_one_byte_only` looks at its first flag
    byte alone, which differs when the second is set.
    """
    if mutation == "retry_test_inverted":
        return not (case.flag_one != 0 and case.flag_two == 0)
    if mutation == "retry_uses_one_byte_only":
        return case.flag_one != 0
    return case.flag_one != 0 and case.flag_two == 0


def frame_word_of(case, mutation=None):
    """The word that retry is given: the game block's own plus ten."""
    bias = 0xB if mutation == "frame_bias_wrong" else FRAME_BIAS
    offset = GAME_FRAME_OFF + {"frame_read_one_offset_up": 4,
                               "frame_read_one_offset_down": -4}.get(mutation, 0)
    body = game_bytes(case)
    assert len(body[offset: offset + 4]) == 4
    return mask(int.from_bytes(body[offset: offset + 4], "little") + bias)


def first_call_of(case, mutation=None):
    """The two words the first call is given."""
    if mutation == "first_call_arguments_swapped":
        return (DATA, RECORD)
    if mutation == "first_call_data_word_is_the_game_block":
        return (RECORD, GAME)
    return (RECORD, DATA)


def retry_words(case, mutation=None):
    """The four words that retry is given beside its two registers."""
    frame = frame_word_of(case, mutation)
    if mutation == "event_number_wrong":
        return (EVENT - 1, frame, 0, 0)
    if mutation == "second_call_words_short":
        return (EVENT, frame, 0)
    return (EVENT, frame, 0, 0)


def events_for(case, mutation=None):
    """The two logs as this implementation reads them."""
    events = ()
    if mutation != "first_call_skipped":
        first, second = first_call_of(case, mutation)
        events += (("first", (mask(first), mask(second))),)
    if not retried(case, mutation):
        return events

    registers = (GAME, case.carried)
    if mutation == "second_call_registers_swapped":
        registers = (case.carried, GAME)
    words = tuple(mask(word) for word in retry_words(case, mutation))
    while len(words) < 4:
        words += (0,)
    return events + (("retry", registers + words),)


def answer_of(case, mutation=None):
    """What this function answers: that retry's own when it runs, the data block's pointer when not."""
    if not retried(case, mutation):
        return DATA
    if mutation == "answer_is_the_data_block":
        return DATA
    if mutation == "answer_normalised_to_one":
        return 1 if case.answer else 0
    return case.answer


def registers_of(case, mutation=None):
    """The registers it leaves."""
    incoming = incoming_of(case.seed, case.carried)
    goes = retried(case, mutation)
    outgoing = dict(incoming, eax=answer_of(case, mutation))
    if goes and mutation != "ecx_left_as_it_came":
        outgoing["ecx"] = GAME                                      # the game block that call took
    for name in ("esi", "edi"):
        if mutation == name + "_not_restored":
            outgoing[name] = 0x11000000 + (case.seed & 0xFFFF)
    for name in ("edx", "ebx"):
        if mutation == name + "_clobbered":
            outgoing[name] = 0x12000000 + (case.seed & 0xFFFF)
    if mutation == "ebp_touched":
        outgoing["ebp"] = ENTRY_ESP - 4
    return {name: outgoing[name] for name in REGISTERS}


def below_window(case, mutation=None):
    """The stack below the entry `ESP`: the two saved registers and every word a call pushed."""
    incoming = incoming_of(case.seed, case.carried)
    below = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    below[STACK_DEPTH - 4: STACK_DEPTH] = dword(incoming["esi"])           # its own POP leaves these
    below[STACK_DEPTH - 8: STACK_DEPTH - 4] = dword(incoming["edi"])

    if mutation != "first_call_skipped":
        first, second = first_call_of(case, mutation)
        below[STACK_DEPTH - 12: STACK_DEPTH - 8] = dword(second)           # its two words ...
        below[STACK_DEPTH - 16: STACK_DEPTH - 12] = dword(first)            # ... then its return word
        below[STACK_DEPTH - 20: STACK_DEPTH - 16] = dword(FIRST_RETURNS_TO)

    if retried(case, mutation):
        pushed = tuple(retry_words(case, mutation))[::-1]                   # the last pushed first
        for index, value in enumerate(pushed):
            below[STACK_DEPTH - 12 - index * 4: STACK_DEPTH - 8 - index * 4] = dword(value)
        if mutation != "leftover_words_missing":
            slot = STACK_DEPTH - 12 - len(pushed) * 4
            below[slot: slot + 4] = dword(RETRY_RETURNS_TO)                 # and that call's return
    return bytes(below)


def above_window(case):
    """The stack above the entry `ESP`: the harness's return word, this function taking none."""
    above = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")
    return bytes(above)


def model(case, mutation=None):
    """The observables for that record."""
    blocks = {"record": record_bytes(case), "data": data_bytes(case), "game": game_bytes(case)}
    for key, name in (("record", "record"), ("data", "data_block"), ("game", "game_block")):
        if mutation == name + "_written":
            blocks[key] = b"\x00\x00\x00\x00" + blocks[key][4:]

    return {"events": events_for(case, mutation), **blocks, "below": below_window(case, mutation),
            "above": above_window(case), "registers": registers_of(case, mutation),
            "esp": ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0)}


MUTATIONS = ("first_call_skipped", "first_call_arguments_swapped",
             "first_call_data_word_is_the_game_block", "retry_test_inverted",
             "retry_uses_one_byte_only", "event_number_wrong", "frame_bias_wrong",
             "frame_read_one_offset_up", "frame_read_one_offset_down", "second_call_registers_swapped",
             "second_call_words_short", "answer_is_the_data_block", "answer_normalised_to_one",
             "esi_not_restored", "edi_not_restored", "ecx_left_as_it_came", "edx_clobbered",
             "ebx_clobbered", "ebp_touched", "record_written", "data_block_written",
             "game_block_written", "leftover_words_missing", "esp_off_by_four")


class Rig:
    """One emulator; both callees hooked with the words each one pops itself."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        self.answer = 0x1234
        machine.hook(FIRST, lambda current: self.on_first(current), 2)
        machine.hook(RETRY, lambda current: self.on_retry(current), 4)

    def on_first(self, machine):
        """The record and its quest data block."""
        self.events += (("first", (mask(machine.arg(0)), mask(machine.arg(1)))),)
        return 0

    def on_retry(self, machine):
        """Its two registers and the four words behind them."""
        mu = machine.mu
        carried = tuple(mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                        for name in ("ecx", "edx"))
        words = tuple(mask(machine.arg(index)) for index in range(4))
        self.events += (("retry", carried + words),)
        return self.answer

    def run(self, case):
        """Plant the three blocks and both stack windows for that case, then call."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.answer = case.answer
        mu.mem_write(RECORD, record_bytes(case))
        mu.mem_write(DATA, data_bytes(case))
        mu.mem_write(GAME, game_bytes(case))
        mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, mask(case.seed)))
        mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, mask(case.seed)))

        machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(case.seed, case.carried))
        return {"events": self.events, "record": bytes(mu.mem_read(RECORD, RECORD_SIZE)),
                "data": bytes(mu.mem_read(DATA, DATA_SIZE)),
                "game": bytes(mu.mem_read(GAME, GAME_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "events":
        return f"got={found!r} want={want!r}"
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "record", "data", "game", "below", "above", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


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

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} object_event_retry "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()