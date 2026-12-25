# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0043BF40 (bnet_message_box_code) of game.exe 1.14d against a model
transcribed from its disassembly and bnet-connect-pump.md.

Run: cd tools/emu && .venv/bin/python bnet_message_box_code.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0043bf40

`FUN_0043BF40` is twenty-four bytes at 0x43bf40..0x43bf57 (`Disasm 0x43bf40 0x43bfa0`,
2026-12-23), `55 8b ec 83 ec 08 89 4d fc 8d 4d f8 89 45 f8 e8 9c fa ff ff 8b e5 5d c3`:

    0043bf40  push ebp
    0043bf41  mov  ebp,esp
    0043bf43  sub  esp,8                  ; two frame locals below EBP
    0043bf46  mov  [ebp-4],ecx            ; save the text pointer in the high slot
    0043bf49  lea  ecx,[ebp-8]            ; the {code, text} pair starts at the low slot
    0043bf4c  mov  [ebp-8],eax            ; EAX becomes the pair's code word
    0043bf4f  call 0x43b9f0               ; bnet_message_box(ECX = &pair) (names.tsv)
    0043bf54  mov  esp,ebp                ; the frame leaves through EBP whatever EAX holds
    0043bf56  pop  ebp
    0043bf57  ret

The pair therefore reads `[&pair] = code` (the original EAX) and `[&pair+4] = text` (the
original ECX), matching bnet_message_box's documented "{code, text} pair" argument. Its
answer passes out through EAX; the body leaves ECX pointing at the frame-local pair.

Callers (XrefsTo, 2026-12-23): nine sites inside `bnet_connect_pump` (`FUN_0043c180`),
each `mov eax, code; xor ecx,ecx; call` — bnet-connect-pump.md documents the forwarded
codes ("0x14 + (p3 - 2) for unsigned p3-2 <= 6, else 0x13", "0xe") and that a live client
+0x68 gates them.

This oracle hooks bnet_message_box — capturing the pair address it is handed plus its two
words and answering with a chosen value — and checks the forwarding, that EAX carries the
answer out, that ECX ends on the frame-local pair, that the companion registers and the
ESP survive. Sixteen planted model bugs each get caught."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP, UC_X86_REG_ECX

import emu

FUNC = 0x43BF40                        # frame pair build; one call, plain RET through EBP
NAME = "bnet_message_box_code"
BOX = 0x43B9F0                         # bnet_message_box (names.tsv): ECX a {code, text} pair

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("558bec83ec08894dfc8d4df88945f8e89cfaffff8be55dc3")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the call pushed the return word only
PAIR_AT = ENTRY_ESP - 0xC              # ebp = entry-4 after push; &pair = ebp-8
ESP_AFTER_RET = ENTRY_ESP + 4          # mov esp,ebp / pop ebp / ret unwind to here

MASK = 0xFFFFFFFF

BOX_ANSWER = 0x1BAD_B00C               # what the hooked message box would return

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: bnet_message_box is hooked, reading the pair it
    is handed and answering with the case's value; the body runs natively over it."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        self.answer = BOX_ANSWER
        machine.hook(BOX, self.on_box, 0)

    def on_box(self, e):
        pair = self.machine.mu.reg_read(UC_X86_REG_ECX)
        code = self.machine.r32(pair)
        text = self.machine.r32(pair + 4)
        self.log.append(("message_box", code & MASK, text & MASK, pair - ENTRY_ESP))
        return self.answer

    def run(self, preset):
        machine = self.machine
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log), "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


# Fixed codes span the documented forwarded range and beyond; texts are distinct pointers.
FIXED = ((0xE, 0x5151_1234), (0x14, 0xD2D2_9ABC), (0x1A, 0), (0x13, 0xC0DE_0001))


def fixed_presets():
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": 0x3333_0003,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE, "ecx": 0xFEED_FACE,
             "edx": 0x0043_BF40, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) | 1 for name in REGISTERS} for _ in range(6)]


def model(preset, code, text, mutation=None):
    """What the twenty-four bytes should hand back from the case inputs alone: one
    bnet_message_box call on a frame-local pair holding {code, text}, its answer through
    EAX and ECX left on that pair."""
    log = (("message_box", code & MASK, text & MASK, PAIR_AT - ENTRY_ESP),)

    if mutation == "box_skipped":                         # as if the call did not happen
        log = ()
    elif mutation == "code_and_text_swapped":             # as if the pair words traded places
        log = (("message_box", text & MASK, code & MASK, PAIR_AT - ENTRY_ESP),)
    elif mutation == "pair_base_off_by_four":             # as if the pair started one word up
        log = (("message_box", text & MASK, 0, PAIR_AT - ENTRY_ESP + 4),)
    elif mutation == "saved_text_not_stored":             # as if [ebp-4] failed to take the pointer
        log = (("message_box", code & MASK, 0, PAIR_AT - ENTRY_ESP),)

    eax = BOX_ANSWER & MASK
    registers = {name: preset[name.lower()] & MASK for name in REGISTERS}
    registers["ecx"] = PAIR_AT                    # the body leaves ECX on the frame-local pair

    if mutation == "eax_lost":                            # as if the answer died on the way out
        eax = 0
    elif mutation == "eax_byte_only":                     # as if only the low byte survived
        eax &= 0xFF
    elif mutation == "eax_one":                           # as if a constant flag came back instead
        eax = 1
    elif mutation == "eax_is_code":                       # as if the forwarded code won
        eax = code & MASK
    elif mutation == "eax_is_text":                       # as if the text pointer won
        eax = text & MASK

    if mutation == "ecx_restored_to_text":                # as if the body restored ECX at exit
        registers["ecx"] = text & MASK
    elif mutation == "esi_clobbered":                     # as if the answer landed in ESI too
        registers["esi"] = eax & MASK
    elif mutation == "edi_clobbered":
        registers["edi"] = code & MASK
    elif mutation == "registers_cleared":                 # as if the body cleared them
        registers = dict.fromkeys(REGISTERS, 0)
    elif mutation == "ebp_not_popped":                    # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                   # as if the frame left a word down
        esp -= 4
    elif mutation == "esp_long_by_four":                  # as if an extra unwind ran
        esp += 4

    return {"log": log, **registers, "eax": eax, "esp": esp}


OBSERVABLES = ("log",) + REGISTERS + ("esp",)

MUTATIONS = ("box_skipped", "code_and_text_swapped", "pair_base_off_by_four",
             "saved_text_not_stored", "eax_lost", "eax_byte_only", "eax_one",
             "eax_is_code", "eax_is_text", "ecx_restored_to_text", "esi_clobbered",
             "edi_clobbered", "registers_cleared", "ebp_not_popped", "esp_short_by_four",
             "esp_long_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (list, tuple)) and isinstance(want, (list, tuple)):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}]: got={a!r} want={b!r}"
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones and compare against the model (with the
    mutation applied)."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        if case_index < len(FIXED):
            code, text = FIXED[case_index]
        else:
            code = rng.choice((0xE,) + tuple(range(0x13, 0x1B))) | rng.getrandbits(28) & ~0xF
            text = rng.getrandbits(32)
        rig.answer = rng.getrandbits(32) | 0xBAD0_0000 if case_index >= len(FIXED) \
            else BOX_ANSWER
        got = rig.run(dict(preset, eax=code, ecx=text))
        want = model(preset, code, text, mutation)
        if case_index >= len(FIXED):
            want["eax"] = rig.answer & MASK   # the hooked box answers with the case value
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} code=0x{code:08x} "
                    f"text=0x{text:08x} {key}: {difference}")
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
    fixed = len(FIXED)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"one message-box call on the frame pair, its answer through EAX", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()