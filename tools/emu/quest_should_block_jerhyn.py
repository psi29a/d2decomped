# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0059f570 (quest_should_block_jerhyn) of game.exe 1.14d against a model
transcribed from its disassembly and its one call site.

Run: cd tools/emu && .venv/bin/python quest_should_block_jerhyn.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0059f570

`FUN_0059f570` is fifteen bytes at 0x59f570..0x59f57e (`Disasm 0x59f570 0x59f580`,
2026-12-22), `e8 9b ff ff ff 2c 01 f6 d8 1b c0 83 c0 01 c3`:

    0059f570  call 0x59f510         ; jerhyn_block_check, fastcall with ECX the quest context
    0059f575  sub al,0x1            ; ... and compare its answer's low byte with 1
    0059f577  neg al                ; the carry of that comparison feeds the SBB
    0059f579  sbb eax,eax           ; zero when the low byte was exactly 1, minus one otherwise
    0059f57b  add eax,0x1           ; so the answer is 1 only for a low byte of 1
    0059f57e  ret

The wrapper hands ECX straight through to `jerhyn_block_check` (names.tsv: record kind
0xb and its gates over the quest context) and turns that fastcall result into a plain
0/1: one when the low byte of EAX is exactly 1, zero otherwise, with the upper bytes
of the answer irrelevant to the outcome. XrefsTo 0x59f570 (2026-12-22) lists one call
site, `005e71ab` inside FUN_005e7130: `mov ecx,edi; call; test eax,eax; jnz` — a clear
answer stands Jerhyn at 0x28 (40) frames through the zero-arm's `push 0x28; call
0x5de080`, and town-npcs.md names this wrapper QUEST_ShouldBlockJerhyn gating
QUEST_JerhynNpcAILogic (FUN_0059f580).

So this oracle hooks jerhyn_block_check itself, hands the wrapper a quest-context
pointer in ECX plus caller-shaped register presets, feeds it block-check answers that
sweep the low bytes and cross the 0x100 boundary with garbage high bytes, and checks
the boolean that comes back, the registers handed through and the final ESP."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x59F570                           # call jerhyn_block_check; sub/neg/sbb/add idiom; ret
NAME = "quest_should_block_jerhyn"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("e89bffffff2c01f6d81bc083c001c3")   # the fifteen bytes above
BLOCK_CHECK = 0x59F510                   # jerhyn_block_check: the fastcall this wraps

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the return word only: ECX carries the context
ESP_AFTER_RET = ENTRY_ESP + 4            # the plain RET pops it


class Rig:
    """One emulator reused across cases: jerhyn_block_check is hooked to answer with a chosen
    32-bit value, the wrapper runs natively over it."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.answer = 0
        self.quest_ctx = machine.alloc(64)               # a fake quest context for ECX
        machine.mu.mem_write(self.quest_ctx, b"\x11\x22\x33\x44" + b"\x55" * 60)
        machine.hook(BLOCK_CHECK, self.on_block_check, 0)

    def on_block_check(self, e):
        return self.answer

    def run(self, preset, answer):
        """Hand the wrapper the context in ECX and the caller's register values, call it, then
        read back what it left."""
        machine = self.machine
        self.answer = answer
        regs = {"EBX": preset["ebx"], "ESI": preset["esi"],
                "EDI": preset["edi"], "EBP": preset["ebp"]}   # ECX as the call's ecx kwarg
        result = machine.call(FUNC, ecx=self.quest_ctx, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")],
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Caller-shaped presets: FUN_005e7130 keeps its other registers live across the call, so
    one preset carries nonzero EBX/ESI/EDI and the EBP of a frame."""
    return [
        {"ebx": 0, "esi": 0, "edi": 0, "ebp": 0},
        {"ebx": 0xDEADBEEF, "esi": 0x0059F570, "edi": 0xFEE1DEAD, "ebp": 0},
        # an EBP the wrapper must hand back untouched
        {"ebx": 2, "esi": 4, "edi": 6, "ebp": 0x7FFEFEFF},
    ]


# The eight block-check answers the fixed presets pair with: a low-byte sweep across the
# equality point, the 0xFF edge, and two values whose high bytes make the outcome depend on
# the low byte alone.
FIXED_ANSWERS = (0, 1, 2, 3, 0xFF, 0x0001_0001, 0x0001_0000, 0xDEAD_BEEF)


def random_presets(rng):
    return [{"ebx": rng.getrandbits(32), "esi": rng.getrandbits(32),
             "edi": rng.getrandbits(32), "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)])}
            for _ in range(6)]


def random_answers(rng):
    """Full 32-bit answers with low bytes biased onto the equality point and its edges."""
    out = []
    for _ in range(6):
        value = rng.getrandbits(32)
        low = rng.choice((0, 1, 2, 0xFF)) if rng.randrange(4) == 0 else rng.randrange(0x100)
        out.append((value & ~0xFF) | low)
    return out


def model(preset, answer, quest_ctx, mutation=None):
    """What the wrapper should do from its fifteen bytes and the case inputs only: a boolean
    that is one exactly when the block-check answer's low byte is 1."""
    is_one = (answer & 0xFF) == 1
    eax = 1 if is_one else 0
    registers = [preset["ebx"] & 0xFFFFFFFF, quest_ctx & 0xFFFFFFFF, 0,
                 preset["esi"] & 0xFFFFFFFF, preset["edi"] & 0xFFFFFFFF,
                 preset["ebp"] & 0xFFFFFFFF]

    if mutation == "always_one":                          # as if the comparison always matched
        eax = 1
    elif mutation == "always_zero":                       # as if it never matched
        eax = 0
    elif mutation == "full_word_eq_one":                  # comparing the whole answer, not its byte
        eax = 1 if answer == 1 else 0
    elif mutation == "low_byte_off_by_one":               # testing against 2 instead of 1
        eax = 1 if (answer & 0xFF) == 2 else 0
    elif mutation == "high_byte_eq_one":                  # reading the second-lowest byte
        eax = 1 if ((answer >> 8) & 0xFF) == 1 else 0
    elif mutation == "complemented":                      # as if a matching low byte gave zero
        eax = 0 if is_one else 1
    elif mutation == "false_arm_all_ones":                # the minus-one arm landing unmasked
        eax = 0xFFFFFFFF if not is_one else eax
    elif mutation == "true_arm_two":                      # as if the add produced two on a hit
        eax = 2 if is_one else eax

    if mutation == "eax_passthrough":                     # as if it returned the raw answer
        eax = answer & 0xFFFFFFFF

    if mutation == "ecx_zeroed":                          # as if ECX lost the context pointer
        registers[1] = 0
    elif mutation == "registers_dropped":                 # as if the call cleared them on its way out
        registers = [0] * len(registers)
    elif mutation == "ebx_dropped":
        registers[0] = 0
    elif mutation == "esi_zeroed":
        registers[3] = 0
    elif mutation == "ebp_reset":                         # as if EBP came back at zero
        registers[5] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                     # as if it cleaned an extra word
        esp += 4

    return {"eax": eax & 0xFFFFFFFF, "registers": registers, "esp": esp}


OBSERVABLES = ("eax", "registers", "esp")

MUTATIONS = ("always_one", "always_zero", "full_word_eq_one", "low_byte_off_by_one",
             "high_byte_eq_one", "complemented", "false_arm_all_ones", "true_arm_two",
             "eax_passthrough", "ecx_zeroed", "registers_dropped", "ebx_dropped",
             "esi_zeroed", "ebp_reset", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, list) and isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}"
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed presets with their answers then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    answers = list(FIXED_ANSWERS)
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
        answers.extend(random_answers(rng))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        answer = answers[case_index] & 0xFFFFFFFF
        got = rig.run(preset, answer)
        want = model(preset, answer, rig.quest_ctx, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} answer=0x{answer:08x} "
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
    fixed = 8
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"one only when the block-check answer's low byte is 1", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()