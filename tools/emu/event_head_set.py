# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00553970 (event_head_set) of game.exe 1.14d against a model
transcribed from its disassembly and the four call sites.

Run: cd tools/emu && .venv/bin/python event_head_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00553970

`FUN_00553970` is eleven bytes at 0x553970..0x55397a (`Disasm 0x553970 0x55397f`,
2026-12-22), `85 c9 74 06 89 91 dc 00 00 00 c3`:

    00553970  test ecx,ecx               ; a null object has no head to set ...
    00553972  jz   0x0055397a            ; ... and leaves it alone entirely
    00553974  mov  dword ptr [ecx+0xdc],edx   ; otherwise the +0xdc head link becomes EDX
    0055397a  ret

Four sites call it, per XrefsTo 2026-12-22: event_node_release (FUN_00540cd0) uses it for a
head's owner word, list_head_drop_then_zero (FUN_00540f30) tail-calls it with 0 so the head
ends unset, and owner_event_list_drop (FUN_00540ee0) zeroes +0xdc after dropping every node.
So this oracle hands the setter a no-zero-byte block, one value in each register, checks that
exactly the +0xdc word changed for a live pointer, and that a null pointer changes nothing."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x553970                           # test ecx,ecx; jz +6; mov [ecx+0xdc],edx; ret
NAME = "event_head_set"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("85c974068991dc000000c3")   # the eleven bytes above
FIELD = 0xDC                           # the head link's offset inside the object
WORD_SIZE = 4

BLOCK_SIZE = 0x100                     # a fake event-list owner; +0xdc must sit inside it

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the return word only: this call takes no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops it

PRESERVED = ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")   # what it must hand back


def pattern(seed):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(BLOCK_SIZE))


def word(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator reused across cases: the block, its contents and every incoming register are
    rewritten per case from the same inputs the model gets."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.block = machine.alloc(BLOCK_SIZE)

    def run(self, preset, value, seed):
        """Point ECX at the block (or not), put one value in each register and call the setter,
        then read back what it left."""
        machine = self.machine
        data = pattern(seed)
        machine.mu.mem_write(self.block, data)
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EDX": value, "ESI": preset["esi"],
                "EDI": preset["edi"], "EBP": preset["ebp"]}
        holds = not preset["null"]
        result = machine.call(FUNC, ecx=self.block if holds else 0, edx=value, regs=regs,
                              limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PRESERVED],
            "block": bytes(machine.read(self.block, BLOCK_SIZE)) if holds else b"",
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three presets shaped like the sites: list_head_drop_then_zero tail-calls with a zero
    value, event_node_release hands a real node in EDX, and one keeps a nonzero EBP."""
    return [
        {"eax": 0x2A, "ebx": 0, "esi": 0, "edi": 0, "ebp": 0, "null": False},
        # the null-object guard: nothing may be stored, and EAX rides through
        {"eax": 0xBEEFCAFE, "ebx": 0xDEADBEEF, "esi": 0x12345678, "edi": 0x9ABCDEF0,
         "ebp": 0xFEE1DEAD, "null": True},
        # a zero value on a live pointer must still change the word from its no-zero pattern
        {"eax": 1, "ebx": 2, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF, "null": False},
    ]


def random_presets(rng):
    return [{"eax": rng.getrandbits(32),
             "ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
             "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)]),
             "null": bool(rng.randrange(8))} for _ in range(6)]


def value_for(preset, index):
    """The word that rides in EDX: one fixed preset sends a zero on purpose."""
    if index == 2:
        return 0
    return (0x1FA0E000 + index * 0x109) & 0xFFFFFFFF


def model(preset, value, data, ctx_block, mutation=None):
    """What the setter should do from its eleven bytes and the case inputs only: one word at
    +0xdc becomes EDX for a live pointer, nothing happens for a null one."""
    holds = not preset["null"]
    eax = preset["eax"] & 0xFFFFFFFF
    if mutation == "eax_zeroed":                      # as if it cleared EAX on the way out
        eax = 0
    elif mutation == "answer_is_the_value":           # as if it answered with what it stored
        eax = value & 0xFFFFFFFF

    # the harness reads no block for a null case; the mutant claims one was written
    block = data if (holds or mutation == "null_case_stored") else b""
    if holds:
        block = data[:FIELD] + word(value) + data[FIELD + WORD_SIZE:]
        if mutation == "wrong_offset_down":           # as if it stored 4 bytes lower
            block = data[:FIELD - 4] + word(value) + data[FIELD - 4 + WORD_SIZE:FIELD] \
                + data[FIELD:FIELD + WORD_SIZE] + data[FIELD + WORD_SIZE:]
        elif mutation == "wrong_offset_up":           # as if it stored 4 bytes higher
            block = data[:FIELD + 4] + word(value) + data[FIELD + 8:]
        elif mutation == "value_zeroed":              # as if it stored a zero instead
            block = data[:FIELD] + word(0) + data[FIELD + WORD_SIZE:]
        elif mutation == "zero_value_skipped":        # as if a zero value skipped the store too
            if (value & 0xFFFFFFFF) == 0:
                block = data
        elif mutation == "high_word_untouched":       # as if only a word fit in the slot
            old_high = data[FIELD + 2:FIELD + WORD_SIZE]
            block = data[:FIELD] + word(value & 0xFFFF) + old_high
        elif mutation == "block_written":             # as if it stored one more word below
            block = bytearray(data[:FIELD] + word(value) + data[FIELD + WORD_SIZE:])
            block[FIELD - 4:FIELD] = b"\0\0\0\0"
    # ECX hands back whatever pointer the caller gave it — the block or the null
    after = [preset["ebx"] & 0xFFFFFFFF, ctx_block & 0xFFFFFFFF if holds else 0,
             value & 0xFFFFFFFF, preset["esi"] & 0xFFFFFFFF,
             preset["edi"] & 0xFFFFFFFF, preset["ebp"] & 0xFFFFFFFF]
    if mutation == "registers_dropped":               # as if the call cleared them on its way out
        after = [0] * len(after)
    elif mutation == "ebx_dropped":
        after[0] = 0
    elif mutation == "esi_zeroed":
        after[3] = 0
    elif mutation == "edi_zeroed":
        after[4] = 0
    elif mutation == "ebp_reset":                     # as if EBP came back at zero
        after[5] = 0
    elif mutation == "ecx_dropped_after_call":        # as if ECX came back null
        after[1] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                 # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":              # as if the call never unwound
        esp -= 4

    return {
        "eax": eax & 0xFFFFFFFF,
        "registers": after,
        "block": bytes(block),
        "esp": esp,
    }


OBSERVABLES = ("eax", "registers", "block", "esp")

MUTATIONS = ("eax_zeroed", "answer_is_the_value", "wrong_offset_down", "wrong_offset_up",
             "value_zeroed", "zero_value_skipped", "high_word_untouched", "block_written",
             "null_case_stored", "registers_dropped", "ebx_dropped", "esi_zeroed", "edi_zeroed",
             "ebp_reset", "ecx_dropped_after_call")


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
        value = value_for(preset, case_index)
        data = pattern(seed + case_index)
        got = rig.run(preset, value, seed + case_index)
        want = model(preset, value, data, rig.block if not preset["null"] else 0, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} null={preset['null']} "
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
          f"a null object is left alone", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()