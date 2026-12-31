# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00597c70 (merc_send_57) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python merc_send_57.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00597c70

FUN_00597c70 sends the S->C packet 0x57 for one monster: ESI the unit and one stack word — a client
record, which its own `RET 4` pops. The mask test `FUN_00573540(unit, 1)` (the word at its data +0x5c
against that mask, monsters.md:995) answers 0 and nothing goes out; so does a unit whose record
`FUN_005A0120` does not give.

Past those the packet's words are gathered: `MOVZX EBX,AX` keeps the low word of `FUN_005A0140`'s
answer (the two bytes at its record's +20, names.tsv:2819), the record's byte at +2 becomes EDI and
its first two bytes a 16-bit id built by hand out of `MOV AL,[record]` and `MOV AH,[record+1]`. That
id lands in `[EBP-4]`, the slot its opening `PUSH ECX` left behind — the incoming ECX is never read on
any path. `FUN_005A0180` then runs as the champion flag test with a mask of 4 (`MOV EDX,0x4`; drops.md
"A monster flag test"), and `MOVZX EAX,AX` cuts its answer to a word before that word goes anywhere.

`MOV EDX,0x4` at 0x597cac never reaches the packet: the two branches after that call both give EDX a
value of their own — the unit's +0xc when it is not null and -1 when it is. Then `FUN_0053D880`
(scmd_0x57, names.tsv:2340) runs on five stack words — 1, that read word, the id, the record's byte
and the flag test's answer — with ECX this function's own stack word and EDX as above. The packet it
builds is 0x57 with that u32 behind it, then the four words and the 1 (net-packets.md:1534). ESI keeps
the unit; `POP EBX` and `POP EDI` before `MOV ESP,EBP` give those two back what they were given.

Its only call site is 0x5983c5 in `FUN_00598220` (unnamed-frontier.md). d2d has no counterpart to this
send yet.

The oracle plants the unit's own block — its +0xc word and a pattern elsewhere — and the record block
whose three bytes it reads, then hooks all five callees: each records what it was given and answers a
word the case planted, the send recording its ECX, EDX and all five stack words. Observables are that
event stream in order, and EAX, EBX, ECX, EDX, ESI, EDI, EBP and ESP at the return; those registers
carry this function's own words, so a wrong one shows even where the packet still looks right. Fixed
cases cover the mask test refusing, a full send, a record that is not there, a unit with no block at
all (ESI null, so EDX takes -1) beside one whose +0xc word is itself 0, and answers whose high halves
differ from their low ones; random cases re-roll all of them. Twelve bends of `--mutation-check` each
move one decision:
`the_mask_test_is_asked_about_with_another_word`, `a_refusal_still_sends`, `an_absent_record_still_sends`,
`the_id_takes_the_records_other_two_bytes`, `the_stored_word_comes_from_the_record`,
`the_flag_test_asks_about_another_kind`, `a_null_unit_takes_the_word_four`,
`the_flag_answer_is_not_cut_to_a_word`, `the_packet_words_change_places`,
`the_first_packet_word_is_not_one`, `the_client_record_comes_from_the_unit` and
`ebx_and_edi_come_back_with_what_it_used`. The five callees are stubbed, so their own bodies — the
record lookups and the packet builder among them — are traced rather than run here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x597C70

WORDS = 1                        # one stack word, and the function's own `RET 4` pops it again
UNIT_SIZE = 0x30                 # the only word of the unit this function reads is +0xc
RECORD_SIZE = 0x10               # its first three bytes go into the packet

MASK_TEST = 0x573540             # the unit's data +0x5c against a mask (monsters.md:995)
RECORD_OF = 0x5A0120             # the record behind that unit; 0 when there is none
STORED_WORD = 0x5A0140           # a monster's stored word at the link's +0x20
FLAG_TEST = 0x5A0180             # the champion flag test, with a mask of 4 (drops.md)
SEND = 0x53D880                  # scmd_0x57: five stack words and ECX/EDX (names.tsv:2340)

UNIT_WORD = 0xC                  # what EDX takes when the unit is not null
MASK_ONE = 1                     # the mask the first test is asked about
FLAG_MASK = 4                    # and the one the champion test is asked about
LIMIT = 4000

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)
# Its epilogue sets ESP from EBP, so the pushes and that local all cancel: only its own `RET 4` pops.
FINAL_ESP = ENTRY_ESP + 4 + 4 * WORDS
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")}


class World:
    """Plants the unit's block and the record block."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        (unit_word, record_bytes, mask_answer, record_at, stored, flag_answer, client,
         send_answer, unit_at) = spec
        machine = self.machine
        unit = machine.alloc(UNIT_SIZE) if unit_at else 0
        if unit_at:
            image = bytearray(pattern_image(0xD2D5_0000, UNIT_SIZE))
            image[UNIT_WORD:UNIT_WORD + 4] = (unit_word & 0xFFFFFFFF).to_bytes(4, "little")
            machine.mu.mem_write(unit, bytes(image))
        record = machine.alloc(RECORD_SIZE) if record_at else 0
        if record_at:
            image = bytearray(pattern_image(0xFACE_0000, RECORD_SIZE))
            for offset, value in enumerate(record_bytes):
                image[offset] = value & 0xFF
            machine.mu.mem_write(record, bytes(image))
        return {"unit": unit, "unit_word": unit_word, "record": record,
                "record_bytes": list(record_bytes),
                "mask_answer": mask_answer, "stored": stored, "flag_answer": flag_answer,
                "client": client, "send_answer": send_answer}


def pattern_image(pattern, size):
    """A planted block: that pattern in every word of it, and no zero byte anywhere."""
    image = bytearray()
    for offset in range(0, size + 3, 4):
        word = ((pattern + offset * 11) & 0x7FFF_FFFF | 0x8000_0000 | 0x0101_0101) & 0xFFFF_FFFF
        image += word.to_bytes(4, "little")
    return bytes(image[:size])


ECX = x86_const.UC_X86_REG_ECX        # every one of these callees is a fastcall: ECX and EDX
EDX = x86_const.UC_X86_REG_EDX


class Rig:
    """Hooks the five callees; each records what it was given and answers a planted word."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = {}
        machine.hook(MASK_TEST, self.on_mask_test, 0)
        machine.hook(RECORD_OF, self.on_record_of, 0)
        machine.hook(STORED_WORD, self.on_stored_word, 0)
        machine.hook(FLAG_TEST, self.on_flag_test, 0)
        machine.hook(SEND, self.on_send, 5)

    def begin(self, case):
        """Plant this case's answers and start recording."""
        self.answers = {"mask": case["mask_answer"], "record": case["record"],
                        "stored": case["stored"], "flag": case["flag_answer"],
                        "send": case["send_answer"]}
        self.events = []

    def on_mask_test(self, machine):
        self.events.append(("mask", (machine.mu.reg_read(ECX), machine.mu.reg_read(EDX))))
        return self.answers["mask"]

    def on_record_of(self, machine):
        self.events.append(("record", (machine.mu.reg_read(ECX),)))
        return self.answers["record"]

    def on_stored_word(self, machine):
        self.events.append(("stored", (machine.mu.reg_read(ECX),)))
        return self.answers["stored"]

    def on_flag_test(self, machine):
        self.events.append(("flag", (machine.mu.reg_read(ECX), machine.mu.reg_read(EDX))))
        return self.answers["flag"]

    def on_send(self, machine):
        given = [machine.arg(index) & 0xFFFFFFFF for index in range(5)]
        self.events.append(("send", (machine.mu.reg_read(ECX), machine.mu.reg_read(EDX), *given)))
        return self.answers["send"]


ECX = x86_const.UC_X86_REG_ECX        # every one of these callees is a fastcall: ECX and EDX
EDX = x86_const.UC_X86_REG_EDX


def registers_of(eax, ecx, edx, case, bend):
    """The eight registers at the return: what this function's own code leaves in them.

    EBX and EDI were pushed before they carried anything, so both come back as they were found.
    """
    registers = dict(KEEP)
    if bend == "ebx_and_edi_come_back_with_what_it_used":
        registers.update({"ebx": case["stored"] & 0xFFFF, "edi": case["record_bytes"][2]})
    registers.update({"eax": eax & 0xFFFFFFFF, "ecx": ecx & 0xFFFFFFFF, "edx": edx & 0xFFFFFFFF,
                      "esi": case["unit"], "esp": FINAL_ESP})
    return registers


def expected_of(case, bend=None):
    """What the call leaves: its calls in order and what each register holds after it."""
    events = []
    unit = case["unit"]

    mask = FLAG_MASK if bend == "the_mask_test_is_asked_about_with_another_word" else MASK_ONE
    answer = case["mask_answer"]
    events.append(("mask", (unit, mask)))
    if answer == 0 and bend != "a_refusal_still_sends":
        # The mask test's own answer is what EAX still holds on the way out.
        return (events, registers_of(answer, unit, MASK_ONE, case, bend))

    record_at = case["record"]
    events.append(("record", (unit,)))
    if not record_at and bend != "an_absent_record_still_sends":
        return (events, registers_of(record_at, unit, MASK_ONE, case, bend))

    stored = case["stored"]
    events.append(("stored", (unit,)))
    flag_mask = 8 if bend == "the_flag_test_asks_about_another_kind" else FLAG_MASK
    flag_answer = case["flag_answer"]
    events.append(("flag", (unit, flag_mask)))

    # The packet's words: the stored word, the id out of the record and its byte at +2.
    if bend == "the_stored_word_comes_from_the_record":
        stored = int.from_bytes(bytes(case["record_bytes"][:2]), "little")
    source = case["record_bytes"][1:3] if bend == "the_id_takes_the_records_other_two_bytes" \
        else case["record_bytes"][:2]
    identifier = int.from_bytes(bytes(source), "little")
    record_byte = case["record_bytes"][2]

    # Both branches after the flag test give EDX a word of their own; the 0x4 above them never lands.
    sent_edx = -1 if not unit else case["unit_word"]
    if bend == "a_null_unit_takes_the_word_four" and not unit:
        sent_edx = 4
    # That test's answer is cut to a word before it goes anywhere: the high half never reaches it.
    flag_word = flag_answer if bend == "the_flag_answer_is_not_cut_to_a_word" else flag_answer & 0xFFFF

    words = [1, stored & 0xFFFF, identifier, record_byte, flag_word]
    if bend == "the_first_packet_word_is_not_one":
        words[0] = 0
    if bend == "the_packet_words_change_places":
        words[1], words[2] = words[2], words[1]

    client = unit if bend == "the_client_record_comes_from_the_unit" else case["client"]
    events.append(("send", (client, sent_edx & 0xFFFFFFFF, *words)))
    return (events, registers_of(case["send_answer"], client, sent_edx, case, bend))


def describe(event):
    """One recorded call as words a reader can compare."""
    label = event[0]
    given = event[1]
    return f"{label} with {', '.join(f'{word:#x}' for word in given)}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls and the eight registers."""
    events, registers = expectation
    diffs = []
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if tuple(got_event) != tuple(want_event):
            diffs.append(f"call {index + 1} is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One send over its unit; what the calls were and the registers after it."""
    try:
        machine.call(FUNC, case["client"], limit=LIMIT,
                     regs={**KEEP, "esi": case["unit"]})
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got.update({"fault": ""})
    return got


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    events, registers = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, (events, registers), got)


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_mask_test_is_asked_about_with_another_word": "the first test is asked about another mask",
    "a_refusal_still_sends": "a unit the mask test refuses still has its packet sent",
    "an_absent_record_still_sends": "a unit with no record still has its packet sent",
    "the_id_takes_the_records_other_two_bytes": "the id is built from the record's bytes 1 and 2",
    "the_stored_word_comes_from_the_record": "the stored word comes out of the record",
    "the_flag_test_asks_about_another_kind": "the champion test asks about another kind",
    "a_null_unit_takes_the_word_four": "a null unit sends 4 rather than -1",
    "the_flag_answer_is_not_cut_to_a_word": "that packet word keeps the flag test's high half",
    "the_packet_words_change_places": "two of the packet's words change places",
    "the_first_packet_word_is_not_one": "the last packet word is not 1",
    "the_client_record_comes_from_the_unit": "the client record comes out of the unit",
    "ebx_and_edi_come_back_with_what_it_used": "EBX and EDI come back holding what it used",
}


def make_case(rng):
    """A unit word, three record bytes, three answers and a client record."""
    return [rng.choice([0, rng.randrange(1, 0xF000_0000)]),
            [rng.randrange(0x100) for _ in range(3)],
            rng.choice([0, 1, 2, rng.randrange(1, 0x1_0000)]),
            rng.random() > 0.2,
            rng.choice([0, rng.randrange(1, 0x1_0000), rng.randrange(1, 0xFFFF)]),
            rng.choice([0, 4, rng.randrange(1, 0x1_0000)]),
            rng.randrange(0x1000_0000, 0x7F00_0000), rng.randrange(1, 0xF000_0000),
            rng.random() > 0.15]


def fixed_cases():
    """One case per path.

    Each is a plant spec: the unit's +0xc word, the three record bytes the packet reads, what the mask
    test answers, whether the record lookup gives one, the stored word, what the champion test answers
    and the client record it sends to, the word the send answers with, and whether the unit has a block
    at all — without one ESI stays null and EDX takes -1 rather than that word.
    """
    return [
        (0x1111_2222, [0xAA, 0xBB, 0xCC], 0, 0x4321_0000, 0x1234, 4, 0x5678_0000,
         0x9AAA_0001, 1),                                                 # the mask test refuses
        (0x1111_2222, [0xAA, 0xBB, 0xCC], 1, 0x4321_0000, 0x1234, 4, 0x5678_0000,
         0x9AAA_0002, 1),                                                 # the full send
        (0x1111_2222, [0xAA, 0xBB, 0xCC], 1, 0, 0x1234, 4, 0x5678_0000,
         0x9AAA_0003, 1),                                                 # no record
        (0, [0x11, 0x22, 0x33], 1, 0x4321_0000, 0x4444, 0x0004_0000, 0x5678_0000,
         0x9AAA_0004, 0),                                          # a unit with no block behind it
        (0, [0x11, 0x22, 0x33], 1, 0x4321_0000, 0x4444, 0x0004_0000,
         0x5678_0000, 0x9AAA_0006, 1),                      # a block whose +0xc word is itself 0
        (0x9999_AAAA, [0x00, 0xFF, 0x7F], 2, 0x4321_0000, 0xABCD, 0x0100_0100,
         0x5678_0000, 0x9AAA_0005, 1),                                          # high halves set
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    refusals = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        refusals += int(spec[2] == 0 or not spec[3])
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} merc_send_57 "
          f"({len(fixed)} of them fixed, {refusals} sending nothing)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed)]):
            problem = mutated_check(world, rig, machine, spec, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()