# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's hotkey-word decode at FUN_00569ec0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python hotkey_decode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00569ec0

    00569ec0  PUSH EBP                       ; a frame, so its three arguments read above it ...
    00569ec1  MOV EBP,ESP
    00569ec3  MOVZX EAX,word ptr [ECX]       ; ... and ECX a save's hotkey word pair
    00569ec6  CMP AX,0xffff                  ; that pair missing answers all three as nothing ...
    00569eca  JNZ 0x00569ee8
    00569ecc  MOV EAX,dword ptr [EBP + 0x8]  ; ... the skill out (EDX), the left out and the item out
    00569ecf  MOV ECX,dword ptr [EBP + 0xc]
    00569ed2  MOV dword ptr [EDX],0xffffffff
    00569ed8  MOV dword ptr [EAX],0x0        ; left 0 ...
    00569ede  MOV dword ptr [ECX],0xffffffff ; ... and item -1, on a bare RET 0x8
    00569ee4  POP EBP
    00569ee5  RET 0x8
    00569ee8  AND EAX,0xfff                  ; otherwise the skill is that word's low twelve bits ...
    00569eed  MOV dword ptr [EDX],EAX
    00569eef  MOVZX EDX,word ptr [ECX]       ; ... left is its bit fifteen, and nothing else of it
    00569ef2  MOV EAX,dword ptr [EBP + 0x8]
    00569ef5  SHR EDX,0xf
    00569ef8  MOV dword ptr [EAX],EDX
    00569efa  MOVZX EAX,word ptr [ECX + 0x2] ; and the item is the second word ...
    00569efe  TEST EAX,EAX                   ; ... unless it is zero, which answers -1 there
    00569f00  MOV ECX,dword ptr [EBP + 0xc]
    00569f03  MOV dword ptr [ECX],EAX
    00569f05  JNZ 0x00569f0d
    00569f07  MOV dword ptr [ECX],0xffffffff
    00569f0d  POP EBP
    00569f0e  RET 0x8

(`Disasm 00569EC0..00569F40`, read on 2026-12-22. `XrefsTo 00569ec0` lists five sites, all in
FUN_0056a090 (0x56a26e, 0x56a2b7, 0x56a2d6, 0x56a2f8 and 0x56a320), the header check that reads a
save's hotkey words; names.tsv:2631 is the row this rewrites.)

The claim is that this fastcall decode writes three words — ECX the pair, EDX the skill out, then
`[EBP+8]` the left out and `[EBP+0xc]` the item out: a pair of 0xffff gives -1, 0 and -1, and any
other pair gives that word's low twelve bits as the skill, its bit fifteen as the left and the second
word as the item, with -1 for an item of zero. Nothing else is written and both saved-register paths
end on the same `RET 0x8`, so `ESP` comes back +12 past this call's entry whatever the pair holds.
Registers are observables too: on the missing pair they keep their arguments, while a decoded pair
leaves EAX the second word as it read it, ECX the item out and EDX the left bit. Observables: those
three words, the seven registers, `ESP`, the pair left as it was planted and a window around this
call's entry holding its frame word, its return word and its two arguments. Fixed cases cover the
missing pair, a left of one and zero, bits above twelve that the skill drops, an item of zero with a
pair that has one, both words at 0xffff and a second word whose high bit is set.
`--mutation-check` plants one defect at a time in the model: `skill_mask_eighteen_bits`,
`skill_is_the_whole_word`, `left_bit_from_the_second_word`, `left_test_dropped`, `left_complement`,
`item_zero_kept`, `item_always_minus_one`, `outputs_swapped`, `absent_left_is_minus_one`,
`absent_skill_not_written`, `second_word_sign_extended`, `eax_keeps_the_masked_skill`,
`edx_cleared_at_exit`, `ebp_not_restored`, `argument_word_not_popped` and
`entry_window_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x569EC0                            # ECX the pair, EDX the skill out, two words of its own
ABSENT_WORD = 0xFFFF                       # the pair that says a save has no hotkey
SKILL_MASK = 0xFFF                         # the low twelve bits of the first word are the skill
LEFT_BIT = 0xF                             # and bit fifteen is the left
ITEM_NONE = 0xFFFFFFFF                     # an item of zero answers -1
BLOCK_SIZE = 0x80                          # one block holds the pair and the pattern around it
PAIR_OFFSET = 0x20                         # where each case plants its pair inside that block
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                   # its return word and its two arguments above it
ESP_AFTER_RET = ENTRY_ESP + 12             # its `RET 0x8` lifts all three words
STACK_DEPTH = 0x18                         # a window around the entry: one frame word below
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
OUT_BYTES = 12                                # the three words it writes, side by side


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & 0xFFFFFFFF


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def incoming_of(case):
    """The registers its caller leaves behind: ECX the pair and EDX the skill out."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed), "ecx": mask(case["pair"]),
            "edx": mask(case["skill_out"]), "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def decoded_of(case, mutation=None):
    """(the skill, the left and the item) that pair answers; each mutant bends one of them."""
    word = case["word"]
    second = case["second"]
    if mutation == "absent_pair_has_a_skill":
        return (0xFFFFFFFF, 0, ITEM_NONE) if word != ABSENT_WORD else (-1, 0, ITEM_NONE)
    absent = word == ABSENT_WORD
    if absent:
        left = -1 if mutation == "absent_left_is_minus_one" else 0
        skill = None if mutation == "absent_skill_not_written" else -1
        return (skill, left, ITEM_NONE)
    if mutation == "skill_mask_eighteen_bits":
        skill = mask(word & 0x3FFFF)
    elif mutation == "skill_is_the_whole_word":
        skill = mask(word)
    else:
        skill = mask(word & SKILL_MASK)
    if mutation == "left_bit_from_the_second_word":
        left = (second >> LEFT_BIT) & 1
    elif mutation == "left_test_dropped":
        left = 0
    elif mutation == "left_complement":
        left = 1 - ((word >> LEFT_BIT) & 1)
    else:
        left = (word >> LEFT_BIT) & 1
    if second == 0:
        item = 0 if mutation == "item_zero_kept" else ITEM_NONE
    elif mutation == "item_always_minus_one":
        item = ITEM_NONE
    elif mutation == "second_word_sign_extended":
        item = mask(second | (0xFFFF0000 if second & 0x8000 else 0))   # a sign-extended word instead
    else:
        item = mask(second)
    return (skill, left, item)


def outputs_of(case, mutation=None):
    """The words it writes: the skill out first, then the left and the item outs."""
    skill, left, item = decoded_of(case, mutation)
    written = []
    if skill is not None:
        written.append((case["skill_out"], mask(skill)))
    if mutation == "outputs_swapped":
        written.extend([(case["left_out"], mask(item)), (case["item_out"], mask(left))])
    else:
        written.extend([(case["left_out"], mask(left)), (case["item_out"], mask(item))])
    return written


def registers_of(case, mutation=None):
    """The registers it leaves: what each arm last loaded, EBP back as it came."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    word = case["word"]
    if word == ABSENT_WORD:
        outgoing["eax"] = mask(case["left_out"])              # that arm's own last two loads ...
        outgoing["ecx"] = mask(case["item_out"])               # ... and EDX keeps what it was given
        return outgoing
    second = case["second"]
    skill, left, _ = decoded_of(case, mutation)
    outgoing["eax"] = skill if mutation == "eax_keeps_the_masked_skill" else mask(second)
    outgoing["ecx"] = mask(case["item_out"])
    outgoing["edx"] = 0 if mutation == "edx_cleared_at_exit" else mask(left)
    return outgoing


def expected_window(case, mutation=None):
    """The window around this call's entry: its pattern, its frame word and its own arguments."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_window_unmodelled":
        return bytes(image)
    incoming = incoming_of(case)
    put(image, STACK_DEPTH - 4, dword(incoming["ebp"]))        # its own saved frame word ...
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))               # ... and this call's return word ...
    put(image, STACK_DEPTH + 4, dword(mask(case["left_out"])))  # ... with those two arguments above
    put(image, STACK_DEPTH + 8, dword(mask(case["item_out"])))
    return bytes(image)


MUTATIONS = ("skill_mask_eighteen_bits", "skill_is_the_whole_word", "left_bit_from_the_second_word",
             "left_test_dropped", "left_complement", "item_zero_kept", "item_always_minus_one",
             "outputs_swapped", "absent_left_is_minus_one", "absent_skill_not_written",
             "second_word_sign_extended", "eax_keeps_the_masked_skill", "edx_cleared_at_exit",
             "ebp_not_restored", "argument_word_not_popped", "entry_window_unmodelled")


class Rig:
    """One emulator; each case plants its own pair, its three outs and the pattern."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def plant(self, case):
        """That pair inside its block, those three outs and the pattern around this call's entry."""
        machine = self.machine
        image = bytearray(pattern(BLOCK_SIZE, mask(case["seed"])))
        put(image, PAIR_OFFSET, dword(mask(case["word"])))
        put(image, PAIR_OFFSET + 2, dword(mask(case["second"])))
        machine.mu.mem_write(case["block"], bytes(image))
        outs = pattern(OUT_BYTES, mask(case["seed"]))
        machine.mu.mem_write(case["skill_out"], outs)
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        machine.call(FUNC, mask(case["left_out"]), mask(case["item_out"]), limit=CALL_LIMIT,
                     regs={name: incoming[name] for name in REGISTERS})
        return {"registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "outs": bytes(mu.mem_read(case["skill_out"], OUT_BYTES)),
                "pair": bytes(mu.mem_read(case["block"], BLOCK_SIZE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, word=0, second=0):
    """One call: that pair of words and three outs for it to write."""
    block = emu.HEAP + 0x400000 + (mask(seed) % 128) * BLOCK_SIZE
    outs = emu.HEAP + 0x900000 + (mask(seed) % 32) * OUT_BYTES
    return {"seed": mask(seed), "word": mask(word), "second": mask(second), "block": block,
            "pair": block + PAIR_OFFSET, "skill_out": outs, "left_out": outs + 4, "item_out": outs + 8}


def fixed_cases():
    """The missing pair, both left bits, the bits the skill drops and both words at their tops."""
    return (case_of(1, word=ABSENT_WORD),
            case_of(2, word=0x8001, second=0x1234),           # a left of one ...
            case_of(3, word=0x0001, second=0x1234),           # ... and zero
            case_of(4, word=0xF7E5, second=7),                # bits above twelve the skill drops
            case_of(5, word=0x0100, second=0),                # an item of zero answers -1
            case_of(6, word=ABSENT_WORD, second=0xFFFF),      # a missing pair ignores its second word
            case_of(7, word=0x0005, second=0xFFFE),           # both words at their own tops
            case_of(8, word=0, second=0x8001))                # a second word whose high bit is set)


def random_case(rng):
    """Any pair of words, the missing one among them."""
    return case_of(rng.getrandbits(24),
                   word=rng.choice((ABSENT_WORD, 0, 1, 0x8000, rng.getrandbits(16))),
                   second=rng.choice((0, 1, 0xFFFF, 0x8000, rng.getrandbits(16))))


def describe_case(case):
    """One line naming the case's own inputs."""
    return f"word={case['word']:#06x} second={case['second']:#06x}"


def expected(case, mutation=None):
    """Every observable that case should leave."""
    planted = bytearray(pattern(BLOCK_SIZE, mask(case["seed"])))
    put(planted, PAIR_OFFSET, dword(mask(case["word"])))
    put(planted, PAIR_OFFSET + 2, dword(mask(case["second"])))
    registers = registers_of(case, mutation)
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0                                   # its frame word stays where it fell
    return {"registers": registers, "planted": bytes(planted),
            "window": expected_window(case, mutation),
            "esp": ENTRY_ESP + 4 if mutation == "argument_word_not_popped" else ESP_AFTER_RET}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expected(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        wanted_outs = bytearray(pattern(OUT_BYTES, mask(case["seed"])))
        for address, word in outputs_of(case, mutation):
            put(wanted_outs, address - case["skill_out"], dword(word))
        if got["outs"] != bytes(wanted_outs):
            found, wanted = got["outs"], bytes(wanted_outs)
            position = next((offset for offset in range(len(wanted)) if found[offset] != wanted[offset]), 0)
            return (f"{where} outs: byte {position:#x}: got={found[position]:#02x} "
                    f"want={wanted[position]:#02x}")
        for name, expected_word in want["registers"].items():
            if got["registers"][name] != expected_word:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        if got["pair"] != want["planted"]:
            return f"{where} the pair changed under that decode"
        if got["window"] != want["window"]:
            found, wanted = got["window"], want["window"]
            position = next((offset for offset in range(len(wanted)) if found[offset] != wanted[offset]), 0)
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={wanted[position]:#02x}")
        if got["esp"] != want["esp"]:
            return f"{where} esp: got={got['esp']:#x} want={want['esp']:#x}"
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} hotkey_decode "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()
