# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's music state reset at FUN_004e4280 against a model of it.

Run: cd tools/emu && ./.venv/bin/python music_state_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004e4280

    004e4280  MOV ECX,dword ptr [0x007c8c80] ; the first sample, read before anything is cleared
    004e4286  PUSH ESI
    004e4287  XOR ESI,ESI                    ; and zero as the null it tests against
    004e4289  CMP ECX,ESI
    004e428b  MOV dword ptr [0x007c8c7c],ESI ; four words cleared before either release ...
    004e4291  MOV dword ptr [0x007c8c90],ESI
    004e4297  MOV dword ptr [0x007c8c94],ESI
    004e429d  MOV dword ptr [0x007c8c98],ESI
    004e42a3  JZ 0x004e42b0                  ; ... so a null sample is not released at all
    004e42a5  CALL 0x004ba840                ; that one, ECX the pointer and nothing on the stack
    004e42aa  MOV dword ptr [0x007c8c80],ESI
    004e42b0  MOV ECX,dword ptr [0x007c8c84] ; then the second sample and one more word
    004e42b6  CMP ECX,ESI
    004e42b8  MOV dword ptr [0x007c8c88],ESI
    004e42be  JZ 0x004e42cb
    004e42c0  CALL 0x004ba840
    004e42c5  MOV dword ptr [0x007c8c84],ESI
    004e42cb  MOV dword ptr [0x007c8c8c],ESI ; and the last word of the block
    004e42d1  POP ESI                        ; its own register put back, as it came
    004e42d2  RET

(`Disasm 004E4280..004E4330`, read on 2026-12-22; `Disasm 004BA840..004BA890`
shows that helper taking ECX the object and nothing from the stack, doing nothing
for a null object or a null head at DAT_007c5458 and otherwise walking a list of
nodes. `XrefsTo 004e4280` gives two sites, 0x4b9d14 in `FUN_004b9d00` and
0x4b9d20 in `FUN_004b9d20`. names.tsv:1540 has this row and its "with their ids"
is what no instruction here reads.)

The claim is that with no arguments it releases the two samples at 0x7c8c80 and
0x7c8c84 through `FUN_004ba840`, ECX each pointer and no stack word, skipping a
null one, and leaves every word of that block zero: 0x7c8c7c, 0x7c8c90, 0x7c8c94
and 0x7c8c98 before the first release, then 0x7c8c80 after it, 0x7c8c88, then
0x7c8c84 after the second and finally 0x7c8c8c. ESI is pushed and popped, so it
keeps what it came in with; ECX keeps the word 0x7c8c84 held before that call,
even a null one. The helper is hooked, so its own work is outside this claim. The
observables are every release in order with its pointer, the seven registers at
exit, `ESP`, those eight words plus four around the block left as they should be,
and the frame's words below the entry, which carry that saved ESI and the last
release's return word at 0x4e42aa or 0x4e42c5.
`--mutation-check` plants one defect at a time in the model:
`first_word_not_cleared`, `middle_words_not_cleared`, `last_word_not_cleared`,
`null_sample_released`, `sample_never_released`, `releases_swapped`,
`esi_not_restored`, `ecx_left_as_incoming`, `edx_clobbered_by_the_release`,
`neighbour_word_zeroed_too`, `stack_word_left_behind` and `window_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x4E4280                            # no arguments at all; it reads eight globals
RELEASE = 0x4BA840                         # ECX the object to release, nothing from the stack
FIRST_BLOCK = (0x7C8C7C, 0x7C8C90, 0x7C8C94, 0x7C8C98)   # cleared before either release
SAMPLE_A = 0x7C8C80                        # released first, then cleared
MIDDLE_WORD = 0x7C8C88                     # cleared between the two releases
SAMPLE_B = 0x7C8C84                        # released second, then cleared
LAST_WORD = 0x7C8C8C                       # cleared last
BLOCK_WORDS = (FIRST_BLOCK + (SAMPLE_A, SAMPLE_B) + (MIDDLE_WORD, LAST_WORD))
WITNESS_OFFSETS = (-4, -8, 0x20, 0x24)     # four words outside the block, which it leaves alone
RELEASE_ANSWER = 0x1                       # what the hooked helper answers in EAX
RETURN_FIRST = 0x4E42AA                    # where each CALL leaves its return word, at [ESP-8]
RETURN_SECOND = 0x4E42C5
STACK_DEPTH = 0xC                          # the frame's words below this call's entry
CALL_LIMIT = 20_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # this call's own return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFFFFFF


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def witnesses():
    """The four words around the block: their addresses and what each case plants there."""
    base = BLOCK_WORDS[0]
    return [(base + offset, WITNESS[index]) for index, offset in enumerate(WITNESS_OFFSETS)]


WITNESS = (0xD00, 0xE00, 0xF00, 0xA00)     # those four planted words


def releases_of(case, mutation=None):
    """Every release it makes, in order, with the pointer each one takes."""
    if mutation == "sample_never_released":
        return []
    samples = [case["first"], case["second"]]
    if mutation == "releases_swapped":
        samples.reverse()
    released = [(label, mask(pointer)) for label, pointer in zip(("a", "b"), samples)
                if pointer or mutation == "null_sample_released"]
    return [("release", pointer) for _label, pointer in released]


def incoming_of(case):
    """The registers its caller leaves behind; this function reads none of them."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed), "ecx": mask(0x31000000 + seed),
            "edx": mask(0x55000000 + seed), "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def registers_of(case, mutation=None):
    """Its registers at exit: EAX the helper's answer once one ran, ECX the word 0x7c8c84 held."""
    outgoing = incoming_of(case)
    if case["first"] or case["second"]:                             # the last call is a release
        outgoing["eax"] = mask(RELEASE_ANSWER)
    outgoing["ecx"] = mask(case["second"])                          # that last MOV ECX
    if mutation == "ecx_left_as_incoming":
        outgoing["ecx"] = incoming_of(case)["ecx"]
    if mutation == "esi_not_restored":                              # its own push never popped back
        outgoing["esi"] = 0
    if mutation == "edx_clobbered_by_the_release":
        outgoing["edx"] = mask(RELEASE_ANSWER * 2)
    return outgoing


def expected_memory(case, mutation=None):
    """The block afterwards: every word zero, except the defects a mutant plants."""
    words = {address: 0 for address in BLOCK_WORDS}
    if mutation == "first_word_not_cleared":
        words[FIRST_BLOCK[0]] = case["before"][FIRST_BLOCK[0]]
    if mutation == "middle_words_not_cleared":
        for address in (MIDDLE_WORD, LAST_WORD):
            words[address] = case["before"][address]
    if mutation == "last_word_not_cleared":
        words[LAST_WORD] = case["before"][LAST_WORD]
    return words


def expected_neighbours(mutation=None):
    """The four words outside the block, which it writes nothing into."""
    values = {address: mask(value) for address, value in witnesses()}
    if mutation == "neighbour_word_zeroed_too":                     # a word beside the block
        values[BLOCK_WORDS[0] + WITNESS_OFFSETS[0]] = 0
    return values


def expected_window(case, mutation=None):
    """The frame below the entry: its pattern with a saved ESI and the last release's return word."""
    image = bytearray(pattern(2 * STACK_DEPTH, case["seed"]))
    if mutation == "window_unmodelled":
        return bytes(image)
    # each CALL pushes its return word where PUSH ESI left ESP; nothing writes over it again
    returned = RETURN_SECOND if case["second"] else (RETURN_FIRST if case["first"] else None)
    if returned is not None:
        image[STACK_DEPTH - 8:STACK_DEPTH - 4] = returned.to_bytes(4, "little")
    start = STACK_DEPTH - 4                                          # PUSH ESI, then POP ESI over it
    image[start:start + 4] = mask(incoming_of(case)["esi"]).to_bytes(4, "little")
    image[STACK_DEPTH:STACK_DEPTH + 4] = emu.RET_MAGIC.to_bytes(4, "little")   # this call's return
    if mutation == "stack_word_left_behind":
        image[STACK_DEPTH + 4:STACK_DEPTH + 8] = (0).to_bytes(4, "little")
    return bytes(image)


def fixed_cases():
    """Both samples null, each one alone and both of them set."""
    def case(number, first, second):
        """One block: the two sample words hold what the case says they do."""
        seed = mask(0x500 * number + 17)
        before = {address: mask(0xC0DE_0000 + index * 0x11 + seed)
                  for index, address in enumerate(BLOCK_WORDS)}
        first, second = mask(first), mask(second)
        before[SAMPLE_A], before[SAMPLE_B] = first, second
        return {"seed": seed, "first": first, "second": second, "before": before}

    heap = emu.HEAP + 0x40_0000
    return (case(0, 0, 0),
            case(1, heap + 0x0, 0),
            case(2, 0, heap + 0x40),
            case(3, heap + 0x80, heap + 0xC0))


def random_case(rng):
    """Either sample null or a pointer of its own."""
    seed = mask(rng.getrandbits(24))
    heap = emu.HEAP + 0x40_0000

    def sample():
        return rng.choice((0, heap + rng.randrange(64) * 4))

    first, second = mask(sample()), mask(sample())
    before = {address: mask(0xC0DE_0000 + index * 0x11 + (seed & 0xFFFF))
              for index, address in enumerate(BLOCK_WORDS)}
    before[SAMPLE_A], before[SAMPLE_B] = first, second
    return {"seed": seed, "first": first, "second": second, "before": before}


class Rig:
    """One emulator with the release helper hooked; each case plants its own block."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.machine.hook(RELEASE, lambda machine: self.on_release(machine), 0)

    def on_release(self, machine):
        """The release: ECX the object; it answers and touches no register of its own."""
        self.calls.append(("release", mask(machine.mu.reg_read(CONSTANTS["ecx"]))))
        return RELEASE_ANSWER

    def plant(self, case):
        """That block and the words around it, plus a fresh window under this entry."""
        machine = self.machine
        for address, value in case["before"].items():
            machine.w32(address, mask(value))
        for address, value in witnesses():
            machine.w32(address, mask(value))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, case["seed"]))
        self.calls = []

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
                "block": {address: int.from_bytes(mu.mem_read(address, 4), "little")
                          for address in BLOCK_WORDS},
                "witnesses": {address: int.from_bytes(mu.mem_read(address, 4), "little")
                               for address, value in witnesses()},
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} first={'null' if not case['first'] else 'set'} "
                 f"second={'null' if not case['second'] else 'set'}")
        want_calls = releases_of(case, mutation)
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = ENTRY_ESP + (8 if mutation == "stack_word_left_behind" else 4)
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        for address, planted in expected_memory(case, mutation).items():
            if got["block"][address] != mask(planted):
                return (f"{where} {address & 0xFF_FFFF:#x}: got={got['block'][address]:#x} "
                        f"want={mask(planted):#x}")
        for address, planted in expected_neighbours(mutation).items():
            if got["witnesses"][address] != mask(planted):
                return (f"{where} witness {address & 0xFF_FFFF:#x}: got={got['witnesses'][address]:#x} "
                        f"want={mask(planted):#x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("first_word_not_cleared", "middle_words_not_cleared", "last_word_not_cleared",
             "null_sample_released", "sample_never_released", "releases_swapped",
             "esi_not_restored", "ecx_left_as_incoming", "edx_clobbered_by_the_release",
             "neighbour_word_zeroed_too", "stack_word_left_behind", "window_unmodelled")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} music_state_reset ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()