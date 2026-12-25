# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00572540 (copy_pair_via_indirection) of game.exe 1.14d against a model
transcribed from its disassembly and the two call sites.

Run: cd tools/emu && .venv/bin/python copy_pair_via_indirection.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00572540

`FUN_00572540` is fifteen bytes at 0x572540..0x57254e (`Disasm 0x572540 0x57254f`,
2026-12-22), `8b 01 8b 0a 8b 00 89 08 8b 52 04 89 50 04 c3`:

    00572540  mov eax,[ecx]            ; one slot holds a pointer ...
    00572542  mov ecx,[edx]            ; ... and the source's first word becomes ECX
    00572544  mov eax,[eax]            ; ... whose own first word is the copy destination
    00572546  mov [eax],ecx            ; the source's first word lands there ...
    00572548  mov edx,[edx+4]          ; ... along with its second word,
    0057254b  mov [eax+4],edx          ; four bytes higher in the same block
    0057254e  ret

Two sites call it (XrefsTo, 2026-12-22), both flag-copy loops: oldsave_npc_flags
(FUN_00532d00) copies three difficulty flag pairs into player data and d2s_load_npc_flags
(FUN_0056a470) reads them back from a save blob; each pair goes through this getter's sibling
FUN_00572550 right after. So this oracle lays the two indirection levels out explicitly — a
context slot, an intermediate block and a target — hands it a source block with a chosen word
pair, and checks the eight bytes that land in the target, every other word of all three blocks,
the registers handed back (ECX ends holding the source's first word, EAX the destination) and
the final ESP."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x572540                           # mov eax,[ecx]; mov ecx,[edx]; ... ret
NAME = "copy_pair_via_indirection"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("8b018b0a8b0089088b5204895004c3")   # the fifteen bytes above
SIBLING = 0x572550                       # the getter its callers use right after (documented)

PAIR_SIZE = 8                            # two dwords copied per call
CTX_DWORDS = 4                           # the context slot block: one pointer, rest pattern
MID_DWORDS = 4                           # the intermediate block: one pointer, rest pattern
TARGET_DWORDS = 8                        # the copy destination; both words must sit inside it

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the return word only: every argument is in a register
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops it


def pattern(seed, length):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(length))


def word(value):
    return value.to_bytes(4, "little")


class Rig:
    """One emulator reused across cases: the three blocks are rewritten per case from the same
    inputs the model gets, then the copy runs natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.ctx = machine.alloc(4 * CTX_DWORDS)
        self.mid = machine.alloc(4 * MID_DWORDS)
        self.target = machine.alloc(4 * TARGET_DWORDS)
        self.src = machine.alloc(2 * PAIR_SIZE)

    def run(self, preset, first_word, second_word, seed):
        """Lay out the context slot, the intermediate pointer and the source pair, call the copy
        with both pointers in their registers, then read back what it left."""
        machine = self.machine
        ctx_image = word(self.mid) + pattern(seed + 1, 4 * (CTX_DWORDS - 1))
        mid_image = word(self.target) + pattern(seed + 2, 4 * (MID_DWORDS - 1))
        src_image = word(first_word) + word(second_word) + pattern(seed + 3, PAIR_SIZE)
        machine.mu.mem_write(self.ctx, ctx_image)
        machine.mu.mem_write(self.mid, mid_image)
        machine.mu.mem_write(self.src, src_image)
        machine.mu.mem_write(self.target, pattern(seed + 4, 4 * TARGET_DWORDS))
        regs = {"EBX": preset["ebx"], "ESI": preset["esi"],
                "EDI": preset["edi"], "EBP": preset["ebp"]}   # EDX arrives as the source pointer
        result = machine.call(FUNC, ecx=self.ctx, edx=self.src, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")],
            "ctx": bytes(machine.read(self.ctx, len(ctx_image))),
            "mid": bytes(machine.read(self.mid, len(mid_image))),
            "src": bytes(machine.read(self.src, len(src_image))),
            "target": bytes(machine.read(self.target, len(pattern(seed + 4, 4 * TARGET_DWORDS)))),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three caller-shaped presets: both sites leave their other registers alone between calls,
    so one keeps a nonzero EBP and the others carry values of their own."""
    return [
        {"ebx": 0, "edx": 0, "esi": 0, "edi": 0, "ebp": 0},
        {"ebx": 0xDEADBEEF, "edx": 0x9ABCDEF0, "esi": 0x00572540, "edi": 0xFEE1DEAD, "ebp": 0},
        # an EBP the copy must hand back untouched
        {"ebx": 2, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF},
    ]


def random_presets(rng):
    return [{"ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "edx": rng.getrandbits(32), "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
             "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)])} for _ in range(6)]


def model(preset, first_word, second_word, ctx, mid, target, seed, mutation=None):
    """What the copy should do from its fifteen bytes and the case inputs only: the two words of
    the source land four bytes apart in the block behind two pointers, everything else stands."""
    ctx_image = word(mid) + pattern(seed + 1, 4 * (CTX_DWORDS - 1))
    mid_image = word(target) + pattern(seed + 2, 4 * (MID_DWORDS - 1))
    src_image = word(first_word) + word(second_word) + pattern(seed + 3, PAIR_SIZE)
    target_image = bytearray(pattern(seed + 4, 4 * TARGET_DWORDS))

    landed_first = first_word
    landed_second = second_word
    if mutation == "target_first_word_zeroed":
        landed_first = 0
    elif mutation == "target_second_word_zeroed":
        landed_second = 0
    elif mutation == "halves_swapped":
        landed_first, landed_second = second_word, first_word
    elif mutation == "first_from_second_src_slot":
        landed_first = second_word
    elif mutation == "second_from_first_src_slot":
        landed_second = first_word

    if mutation == "ctx_block_written":                     # as if it stored into the context too
        ctx_image = bytearray(ctx_image)
        ctx_image[4:8] = b"\0\0\0\0"
    elif mutation == "mid_block_written":                   # as if it stored into the intermediate too
        mid_image = bytearray(mid_image)
        mid_image[4:8] = b"\0\0\0\0"

    target_image[0:4] = word(landed_first)
    target_image[4:8] = word(landed_second)

    eax = target & 0xFFFFFFFF
    if mutation == "eax_not_the_destination":               # as if it answered with nothing
        eax = 0

    registers = [preset["ebx"] & 0xFFFFFFFF, first_word & 0xFFFFFFFF, second_word & 0xFFFFFFFF,
                 preset["esi"] & 0xFFFFFFFF, preset["edi"] & 0xFFFFFFFF, preset["ebp"] & 0xFFFFFFFF]
    if mutation == "registers_dropped":                     # as if the call cleared them on its way out
        registers = [0] * len(registers)
    elif mutation == "ebx_dropped":
        registers[0] = 0
    elif mutation == "ecx_holds_the_source_pointer":        # as if ECX kept the source address
        registers[1] = ctx & 0xFFFFFFFF                     # (the src sits at its own address)
    elif mutation == "esi_zeroed":
        registers[3] = 0
    elif mutation == "edi_zeroed":
        registers[4] = 0
    elif mutation == "ebp_reset":                           # as if EBP came back at zero
        registers[5] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                       # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":                    # as if the call never unwound
        esp -= 4

    return {
        "eax": eax & 0xFFFFFFFF,
        "registers": registers,
        "ctx": bytes(ctx_image),
        "mid": bytes(mid_image),
        "src": src_image,
        "target": bytes(target_image),
        "esp": esp,
    }


OBSERVABLES = ("eax", "registers", "ctx", "mid", "src", "target", "esp")

MUTATIONS = ("target_first_word_zeroed", "target_second_word_zeroed", "halves_swapped",
             "first_from_second_src_slot", "second_from_first_src_slot", "ctx_block_written",
             "mid_block_written", "eax_not_the_destination", "registers_dropped", "ebx_dropped",
             "ecx_holds_the_source_pointer", "esi_zeroed", "edi_zeroed", "ebp_reset",
             "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, tuple) and isinstance(want, tuple):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return describe(key + f"[{index}]", a, b)
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, list) and isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}" \
                    if isinstance(a, int) else f"{key}[{index}] got={a!r} want={b!r}"
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"{key} first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed presets then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 6):
        presets.extend(random_presets(rng))
    presets = presets[:max(count, 6)]
    for case_index, preset in enumerate(presets):
        first_word = (0xC0FF_E100 + case_index * 0x9E37) & 0xFFFFFFFF
        second_word = (first_word ^ (0xA5A5_0000 + case_index)) & 0xFFFFFFFF
        seed_case = seed + 1000 + case_index
        got = rig.run(preset, first_word, second_word, seed_case)
        want = model(preset, first_word, second_word, rig.ctx, rig.mid, rig.target,
                     seed_case, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} "
                        f"{key}: {difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 3
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"the pair lands in the block behind two pointers", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()