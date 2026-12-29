# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's transmogrify reply at FUN_0056c6a0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python item_transmogrify_reply.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0056c6a0

    0056c6a0  PUSH EBP                        ; a frame and one register kept
    0056c6a1  MOV EBP,ESP
    0056c6a3  PUSH ESI
    0056c6a4  MOV ESI,EDX                     ; ECX the game, EDX the player, one stack word (the item)
    0056c6a6  TEST ESI,ESI                    ; a null player keeps its flag word as it is ...
    0056c6a8  JZ 0x0056c6b1
    0056c6aa  AND dword ptr [ESI + 0xc8],0xffffffbf   ; ... and a real one loses bit 0x40 of +0xc8
    0056c6b1  MOV EAX,dword ptr [EBP + 0x8]   ; the item off the caller's stack ...
    0056c6b4  TEST EAX,EAX
    0056c6b6  JZ 0x0056c6cf                   ; ... none of them, and nothing else but the reply below
    0056c6b8  PUSH EAX                        ; item_transmogrify on it, one word (names.tsv:2600)
    0056c6b9  CALL 0x00563fe0                 ; `ret 4` at 0x5641a9 and 0x5641bd
    0056c6be  TEST EAX,EAX                    ; an item that does not transmogrify sends no event
    0056c6c0  JZ 0x0056c6cf
    0056c6c2  PUSH ESI                        ; unit event 4 on the player, that word behind it
    0056c6c3  MOV EDX,0x4
    0056c6c8  MOV ECX,ESI
    0056c6ca  CALL 0x00553380                 ; `ret 4` at 0x5533c5
    0056c6cf  PUSH 0xffff                     ; five words ...
    0056c6d4  PUSH 0x0
    0056c6d6  PUSH 0x1
    0056c6d8  PUSH 0xff
    0056c6dd  PUSH 0x6af                      ; ... the file string ".\\SKILLS\\Skills.cpp" in EDX (DumpBytes) ...
    0056c6e2  MOV EDX,0x6dab88
    0056c6e7  MOV ECX,ESI
    0056c6e9  CALL 0x005531c0                 ; ... and the player's client out of it (`ret 4` at 0x5531d5)
    0056c6ee  XOR EDX,EDX                     ; one of those four words is popped by the lookup above and ...
    0056c6f0  MOV ECX,EAX
    0056c6f2  CALL 0x0053d220                 ; ... these four are scmd_0x3f_unit's own (`ret 0x10` at 0x53d26d)
    0056c6f7  POP ESI                         ; the register and EBP back over their own words, then out
    0056c6f8  POP EBP
    0056c6f9  RET 0x4

(`Disasm 0056C6A0..0056C740`, the four helpers' `RET` sizes (`0053D220..0053D270`,
`005531C0..00553240`, `00553380..005533E0`, `00563FE0..005641E0`) and the caller site
`0x54c7a6` in `FUN_0054c760` read on 2026-12-22. The five pushes at 0x56c6cf are how
the stack balances: `FUN_005531c0` pops the last one and `FUN_0053d220`, whose `ret
0x10` needs four, reads the rest — net-packets.md:1527's row for that builder. The
caller pushes the item, ECX the game and EDX the player after looking a unit up with
`FUN_00552f60`, which is names.tsv:2642's account; plrmsg_actions.py already hooks this
function as one of `FUN_0054c760`'s callees.)

The claim is that `FUN_0056c6a0` takes ECX the game, EDX the player and one stack word
(the item), keeps EBP and ESI, and clears bit 0x40 of the player's `+0xc8` when that
player is not null. A null item skips both calls below it. An item whose
`FUN_00563fe0` answers with nothing sends no unit event; a real answer sends event 4
on the player with the player as its word, and that happens for a null player too since
nothing tests it there. Every path then asks `FUN_005531c0` for the player's client
with line 0x6af and the file string in EDX, and hands what comes back to
`FUN_0053d220` as its ECX with EDX 0 and the four words 0xff, 1, 0 and 0xffff left on
the stack. EAX leaves with that last answer, ECX with the client and EDX with 0; the
two kept registers come back as they came in. What a hooked helper does beyond
answering is outside this oracle; the memory this function writes is the one dword at
`[player+0xc8]`. Observables are every call in order with ECX, EDX and its stack words,
the seven registers, `ESP`, that dword and the eight bytes below the entry: the two
saved registers and no more, since call traffic goes further down. `--mutation-check`
plants one defect at a time in the model: `clear_bit_is_another_one`,
`clear_mask_leaves_the_bit`, `item_null_still_asks_transmogrify`,
`transmogrify_answer_not_tested`, `null_player_skips_the_event`, `event_id_is_not_four`,
`event_word_is_the_item`, `file_line_is_not_that`, `packet_client_is_the_player`,
`packet_words_reversed`, `packet_id_word_is_not_that`, `registers_not_restored`,
`frame_word_missing` and `return_word_popped_twice`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x56C6A0                             # ECX the game, EDX the player, one stack word (the item)
TRANSMOGRIFY = 0x563FE0                     # one stack word, `ret 4`
UNIT_EVENT = 0x553380                       # fastcall unit and event id, one stack word, `ret 4`
CLIENT_OF = 0x5531C0                        # the player's client out of its record, one stack word (the line)
PACKET = 0x53D220                           # scmd_0x3f_unit: ECX the client, EDX 0, four words, `ret 0x10`
CLEAR_OFFSET = 0xC8                         # AND dword ptr [ESI + 0xc8],0xffffffbf at 0x56c6aa
CLEAR_MASK = 0xFFFF_FFBF                    # that mask: it drops bit 0x40 and keeps the rest
EVENT_ID = 4                                # MOV EDX,0x4 at 0x56c6c3
FILE_LINE = 0x6AF                           # PUSH 0x6af at 0x56c6dd
FILE_TEXT = 0x6DAB88                        # ".\SKILLS\Skills.cpp" (DumpBytes of 2026-12-22)
PACKET_WORDS = (0xFF, 1, 0, 0xFFFF)         # the four words left on the stack for FUN_0053d220
HELPER_WORDS = {TRANSMOGRIFY: 1, UNIT_EVENT: 1, CLIENT_OF: 1, PACKET: 4}
HELPER_NAMES = {TRANSMOGRIFY: "transmogrify", UNIT_EVENT: "event", CLIENT_OF: "client_of",
                PACKET: "packet"}
# Two registers kept below the entry and nothing else; call traffic goes further down.
STACK_DEPTH = 8
ARGUMENT_WORDS = 1
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
UNIT_BASE = emu.HEAP + 0x3000_0000          # the fake player and item this oracle plants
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
    """The registers its caller leaves behind: ECX the game and EDX the player."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed),
            "ecx": mask(case["game"]), "edx": mask(case["player"]), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def event_of(case, mutation):
    """The unit event's registers and word: the player either way it reaches it."""
    unit = mask(case["player"])
    return (mask(case["player"]), mask(5 if mutation == "event_id_is_not_four" else EVENT_ID),
            mask(case["item"] if mutation == "event_word_is_the_item" else unit))


def outcome_of(case, mutation=None):
    """Every call in order with its two registers and its words, plus what the exit leaves."""
    game = mask(case["game"])
    player = mask(case["player"])
    item = mask(case["item"])
    events = []
    if item or mutation == "item_null_still_asks_transmogrify":
        events.append(("transmogrify", game, player, item))
        answer = mask(case["transmogrify_answer"])
    else:
        answer = 0
    if (answer or mutation == "transmogrify_answer_not_tested") and \
            not (player == 0 and mutation == "null_player_skips_the_event"):
        events.append(("event", *event_of(case, mutation)))

    line = mask(0x6AE if mutation == "file_line_is_not_that" else FILE_LINE)
    events.append(("client_of", player, mask(FILE_TEXT), line))
    client = mask(case["client_answer"])
    target = player if mutation == "packet_client_is_the_player" else client
    words = list(PACKET_WORDS)
    if mutation == "packet_words_reversed":
        words.reverse()
    if mutation == "packet_id_word_is_not_that":
        words[0] = 0xFE
    events.append(("packet", target, 0, *words))
    return {"events": events, "eax": mask(case["packet_answer"]), "ecx": target}


def registers_of(case, outcome, mutation=None):
    """The seven registers at the exit: the packet's answer, its client and EDX 0."""
    outgoing = dict(incoming_of(case))
    if mutation == "registers_not_restored":
        outgoing["esi"] = mask(case["player"])      # what ESI held between 0x56c6a4 and the pops
        outgoing["ebp"] = mask(0)
    for name in ("eax", "ecx"):
        outgoing[name] = mask(outcome[name])
    outgoing["edx"] = 0
    return outgoing


def expected_window(case, mutation=None):
    """The eight bytes below the entry: ESI's slot then EBP's."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    incoming = incoming_of(case)

    def word(value):
        return mask(value).to_bytes(4, "little")

    for offset, name in ((0, "esi"), (4, "ebp")):
        if mutation == "frame_word_missing" and name == "ebp":
            continue
        image[offset:offset + 4] = word(incoming[name])
    return bytes(image)


def expected_flag(case, mutation=None):
    """What [player+0xc8] holds afterwards; None when there is no player to write."""
    if mask(case["player"]) == 0:
        return None
    flags = mask(case["flags"])
    if mutation == "clear_mask_leaves_the_bit":
        return flags
    if mutation == "clear_bit_is_another_one":
        return flags & ~0x20
    return flags & CLEAR_MASK


def fixed_cases():
    """A null player, a null item, an item that does not transmogrify and the full reply."""
    def case(number, player_at, item_at, flags, answer, client):
        seed = mask(0x1D0 * number + 43)
        return {"seed": seed, "game": mask(emu.HEAP + 0x3100_0000 + seed), "player": mask(player_at),
                "item": mask(item_at), "flags": mask(flags), "transmogrify_answer": mask(answer),
                "client_answer": mask(client), "packet_answer": mask(0x7B00_0000 + number)}

    heap = UNIT_BASE
    return (case(0, 0, 0, 0x140, 0xAA55_0001, heap + 0x20),          # no player and no item: the reply only
            case(1, heap, 0, 0x0140, 0xAA55_0002, heap + 0x24),      # a player with no item
            case(2, 0, heap + 8, 0x0140, 0, heap + 0x28),            # an item that does not transmogrify
            case(3, 0, heap + 0xC, 0x0140, 0xAA55_0004, heap + 0x2C),   # the event for a null player
            case(4, heap + 4, heap + 0x10, 0x0140, 0xAA55_0005, heap + 0x30),   # the full reply
            case(5, heap + 8, heap + 0x14, 0x0147, 0xAA55_0006, heap + 0x34))       # five other bits besides 0x40


def random_case(rng):
    """A planted player or none, a planted item or none, and any of the three answers."""
    seed = mask(rng.getrandbits(24))
    heap = UNIT_BASE
    return {"seed": seed, "game": rng.choice((0, mask(heap + 0x1000), rng.getrandbits(32))),
            "player": rng.choice((0, mask(heap + 4 * rng.randrange(64)))),
            "item": rng.choice((0, mask(heap + 0x400 + rng.randrange(0x40)))),
            "flags": rng.getrandbits(32),
            "transmogrify_answer": rng.choice((0, mask(heap + 8), rng.getrandbits(32))),
            "client_answer": rng.choice((0, mask(heap + 0x40), rng.getrandbits(32))),
            "packet_answer": rng.getrandbits(32)}


class Rig:
    """One emulator with the four helpers hooked; this function's own write is the only memory one."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {address: 0 for address in HELPER_WORDS}
        for address, words in HELPER_WORDS.items():
            self.machine.hook(address, lambda machine, helper=address: self.on_helper(machine, helper), words)

    def on_helper(self, machine, address):
        """Each records its two registers and its words, then answers from the case."""
        count = HELPER_WORDS[address]
        given = tuple(mask(machine.arg(index)) for index in range(count))
        registers = (mask(machine.mu.reg_read(UC_X86_REG_ECX)), mask(machine.mu.reg_read(UC_X86_REG_EDX)))
        self.events.append((HELPER_NAMES[address], *registers, *given))
        if address == TRANSMOGRIFY:
            return self.answers[TRANSMOGRIFY]
        if address == CLIENT_OF:
            return self.answers[CLIENT_OF]
        return self.answers[PACKET]

    def plant(self, case):
        """A fresh frame under this call's entry, the player's flag word and the three answers."""
        machine = self.machine
        for address in HELPER_WORDS:
            self.answers[address] = 0
        self.answers[TRANSMOGRIFY] = mask(case["transmogrify_answer"])
        self.answers[CLIENT_OF] = mask(case["client_answer"])
        self.answers[PACKET] = mask(case["packet_answer"])
        self.events = []
        machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        player = mask(case["player"])
        if player:
            machine.w32(player + CLEAR_OFFSET, mask(case["flags"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        incoming = incoming_of(case)
        machine.call(FUNC, mask(case["item"]), limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        mu = machine.mu
        player = mask(case["player"])
        return {"events": list(self.events),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "window": bytes(mu.mem_read(WINDOW_BASE, STACK_DEPTH)),
                "flags": mask(machine.r32(player + CLEAR_OFFSET)) if player else None}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = outcome_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} player={'null' if not case['player'] else hex(case['player'])} "
                 f"item={'null' if not case['item'] else hex(case['item'])} flags={case['flags']:#x}")
        if got["events"] != want["events"]:
            return f"{where} calls: got={got['events']} want={want['events']}"
        for name, expected_word in registers_of(case, want, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        # `RET 0x4` takes the return word and the caller's item; a doubled pop would take one more.
        want_esp = mask(ENTRY_ESP + 4 * (1 + ARGUMENT_WORDS)
                        + (4 if mutation == "return_word_popped_twice" else 0))
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_flags = expected_flag(case, mutation)
        if got["flags"] != want_flags:
            return (f"{where} [player+0xc8]: got={got['flags']} want={want_flags}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("clear_bit_is_another_one", "clear_mask_leaves_the_bit", "item_null_still_asks_transmogrify",
             "transmogrify_answer_not_tested", "null_player_skips_the_event", "event_id_is_not_four",
             "event_word_is_the_item", "file_line_is_not_that", "packet_client_is_the_player",
             "packet_words_reversed", "packet_id_word_is_not_that", "registers_not_restored",
             "frame_word_missing", "return_word_popped_twice")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} item_transmogrify_reply ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()