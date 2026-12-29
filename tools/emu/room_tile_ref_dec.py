# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's room tile reference drop at FUN_0061b690 against a model of it.

Run: cd tools/emu && ./.venv/bin/python room_tile_ref_dec.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0061b690

    0061b690  PUSH EBP                       ; a frame, no register left for the caller
    0061b691  MOV EBP,ESP
    0061b693  PUSH ESI                       ; two registers kept and three stack words
    0061b694  PUSH EDI
    0061b695  MOV EDI,EDX                    ; EDX the id, ECX the act ...
    0061b697  MOV ESI,ECX
    0061b699  PUSH EDI
    0061b69a  PUSH ESI
    0061b69b  CALL 0x00642bb0                ; ... asked for the act's level (drlg.md:1945, RET 0x8)
    0061b6a0  MOV ECX,dword ptr [EBP + 0x10] ; a third stack word ...
    0061b6a3  TEST ECX,ECX
    0061b6a5  JZ 0x0061b6b4                  ; ... null counts as no room at all
    0061b6a7  MOV EDX,dword ptr [ECX + 0x58]
    0061b6aa  CMP dword ptr [EDX + 0x1d0],EDI
    0061b6b0  JZ 0x0061b6b4                  ; ... and one of another act counts as none
    0061b6b2  XOR ECX,ECX
    0061b6b4  MOV EDX,dword ptr [EBP + 0xc]  ; the first two stack words are a room's coordinates
    0061b6b7  PUSH EAX                       ; (act, room, level) for FUN_00642c30 (drlg.md:2062)
    0061b6b8  PUSH ECX
    0061b6b9  MOV ECX,dword ptr [EBP + 0x8]
    0061b6bc  PUSH ESI
    0061b6bd  CALL 0x00642c30                ; RET 0xc, so its three words are the caller's
    0061b6c2  MOV ESI,EAX                    ; the room it found ...
    0061b6c4  TEST ESI,ESI
    0061b6c6  JZ 0x0061b6e9                  ; ... or none: nothing to drop
    0061b6c8  MOVZX EAX,word ptr [ESI + 0xe] ; its count at +0xe is a word, and zero is already empty
    0061b6cc  TEST AX,AX
    0061b6cf  JZ 0x0061b6e9
    0061b6d1  ADD EAX,-0x1
    0061b6d4  MOV ECX,ESI
    0061b6d6  MOV word ptr [ESI + 0xe],AX    ; one less, and only that word
    0061b6da  CALL dword ptr [0x00744398]    ; hook table entry 1 (drlg.md:1567 names 0x744394's), ECX the room
    0061b6e0  MOV DL,0x2
    0061b6e2  MOV ECX,ESI
    0061b6e4  CALL 0x0061b5b0                ; the release of drlg.md:1567, status 2
    0061b6e9  POP EDI                        ; ESI, EDI and EBP back as they came in
    0061b6ea  POP ESI
    0061b6eb  POP EBP
    0061b6ec  RET 0xc

(`Disasm 0061B690..0061B780`, `Disasm 00642BB0..00642C00` for its `RET 0x8`,
`Disasm 0061A0C0..0061A130` for the caller and `DumpBytes 0x744394..0x7443a8` — four
pointers, 0x61b530, 0x61b540, 0x61b550 and 0x61b560, so `CALL dword ptr [0x744398]`
reaches `FUN_0061b540` in stock data. All read on 2026-12-22. `XrefsTo 0061B690` gives
one caller, `FUN_0061a0c0` at 0x61a106, which pushes three words and takes the act from
`[[its arg]+0x48]`; names.tsv:3245 and unnamed-frontier.md:392 said only "only caller".)

The claim is that `FUN_0061b690` takes two registers (the act in ECX, the id in EDX) and
three stack words (`RET 0xc`, so its caller pushes them), asks FUN_00642bb0 for the act's
level with those two, and takes the third word as a room only when `[word+0x58]`'s `+0x1d0`
holds that same id. FUN_00642c30 then gets the first two words as coordinates, this
function's ECX as the act, that room or 0 and the level just found. A null answer there
drops nothing; otherwise a count of zero at `+0xe` also drops nothing and answers 0, while
a nonzero count goes one lower — a word store, so only `+0xe` and `+0xf` change — and then
hook table entry 1 is called with the room in ECX before FUN_0061b5b0 releases it at
status 2. EDX comes back as that coordinate with 2 in its low byte, EAX with the release's
answer on that path, and the three saved registers come back as they came in.

Observables are every call in order with what it is given (the stack words and ECX, EDX at
each), the seven registers where the run stops, `ESP` on the way out, the dwords at
`+0x8`, `+0xe` and `+0x14` of the room (so a store wider than the count word shows) and
the twelve bytes below the entry: EDI's, ESI's and EBP's saved slots. The four callees are
hooked with their own stack counts and answer from the case, so what they leave in the
other registers is theirs, not this function's. `--mutation-check` plants one defect at a
time in the model: `search_call_missing`, `search_words_swapped`,
`match_kept_without_the_compare`, `match_compared_at_another_offset`,
`level_word_goes_missing`, `count_test_is_gone`, `count_untouched`,
`ref_hook_call_missing`, `release_code_is_not_two`, `release_takes_no_record`,
`high_bytes_of_edx_are_cleared`, `full_path_returns_the_room_find_answer`,
`esi_leaves_with_the_room` and `return_pops_one_word_short`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x61B690                             # two registers and three stack words
SEARCH = 0x642BB0                           # (act, id), RET 0x8 at 0x642bdb: the act's level
ROOM_FIND = 0x642C30                        # (x, y in ECX/EDX; act, room, level), RET 0xc
RELEASE = 0x61B5B0                          # (ECX the room, DL a status), bare RET at 0x61b604
REF_SLOT = 0x744398                         # hook table entry 1; stock data holds FUN_0061b540
RELEASE_CODE = 2                            # MOV DL,0x2 at 0x61b6e0
ACT_OFFSET = 0x58                           # the third word's link to its act
ID_WORD = 0x1D0                             # and where that act keeps its id
OTHER_ID_WORD = 0x1D4                       # one word on, for a mutant that reads there
ROOM_COUNT = 0xE                            # the reference count is a word here
NEIGHBOUR = 0x8                             # witnesses either side of the count word, clear of +0xf
WITNESS = 0x14
SEARCH_WORDS = 2
ROOM_FIND_WORDS = 3
ARGUMENT_WORDS = 3
STACK_DEPTH = 12                            # three saved registers, no more of the frame
CALL_LIMIT = 60_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
ROOMS = emu.HEAP + 0x2000_0000              # the records this oracle plants, at fixed addresses
OWNERS = emu.HEAP + 0x2100_0000
TARGETS = emu.HEAP + 0x2200_0000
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
    """The registers its caller leaves behind: ECX the act, EDX the id."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(case["act"]),
            "edx": mask(case["id"]), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def match_of(case, mutation=None):
    """The third word becomes the room only when its act's id is that id."""
    owner = mask(case["owner"])
    if not owner:
        return 0
    if mutation == "match_kept_without_the_compare":
        return owner
    offset = OTHER_ID_WORD if mutation == "match_compared_at_another_offset" else ID_WORD
    found = mask(case["target_ids"][offset])
    return owner if found == mask(case["id"]) else 0


def expectation_of(case, mutation=None):
    """The calls, the words of the room and the seven registers, all from one reading."""
    incoming = incoming_of(case)
    act, ident = mask(case["act"]), mask(case["id"])
    tile, spot = mask(case["tile"]), mask(case["spot"])
    room_word = match_of(case, mutation)
    level = mask(case["search_answer"])
    found = mask(case["room_find_answer"])
    calls = [] if mutation == "search_call_missing" else \
        [("search", ((ident, act) if mutation == "search_words_swapped" else (act, ident)) +
                  (incoming["ecx"], incoming["edx"]))]
    level_word = 0 if mutation == "level_word_goes_missing" else level
    calls.append(("room_find", (act, room_word, level_word, tile, spot)))

    count = mask(case["count"])
    drops = bool(found) and (mutation == "count_test_is_gone" or count != 0)
    if drops:
        if mutation != "ref_hook_call_missing":
            calls.append(("ref_hook", (found, mask(spot))))  # EDX still holds the second word there
        code = 1 if mutation == "release_code_is_not_two" else RELEASE_CODE
        taken = 0 if mutation == "release_takes_no_record" else found
        calls.append(("release", (taken, mask((spot & 0xFFFF_FF00) | code))))

    lower = drops and mutation != "count_untouched"
    room = {NEIGHBOUR: mask(case["neighbour"]),
            ROOM_COUNT: (mask(case["count_upper"]) << 16) |
                        (((mask(case["count"]) - 1) & 0xFFFF) if lower else count),
            WITNESS: mask(case["witness"])}

    outgoing = dict(incoming_of(case))
    outgoing["ecx"] = found if drops else tile
    outgoing["edx"] = mask((spot & 0xFFFF_FF00) | RELEASE_CODE) if drops else mask(spot)
    if mutation == "high_bytes_of_edx_are_cleared":
        outgoing["edx"] = mask(RELEASE_CODE)
    outgoing["eax"] = mask(case["release_answer"]) if drops else 0
    if mutation == "full_path_returns_the_room_find_answer" and drops:
        outgoing["eax"] = found
    if mutation == "esi_leaves_with_the_room":
        outgoing["esi"] = found
    return {"calls": calls, "room": room, "registers": outgoing}


def expected_window(case):
    """The twelve bytes below the entry: EDI's, ESI's and EBP's saved slots."""
    incoming = incoming_of(case)
    blocks = (incoming["edi"], incoming["esi"], incoming["ebp"])
    return b"".join(mask(value).to_bytes(4, "little") for value in blocks)


def fixed_cases():
    """One case per path this function takes, each carrying a different answer."""
    def case(number, owner_word=True, count=6, room_answer=True, upper=0x3C00, mismatch=False):
        seed = mask(0x1F0 * number + 71)
        held_id = mask(0xA70_0000 ^ seed) if mismatch else mask(0x1B + number)
        return {"seed": seed,
                "act": mask(0x0E00_0000 + 3 * number), "id": mask(0x1B + number),
                "tile": mask(0x0C00_0000 + seed), "spot": mask(0x00AB_CD00 + seed),
                "owner": OWNERS if owner_word else 0,
                "target_ids": {ID_WORD: held_id, OTHER_ID_WORD: mask(0xA70_0000 + seed)},
                "count": count, "count_upper": upper, "neighbour": mask(0xA5A5_0000 + seed),
                "witness": mask(0x1357_9BDF ^ seed),
                "search_answer": mask(ROOMS - 0x80 if room_answer else 0),
                "room_find_answer": mask(ROOMS if room_answer else 0),
                "release_answer": mask(0x7700_0000 + seed)}

    return (case(0),                                    # the full path: a room and a count to drop
            case(1, owner_word=False),                 # a null third word is no room at all
            case(2, count=0),                          # an empty room drops nothing
            case(3, room_answer=False),                # no room found
            case(4, upper=0),                          # and the words above the count are its own
            case(5, count=1),                          # down to empty and still reported
            case(6, mismatch=True, count=2))           # a third word of another act counts as none


def random_case(rng):
    """Any two registers, any three stack words and every scripted answer."""
    seed = mask(rng.getrandbits(24))
    number = rng.randrange(8)
    return {"seed": seed, "act": rng.choice((mask(number), mask(0x0E00_0000 + number))),
            "id": rng.choice((number, mask(0xAB_C0_0000 + number))),
            "tile": mask(rng.getrandbits(32)), "spot": mask(rng.getrandbits(32)),
            "owner": rng.choice((0, OWNERS)),
            "target_ids": {ID_WORD: rng.choice((mask(number), mask(0xAB_C0_0000 + number), rng.getrandbits(32))),
                           OTHER_ID_WORD: rng.getrandbits(32)},
            "count": rng.choice((0, 1, 2, 0x7FFF, 0xFFFF, rng.getrandbits(16))),
            "count_upper": rng.choice((0, mask(rng.getrandbits(16)))),
            "neighbour": rng.getrandbits(32), "witness": rng.getrandbits(32),
            "search_answer": rng.choice((0, ROOMS - 0x80, rng.getrandbits(32))),
            "room_find_answer": rng.choice((0, ROOMS, ROOMS + 0x40)),
            "release_answer": rng.choice((0, mask(0x7700_0000 + seed), rng.getrandbits(32)))}


class Rig:
    """One emulator with the four callees hooked; the room's own words are the memory ones."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        self.names = {}
        machine = self.machine
        for address, name, words in ((SEARCH, "search", SEARCH_WORDS), (ROOM_FIND, "room_find", ROOM_FIND_WORDS),
                                     (RELEASE, "release", 0)):
            self.names[address] = name
            machine.hook(address, lambda holder, at=address: self.on_call(holder, at), words)
        target = mask(machine.r32(REF_SLOT))              # the pointer stock data holds there
        self.names[target] = "ref_hook"
        machine.hook(target, lambda holder, at=target: self.on_call(holder, at), 0)

    def on_call(self, machine, address):
        """Record what it is given — its words and ECX, EDX — and answer from the case."""
        name = self.names[address]
        words = {SEARCH: SEARCH_WORDS, ROOM_FIND: ROOM_FIND_WORDS}.get(address, 0)
        given = tuple(mask(machine.arg(index)) for index in range(words))
        self.calls.append((name, given + (mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                                          mask(machine.mu.reg_read(UC_X86_REG_EDX)))))
        return mask(self.answers[name])


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        rig.calls = []
        rig.machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        rig.answers = {"search": mask(case["search_answer"]), "room_find": mask(case["room_find_answer"]),
                       "release": mask(case["release_answer"]),
                       "ref_hook": 0}                   # nothing reads what that hook answers
        owner = mask(case["owner"])
        if owner:
            rig.machine.w32(owner + ACT_OFFSET, TARGETS)
            for offset, value in case["target_ids"].items():
                rig.machine.w32(TARGETS + offset, mask(value))
        record = mask(case["room_find_answer"])         # the record FUN_00642c30 answers with
        if record:
            rig.machine.w32(record + NEIGHBOUR, mask(case["neighbour"]))
            rig.machine.w32(record + ROOM_COUNT, mask(case["count"]) | (mask(case["count_upper"]) << 16))
            rig.machine.w32(record + WITNESS, mask(case["witness"]))

        incoming = incoming_of(case)
        rig.machine.call(FUNC, mask(case["tile"]), mask(case["spot"]), mask(case["owner"]),
                         limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                         regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        want = expectation_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} act={incoming['ecx']:#x} id={incoming['edx']:#x} "
                 f"count={case['count']} owner={owner:#x}")

        if rig.calls != want["calls"]:
            return f"{where} calls: got={rig.calls} want={want['calls']}"
        if record:
            for offset, expected in want["room"].items():
                found = mask(rig.machine.r32(record + offset))
                if found != mask(expected):
                    return (f"{where} [room+{offset:#x}]: got={found:#x} want={mask(expected):#x}"
                            f" {'count word' if offset == ROOM_COUNT else 'neighbour'}")
        for name in REGISTERS:
            found = mask(rig.machine.mu.reg_read(CONSTANTS[name]))
            expected = mask(want["registers"][name])
            if found != expected:
                return (f"{where} {name.upper()}: got={found:#x} want={expected:#x}")

        want_esp = ENTRY_ESP + 4 + 4 * (ARGUMENT_WORDS - 1 if mutation == "return_pops_one_word_short"
                                       else ARGUMENT_WORDS)
        found_esp = mask(rig.machine.mu.reg_read(UC_X86_REG_ESP))
        if found_esp != mask(want_esp):
            return f"{where} esp: got={found_esp:#x} want={mask(want_esp):#x}"
        want_window = expected_window(case)
        found_window = bytes(rig.machine.mu.mem_read(WINDOW_BASE, STACK_DEPTH))
        if found_window != want_window:
            position = next(offset for offset in range(STACK_DEPTH) if found_window[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found_window[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("search_call_missing", "search_words_swapped", "match_kept_without_the_compare",
             "match_compared_at_another_offset", "level_word_goes_missing", "count_test_is_gone",
             "count_untouched", "ref_hook_call_missing", "release_code_is_not_two",
             "release_takes_no_record", "high_bytes_of_edx_are_cleared",
             "full_path_returns_the_room_find_answer", "esi_leaves_with_the_room",
             "return_pops_one_word_short")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} room_tile_ref_dec ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()