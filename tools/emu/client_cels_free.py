# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's client cel free FUN_00472bd0 against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python client_cels_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00472bd0

    00472bd0  PUSH ESI
    00472bd1  MOV ESI,0x7a89b0               ; the first range starts here ...
    00472bd6  MOV ECX,dword ptr [ESI]        ; ... and each of its words is loaded in turn
    00472bd8  TEST ECX,ECX
    00472bda  JZ 0x00472be7                  ; a null word is neither freed nor stored over
    00472bdc  CALL 0x00478a00                ; ECX that block; no word, a bare RET
    00472be1  MOV dword ptr [ESI],0x0        ; ... and then cleared
    00472be7  ADD ESI,0x4
    00472bea  CMP ESI,0x7a89c0               ; four words: +0xb0, +0xb4, +0xb8 and +0xbc
    00472bf0  JL 0x00472bd6
    00472bf2  MOV ESI,0x7a893c               ; the second range starts here ...
    00472bf7  MOV ECX,dword ptr [ESI]
    00472bf9  TEST ECX,ECX
    00472bfb  JZ 0x00472c08
    00472bfd  CALL 0x00478a00
    00472c02  MOV dword ptr [ESI],0x0
    00472c08  ADD ESI,0x4
    00472c0b  CMP ESI,0x7a894c               ; four more: +0x3c, +0x40, +0x44 and +0x48
    00472c11  JL 0x00472bf7
    00472c13  POP ESI                        ; its own saved word comes back ...
    00472c14  RET                            ; ... and nothing else is stored

(`Disasm 00472BD0..00472C40`, read on 2026-12-21; the next function starts at 0x472c20. The free runs
for hooked, since it reaches two further helpers of its own: `MOV ESI,ECX` keeps the block, calls
`FUN_00601a50` with it pushed and then `FUN_0040b3c0` on it with 0x7a and a string at 0x6d723c before
its bare `RET`, so it takes no word. `XrefsTo 00472bd0` lists one caller, `FUN_0044c890`. Nothing here
is compared against d2d: the port's counterpart is `apps/d2d` teardown (not compared).)

The claim is those two ranges and their order, that a null word is left alone while a set one is freed
and then cleared, and what the function leaves in the registers. Observables: the free's own log, the
whole window round both ranges, seven registers and `ESP`. Fixed cases walk all eight words null, each
range on its own with distinct blocks and one with holes in it. `--mutation-check` plants one defect at
a time in the model: `first_range_start_wrong`, `first_range_end_wrong`, `second_range_start_wrong`,
`second_range_end_wrong`, `ranges_in_the_other_order`, `slot_stride_doubled`, `null_word_freed`,
`cleared_word_left_alone`, `free_takes_the_slot_address`, `free_answer_becomes_ecx`,
`esi_not_restored`, `edx_clobbered`, `eax_is_the_last_window_word`, `window_written` and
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

FUNC = 0x472BD0                          # no argument at all; a bare RET after restoring ESI
FREE = 0x478A00                          # ECX the block, no word it pops itself
FIRST_START = 0x7A89B0                   # the two ranges of words ...
FIRST_END = 0x7A89C0                     # ... each four words long, the first walked first
SECOND_START = 0x7A893C
SECOND_END = 0x7A894C
SLOT_STRIDE = 4
WINDOW_BASE = 0x7A8900                   # a window either side of both ranges
WINDOW_SIZE = 0x100
BLOCK_SIZE = 0x40
BLOCK_COUNT = 16
FREE_ANSWER = 0x2C1F0DDE                 # what the hooked free hands back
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


def dword(value):
    return mask(value).to_bytes(4, "little")


def signed(value):
    """That word read as the game reads it."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def blocks_of(case):
    """The block area this case plants: one slot per planted word and pattern between them."""
    area = bytearray(pattern(BLOCK_COUNT * BLOCK_SIZE, mask(case["seed"] + BLOCKS)))
    for index, address in enumerate(case["planted"].values()):
        area[index * BLOCK_SIZE: index * BLOCK_SIZE + 4] = dword(address)
    return bytes(area)


def slot_addresses():
    """The eight words the two ranges hold."""
    return ([FIRST_START + index * SLOT_STRIDE for index in range(4)]
            + [SECOND_START + index * SLOT_STRIDE for index in range(4)])


def word_at(case, address):
    """That address's own word: its block when the case sets it and null otherwise."""
    return case["planted"].get(address, 0)


def window_image(case):
    """The window as this case plants it: pattern everywhere and its own words in both ranges."""
    image = bytearray(pattern(WINDOW_SIZE, mask(case["seed"] + WINDOW_BASE)))
    for address in slot_addresses():
        offset = address - WINDOW_BASE
        image[offset: offset + 4] = dword(word_at(case, address))
    return bytes(image)


def ranges_of(case, mutation=None):
    """The two ranges and the order they are walked in, as this implementation reads them."""
    first = {"first_range_start_wrong": FIRST_START + 4}.get(mutation, FIRST_START)
    first_end = {"first_range_end_wrong": FIRST_END - 4}.get(mutation, FIRST_END)
    second = {"second_range_start_wrong": SECOND_START + 4}.get(mutation, SECOND_START)
    second_end = {"second_range_end_wrong": SECOND_END + 4}.get(mutation, SECOND_END)
    stride = SLOT_STRIDE * (2 if mutation == "slot_stride_doubled" else 1)
    spans = ((first, first_end), (second, second_end))
    if mutation == "ranges_in_the_other_order":
        spans = (spans[1], spans[0])
    return [(start, end, stride) for start, end in spans]


def walk(case, mutation=None):
    """(address, word) for every set word those ranges hold, in the order they are walked."""
    image = window_image(case)
    found = []
    for start, end, stride in ranges_of(case, mutation):
        address = start
        while address < end:
            offset = address - WINDOW_BASE
            assert len(image[offset: offset + 4]) == 4
            value = int.from_bytes(image[offset: offset + 4], "little")
            if value or mutation == "null_word_freed":     # a null word is left alone by the stock code
                found.append((address, value))
            address += stride
    return found


def expected_window(case, mutation=None):
    """The window after the call: every freed word cleared, if the model clears them at all."""
    image = bytearray(window_image(case))
    if mutation != "cleared_word_left_alone":
        for address, _word in walk(case, mutation):
            offset = address - WINDOW_BASE
            image[offset: offset + 4] = dword(0)
    if mutation == "window_written":
        return b"\x00\x00\x00\x00" + bytes(image[4:])
    return bytes(image)


def registers_of(case, mutation=None):
    """The registers it leaves: its own ESI back and the last word of the second range in ECX."""
    incoming = incoming_of(case)
    image = window_image(case)
    last_offset = SECOND_END - WINDOW_BASE - SLOT_STRIDE
    outgoing = dict(incoming)
    outgoing["eax"] = FREE_ANSWER if walk(case, mutation) else incoming["eax"]
    outgoing["ecx"] = int.from_bytes(image[last_offset: last_offset + 4], "little")
    if mutation == "free_answer_becomes_ecx" and walk(case, mutation):
        outgoing["ecx"] = FREE_ANSWER
    if mutation == "esi_not_restored":
        outgoing["esi"] = ENTRY_ESP - 4
    if mutation == "edx_clobbered":
        outgoing["edx"] = 0x3D000000 + (case["seed"] & 0xFFFF)
    if mutation == "eax_is_the_last_window_word":
        outgoing["eax"] = int.from_bytes(image[WINDOW_SIZE - 4: WINDOW_SIZE], "little")
    return {name: outgoing[name] for name in REGISTERS}


def incoming_of(case):
    """The registers a caller leaves behind; this function saves ESI only."""
    low = case["seed"] & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x43000000 + low,
            "edx": 0x55000000 + low, "esi": 0x67000000 + low, "edi": 0x79000000 + low,
            "ebp": 0x7FFE0000 + low}


def events_of(case, mutation=None):
    """The free's own log: one entry per set word, with the block it was handed."""
    entries = []
    for address, word in walk(case, mutation):
        given = address if mutation == "free_takes_the_slot_address" else word
        entries.append(("free", (mask(given),)))
    return tuple(entries)


def model(case, mutation=None):
    """The observables for that case."""
    return {"events": events_of(case, mutation),
            "window": expected_window(case, mutation),
            "blocks": blocks_of(case),
            "registers": registers_of(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("first_range_start_wrong", "first_range_end_wrong", "second_range_start_wrong",
             "second_range_end_wrong", "ranges_in_the_other_order", "slot_stride_doubled",
             "null_word_freed", "cleared_word_left_alone", "free_takes_the_slot_address",
             "free_answer_becomes_ecx", "esi_not_restored", "edx_clobbered",
             "eax_is_the_last_window_word", "window_written", "esp_off_by_four")

BLOCKS = emu.HEAP + 0x50000              # the block area and the window these cases plant


class Rig:
    """One emulator; the free hooked and the window replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        machine.hook(FREE, lambda current: self.on_free(current), 0)

    def on_free(self, machine):
        """The block it was handed."""
        mu = machine.mu
        self.events += (("free", (mask(mu.reg_read(x86_const.UC_X86_REG_ECX)),)),)
        return FREE_ANSWER

    def plant(self, case):
        mu = self.machine.mu
        seed = mask(case["seed"])
        mu.mem_write(BLOCKS, blocks_of(case))
        mu.mem_write(WINDOW_BASE, pattern(WINDOW_SIZE, mask(seed + WINDOW_BASE)))
        for address in slot_addresses():                    # both ranges' words, nulls included
            self.machine.w32(address, word_at(case, address))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.plant(case)
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: mask(incoming[name]) for name in REGISTERS})
        return {"events": self.events, "window": bytes(mu.mem_read(WINDOW_BASE, WINDOW_SIZE)),
                "blocks": bytes(mu.mem_read(BLOCKS, BLOCK_COUNT * BLOCK_SIZE)),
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
        return "the registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def case_of(seed, planted):
    """A window whose set words are those blocks; anything left out stays null."""
    return {"seed": seed, "planted": dict(planted)}


def fixed_cases():
    """All eight words null, each range set on its own with distinct blocks and one with holes."""
    first = [FIRST_START + index * SLOT_STRIDE for index in range(4)]
    second = [SECOND_START + index * SLOT_STRIDE for index in range(4)]
    return (case_of(1, {}),
            case_of(2, {address: BLOCKS + 0x100 * index for index, address in enumerate(first)}),
            case_of(3, {address: BLOCKS + 0x100 * (index + 4) for index, address in enumerate(second)}),
            case_of(4, {first[0]: BLOCKS, first[2]: BLOCKS + 0x100, second[1]: BLOCKS + 0x200}))


def random_case(rng):
    """Any subset of those eight words set; the rest stay null."""
    planted = {address: BLOCKS + 0x100 * (index % BLOCK_COUNT)
               for index, address in enumerate(slot_addresses()) if rng.random() < 0.6}
    return case_of(rng.getrandbits(24), planted)


def describe_case(case):
    """One line naming the case's own inputs."""
    return "planted " + " ".join(f"{address:#x}->{block:#x}" for address, block in
                                 sorted(case["planted"].items())) or "no word set"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "window", "blocks", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {describe_case(case)} {key}: "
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} client_cels_free "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()