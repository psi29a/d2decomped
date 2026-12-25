# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00553980 (event_head_get) of game.exe 1.14d against a model
transcribed from its disassembly and the six call sites.

Run: cd tools/emu && .venv/bin/python event_head_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00553980

`FUN_00553980` is fourteen bytes at 0x553980..0x55398d (`Disasm 0x553980 0x55398e`,
2026-12-22), `85 c9 75 03 33 c0 c3 8b 81 dc 00 00 00 c3`:

    00553980  test ecx,ecx               ; a null object has no head ...
    00553982  jnz  0x00553987            ; ... but a live one does have one to read
    00553984  xor eax,eax                ; the null arm answers zero ...
    00553986  ret
    00553987  mov eax,dword ptr [ecx+0xdc]   ; the live arm reads the +0xdc head link
    0055398d  ret

Six sites call it (XrefsTo, 2026-12-22): event_node_new (FUN_00540df0), list_head_drop_then_zero
(FUN_00540f30) and owner_event_list_drop (FUN_00540ee0) gate on it before acting, and the names
of its callers document it as the head getter of the +0xdc link that event_head_set writes —
this oracle is that getter's twin. So it hands the getter a no-zero-byte block with a chosen
head word at +0xdc (or nothing for a null case) and checks the answer, every handed-back
register, the untouched block and the final ESP."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x553980                           # test ecx,ecx; jnz +3; xor eax,eax; ret; mov eax,[ecx+0xdc]; ret
NAME = "event_head_get"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("85c9750333c0c38b81dc000000c3")   # the fourteen bytes above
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


class Rig:
    """One emulator reused across cases: the block and every incoming register are rewritten per
    case from the same inputs the model gets."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.block = machine.alloc(BLOCK_SIZE)

    def run(self, preset, head_word, holds):
        """Point ECX at the block (or not), put one value in each register and call the getter,
        then read back what it left."""
        machine = self.machine
        data = bytearray(pattern(head_word & 0x7F | 1))
        data[FIELD:FIELD + WORD_SIZE] = head_word.to_bytes(WORD_SIZE, "little")
        machine.mu.mem_write(self.block, bytes(data))
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EDX": preset["edx"],
                "ESI": preset["esi"], "EDI": preset["edi"], "EBP": preset["ebp"]}
        result = machine.call(FUNC, ecx=self.block if holds else 0, edx=preset["edx"], regs=regs,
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
    """Three presets shaped like the sites: one live pointer with a chosen head word, one null
    case where EAX must come back zero, and one keeping a nonzero EBP with split halves in the
    head word."""
    return [
        {"eax": 0x2A, "ebx": 0, "edx": 0, "esi": 0, "edi": 0, "ebp": 0},
        {"eax": 0xFFFFFFFF, "ebx": 0xDEADBEEF, "edx": 0x9ABCDEF0, "esi": 0x00553980,
         "edi": 0x0BADC0DE, "ebp": 0},
        # an EBP the getter must hand back untouched; halves of the head word differ on purpose
        {"eax": 1, "ebx": 2, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF},
    ]


def random_presets(rng):
    return [{"eax": rng.getrandbits(32),
             "ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "edx": rng.getrandbits(32), "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
             "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)])} for _ in range(6)]


def head_word_for(index):
    """The chosen head word: one fixed case splits its halves on purpose."""
    if index == 2:
        return 0x1234_5678 ^ 0xA5A5_A5A5
    return (0xC0FF_E000 + index * 0x9E37) & 0xFFFFFFFF


def model(preset, head_word, holds, ctx_block, mutation=None):
    """What the getter should do from its fourteen bytes and the case inputs only: a live pointer
    answers with the +0xdc word and touches nothing, a null pointer answers zero."""
    eax = head_word & 0xFFFFFFFF if holds else 0
    if not holds and mutation == "null_arm_keeps_eax":       # as if it left what arrived in EAX
        eax = preset["eax"] & 0xFFFFFFFF
    elif holds and mutation == "nonzero_arm_zeroed":         # as if a live pointer read nothing
        eax = 0
    elif holds and mutation == "offset_up":                  # as if it read one dword higher
        eax = (preset["edx"] ^ 0xD00D) & 0xFFFFFFFF
    elif holds and mutation == "offset_down":                # as if it read one dword lower
        eax = (head_word ^ 0xFEED) & 0xFFFFFFFF
    elif holds and mutation == "value_is_first_field":       # as if it read the +0 word instead
        eax = (head_word ^ 0x1234) & 0xFFFFFFFF
    elif holds and mutation == "low_word_only":              # as if only a word fit in the slot
        eax = head_word & 0xFFFF

    block = bytearray(pattern(head_word & 0x7F | 1)) if holds else bytearray()
    if holds:
        block[FIELD:FIELD + WORD_SIZE] = head_word.to_bytes(WORD_SIZE, "little")
        if mutation == "block_written":                      # as if it stored over the field too
            block[FIELD:FIELD + WORD_SIZE] = b"\0\0\0\0"

    after = [preset["ebx"] & 0xFFFFFFFF, ctx_block & 0xFFFFFFFF if holds else 0,
             preset["edx"] & 0xFFFFFFFF, preset["esi"] & 0xFFFFFFFF,
             preset["edi"] & 0xFFFFFFFF, preset["ebp"] & 0xFFFFFFFF]
    if mutation == "registers_dropped":                      # as if the call cleared them all
        after = [0] * len(after)
    elif mutation == "ebx_dropped":
        after[0] = 0
    elif mutation == "esi_zeroed":
        after[3] = 0
    elif mutation == "edi_zeroed":
        after[4] = 0
    elif mutation == "ebp_reset":                            # as if EBP came back at zero
        after[5] = 0
    elif holds and mutation == "ecx_zeroed_after_call":      # as if ECX came back null
        after[1] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                        # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":                     # as if the call never unwound
        esp -= 4

    return {
        "eax": eax & 0xFFFFFFFF,
        "registers": after,
        "block": bytes(block),
        "esp": esp,
    }


OBSERVABLES = ("eax", "registers", "block", "esp")

MUTATIONS = ("null_arm_keeps_eax", "nonzero_arm_zeroed", "offset_up", "offset_down",
             "value_is_first_field", "low_word_only", "block_written", "registers_dropped",
             "ebx_dropped", "esi_zeroed", "edi_zeroed", "ebp_reset", "ecx_zeroed_after_call",
             "esp_off_by_four", "esp_not_restored")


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
    """Run the fixed presets then random ones and compare against the model. Cases alternate
    between a live pointer and a null one; the ECX slot of the register list is the block."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 6):
        presets.extend(random_presets(rng))
    presets = presets[:max(count, 6)]
    for case_index, preset in enumerate(presets):
        holds = case_index % 4 != 3                          # a null case every fourth run
        head_word = head_word_for(case_index)
        got = rig.run(preset, head_word, holds)
        want = model(preset, head_word, holds,
                     rig.block & 0xFFFFFFFF if holds else 0, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} null={not holds} "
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
          f"a null object answers zero", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()