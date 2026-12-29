# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x504d60 compcode slot remap of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python compcode_slot_remap.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00504d60

`FUN_00504d60` (0x504d60..0x504f7d) is a thiscall over `EBX`, the equipment slot, and `ESI`, a pointer to one
appearance byte. Measured at the disassembly:

    00504d60  CMP ebx,1/2/3/4 (jz x3, jnz 0x504f06)             ; any slot but 1..4 skips the four blocks
    00504d79  MOV al,[esi] / CMP al,3 (jbe 0x504f06)            ; and an appearance of 3 or less too; it then
                                                                 ; reaches the slot test below with ebx != 0 -> ret
The four blocks are identical but for the code they ask and where a failed question goes. Block k asks
`FUN_00504a20` (ret 8, so `is-a(word, code)`): the word of the current appearance from the table at
`0x72e1e8` (12 bytes an entry; the entry's own item code sits at `+0`) and its code, one of 3, 0x10, 0xf
(then 0x33 in the last block):

    a false answer: blocks 1..3 go to the next block with the byte unchanged; the LAST block's false
                    answer falls into the modulo below (0x504ef6).
    a true answer:  the byte's own code (`0x72e1e0`) is looked for in the list at `0x87d838`, whose length
                    is `[0x87d834]` and whose entries are 12 bytes with the tested word at +8; a match at
                    index i (< the length) puts i, truncated to a byte, in [esi] and goes to the next block;
                    no match (or a length of 0 or less) applies the modulo:
                        [esi] = (byte % 3) + 1                   ; 00504dd6 movzx/CDQ/IDIV 3/add dl,1
The blocks read the byte afresh each time, so what one block writes the next ones test.

    00504f06  TEST ebx,ebx (jnz ret)                            ; the slot-zero road, for EBX == 0 only and
                                                                 ; with no appearance gate at all:
    00504f1a  is-a([0x87d840 + byte*12], 0x25)                  ; the list's own word field; true -> keep, ret
    00504f33  is-a([0x72e1e8 + byte*12], 0x25)                  ; the appearance table's word; false -> 1, ret
    00504f60  the same list scan as above                       ; a match puts its index in the byte ...
    00504f6e  MOV byte ptr [esi],1                              ; ... and no match or none of length -> 1.
                                                                 ; No modulo anywhere on this road.

`FUN_00504a20` answers nonzero for a word that is or descends from the tested code, but only its answer is
used here. Callers `d2d_compcode_weapon_class` and `FUN_005066c0`; names.tsv has this function as
`compcode_slot_remap`.

## The oracle

`FUN_00504a20` is hooked, so no item table is walked: it records the two words it is handed and answers from a
planted set of pairs. A case plants the appearance byte, both 12-byte tables indexed by appearance (all 16
indices, so no read falls outside what the case planted), the scan list's length, its codes and its word
field, and those pairs; what is observed is the appearance byte afterwards and the ordered list of the two
words each call got. Named cases cover a slot outside one to four, the low-appearance gate for a pair that
would have answered, each code alone, a block whose scan matches nothing, two blocks in a row, a store of a
match index, a match past the list's own bound, and the slot-zero road on each of its exits plus below the
low gate. `--mutation-check` plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x504D60
NAME = "compcode_slot_remap"
STOCK = bytes.fromhex("83FB0157")   # cmp ebx,1; push edi

# one 12-byte record per appearance: the item's own code at +0 and the word an is-a test takes at +8
APPEARANCE_RECORDS = 0x72E1E0
APPEARANCE_WORD = APPEARANCE_RECORDS + 8
RECORD_BYTES = 0xC
WORD_FIELD = 0x8

SCAN_COUNT = 0x87D834                                # how many entries of the scan list exist ...
SCAN_LIST = 0x87D838                                 # ... their codes, 12 bytes apart, and their word field
SCAN_WORD = SCAN_LIST + WORD_FIELD

BLOCK_CODES = (3, 0x10, 0xF, 0x33)                  # the four codes the slot blocks ask about, in order
SLOT_ZERO_CODE = 0x25                                # ... and the one the slot-zero road asks
SLOTS_REMAPPED = (1, 2, 3, 4)                       # the slots whose appearance is remapped
LOW_APPEARANCE = 3                                  # an appearance of this or less skips the four blocks
MODULO_BASE = 3                                      # (byte % MODULO_BASE) + ONE when a scan finds nothing
ONE = 1

IS_A = 0x504A20                                       # ret 8: the word and the code to test for
CALL_LIMIT = 4000
RUN_STEPS = 600    # a scan's own bound, so a dropped list bound cannot run forever in the model here

INDEXES = tuple(range(0x10))                         # every appearance index a case plants


def wrap(value):
    """A dword as this body's arithmetic leaves it: the signed value of those 32 bits."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def byte_of(value):
    """What `mov byte ptr [esi], al` keeps of an index."""
    return value & 0xFF


class CaseFailure(Exception):
    """One case whose byte or call list is not what the model says."""


class Rig:
    """One emulator for many runs; the is-a helper hooked and every table it reads planted."""

    def __init__(self, machine):
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        self.machine = machine
        self.case_spec = None
        self.calls = []
        self.appearance_byte = machine.alloc(4)

        def catcher(current):
            """Record the two words and answer them from the case."""
            first = wrap(current.arg(0))
            second = wrap(current.arg(1))
            self.calls.append((first, second))
            return self.answer(first, second)

        machine.hook(IS_A, catcher, 2)

    def answer(self, word, code):
        """One is-a answer: a planted pair, and nothing else."""
        return 1 if (word, code) in self.case_spec["pairs"] else 0

    def run(self, spec):
        """The appearance byte and the call list this case leaves."""
        machine = self.machine
        for index in INDEXES:
            machine.w32(APPEARANCE_RECORDS + RECORD_BYTES * index, spec["own"].get(index, 0))
            machine.w32(APPEARANCE_WORD + RECORD_BYTES * index, spec["parent"].get(index, 0))
            machine.w32(SCAN_WORD + RECORD_BYTES * index, spec["scan_word"].get(index, 0))
        machine.w32(SCAN_COUNT, spec["count"])
        for index in range(max(len(spec["scan_codes"]), spec["count"])):
            codes = spec["scan_codes"]
            machine.w32(SCAN_LIST + RECORD_BYTES * index, codes[index] if index < len(codes) else 0)
        machine.mu.mem_write(self.appearance_byte, bytes([byte_of(spec["appearance"])]))

        self.calls = []
        self.case_spec = spec
        machine.call(FUNC, regs={"ebx": spec["slot"], "esi": self.appearance_byte}, limit=CALL_LIMIT)
        return byte_of(machine.mu.mem_read(self.appearance_byte, 1)[0]), list(self.calls)


def scan_for(own_code, case):
    """The index of the item's own code in the scan list, or None.

    The list runs to DAT_0087d834 entries and never past them; an entry whose bound was dropped is what the
    `list_bound_dropped` mutant plants for. A planted zero past the case's codes answers no match, as in game.exe.
    """
    count = case["count"] + (1 if case.get("claim") == "list_bound_dropped" else 0)
    codes = list(case["scan_codes"])
    while len(codes) < count:
        codes.append(0)
    for index in range(min(count, RUN_STEPS)):
        if codes[index] == own_code:
            return index
    return None


def model(spec):
    """The appearance byte and the call list as the disassembly says."""
    calls = []
    appearance = byte_of(spec["appearance"])
    claim = spec.get("claim")

    def is_a(word, code):
        """One recorded test, answered from the planted pairs unless a mutant says otherwise."""
        calls.append((word, code))
        if (word, code) in spec["pairs"] and claim != "pair_never":
            return True
        return False

    def scan(own_code):
        return scan_for(own_code, spec)

    def block(appearance_value, code):
        """One of the four blocks: an is-a test, then a scan for what that appearance's item is.

        `last` marks the fourth block, whose false answer falls into the modulo instead of skipping to the
        next block.
        """
        word = spec["parent"].get(appearance_value, 0)
        if not is_a(word, code):
            return appearance_value, False
        own_code = spec["own"].get(appearance_value, 0)
        found = scan(own_code)
        if found is None:
            return byte_of(appearance_value % MODULO_BASE + ONE), True
        return byte_of(found), True

    def modulo(appearance_value):
        return byte_of(appearance_value % MODULO_BASE + ONE)

    ran_blocks = spec["slot"] in SLOTS_REMAPPED or claim == "slot_gate_dropped"
    low = appearance <= LOW_APPEARANCE and claim != "low_appearance_gate_dropped"
    if ran_blocks and not low:
        codes = BLOCK_CODES if claim != "block_order_swapped" else (BLOCK_CODES[1], BLOCK_CODES[0]) + BLOCK_CODES[2:]
        for position, code in enumerate(codes):
            last = position == len(codes) - 1
            appearance, changed = block(appearance, code)
            if not changed and last and claim != "last_block_false_skips_modulo":
                appearance = modulo(appearance)

    if spec["slot"] == 0 or claim == "zero_path_always":
        scan_word = spec["scan_word"].get(appearance, 0)
        if is_a(scan_word, SLOT_ZERO_CODE):
            return appearance, calls
        word = spec["parent"].get(appearance, 0)
        keep_one = ONE if claim != "slot_zero_sets_modulo" else modulo(appearance)
        if not is_a(word, SLOT_ZERO_CODE):
            return keep_one, calls
        own_code = spec["own"].get(appearance, 0)
        found = scan(own_code)
        if found is None or (claim == "slot_zero_finds_nothing"):
            return keep_one, calls
        return byte_of(found), calls

    return appearance, calls


def base_case(**overrides):
    """A case: distinct words per appearance so a planted pair names exactly one of them."""
    spec = {"slot": 1, "appearance": 9, "count": 2,
            "own": {index: 0x2F00 + index for index in INDEXES},
            "parent": {index: 0x3E00 + index for index in INDEXES},
            "scan_codes": [0x2F01, 0x2AAA], "scan_word": {index: 0x3CC0 + index for index in INDEXES},
            "pairs": {}}
    spec.update(overrides)
    return spec


NAMED_CASES = (
    ("a slot outside one to four", base_case(slot=7)),
    ("the low gate holds for a small appearance", base_case(appearance=3, pairs={(0x3E03, 3): True})),
    ("the code-0x10 block alone", base_case(pairs={(0x3E09, 0x10): True})),
    ("the code-0xf block alone", base_case(pairs={(0x3E09, 0xF): True})),
    ("the code-0x33 block alone", base_case(pairs={(0x3E09, 0x33): True})),
    ("a block whose scan matches nothing", base_case(pairs={(0x3E09, 3): True})),
    ("two blocks in a row", base_case(pairs={(0x3E09, 3): True, (0x3E01, 0x10): True})),
    ("a block that finds its item", base_case(pairs={(0x3E09, 3): True}, scan_codes=[0x2F09, 0x2AAA])),
    ("a match past the scan list's own bound", base_case(count=2, scan_codes=[0x41, 0x42, 0x2F09],
                                                         pairs={(0x3E09, 3): True})),
    ("nothing in the list to match", base_case(scan_codes=[0x41, 0x42], pairs={(0x3E09, 3): True})),
    ("an empty scan list", base_case(count=0, pairs={(0x3E09, 3): True})),
    ("slot zero left as it is", base_case(slot=0, pairs={(0x3CC9, SLOT_ZERO_CODE): True})),
    ("slot zero with nothing under it", base_case(slot=0, appearance=4)),
    ("slot zero whose item is in the list", base_case(slot=0, scan_codes=[0x2F09, 0x2AAA],
                                                      pairs={(0x3E09, SLOT_ZERO_CODE): True})),
    ("slot zero with an empty list", base_case(slot=0, count=0, pairs={(0x3E09, SLOT_ZERO_CODE): True})),
    ("slot zero whose own table says no", base_case(slot=0, scan_codes=[0x2F01],
                                                    pairs={(0x3E09, SLOT_ZERO_CODE): True})),
    ("slot zero below the low gate", base_case(slot=0, appearance=2)),
)

CLAIMS = ("pair_never", "slot_gate_dropped", "low_appearance_gate_dropped", "block_order_swapped",
          "last_block_false_skips_modulo", "list_bound_dropped", "zero_path_always", "slot_zero_sets_modulo")


def verify(rig, spec):
    """One case against the model."""
    wanted = model(spec)
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the appearance byte", "the is-a calls")
    differing = "the appearance byte" if got[0] != wanted[0] else names[1]
    raise CaseFailure(f"{differing} differs: got {got!r}, want {wanted!r}")


def build(rig, seed, **overrides):
    """A case with planted words a random set of pairs answers for."""
    rng = random.Random(seed)
    appearance = rng.choice(tuple(index for index in INDEXES if index != 2))
    spec = base_case(slot=rng.choice((0, 1, 2, 3, 4, 7)), appearance=appearance, count=rng.randrange(0, 5),
                     scan_codes=[0x2F00 + rng.randrange(0, 17) for _ in range(spec_count(rng))])
    spec["pairs"] = {(spec["parent"][appearance], code): True
                     for code in BLOCK_CODES if rng.random() < 0.45}
    if rng.random() < 0.3:
        spec["pairs"][(spec["scan_word"][appearance], SLOT_ZERO_CODE)] = True
    spec.update(overrides)
    return spec


def spec_count(rng):
    """How long a random case's scan list is."""
    return rng.randrange(0, 4)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [base_case(**{**given, "claim": claim}) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = candidates[probe % len(candidates)] if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                try:
                    verify(rig, dict(candidate))
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

if __name__ == "__main__":
    main()