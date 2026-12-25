# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00497270 (stamina_gold_colour_index) of game.exe 1.14d against a model
transcribed from its disassembly and the documented UI colour caches.

Run: cd tools/emu && .venv/bin/python stamina_gold_colour_index.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00497270

`FUN_00497270` is twenty-three bytes at 0x497270..0x497286 (`Disasm 0x497270 0x497288`,
2026-12-23), `6a 4c 68 c0 00 00 00 68 f4 00 00 00 e8 ff 3e 06 00 a2 bb ef 7b 00 c3`:

    00497270  push 0x4c               ; b of the gold RGB triple
    00497272  push 0xc0               ; g
    00497277  push 0xf4               ; r
    0049727c  call 0x4fb180           ; nearest-palette search (automap.md: FUN_004fb180(r, g, b))
    00497281  mov [0x7befbb],al       ; cache the palette index low byte
    00497286  ret

The callee reads three stack words (RET 0xc, `Disasm 0x4fb180 0x4fb260`), searches the
0x100-entry palette at 0x81e668 and answers with an index; its answer passes back through
in EAX. char-panel.md documents DAT_007befbb: the stamina bar (FUN_004975b0) colours
itself red (ff,0,0), gold (f4,c0,4c) and blue (0,0,ff) through the same search — and it
recomputes this very gold index into the same byte (writes at 0x49760e, MOVZX read at
0x49761d, XrefsTo on the data 2026-12-23), so the bar reads a stale or missing cache the
same way.

Two call sites (XrefsTo, 2026-12-23) rerun it as part of the palette colour setups:
`0x452149` inside d2d_ui_colours_init (`FUN_00452130`, unnamed-frontier.md) at UI init
and `0x4547fc` inside d2d_loading_screen_end (`FUN_004547b0`) after an act palette swap
(loading-screen.md).

This oracle hooks the search — its own native coverage sits behind automap.md's colour
tables — answering with a chosen index per case, reseeds DAT_007befbb and checks the call
carries (0xf4, 0xc0, 0x4c), that the byte stores the answer's low byte, that EAX keeps the
full answer and that the registers and ESP survive.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x497270                        # three constant pushes; cache the answer's low byte
NAME = "stamina_gold_colour_index"
CALLEE = 0x4FB180                      # nearest-palette search (automap.md): r, g, b in
SEARCH_ARGS = (0xF4, 0xC0, 0x4C)       # the gold triple char-panel.md documents for the bar
DATA = 0x7BEFBB                        # DAT_007befbb: the cached gold index byte

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("6a4c68c000000068f4000000e8ff3e0600a2bbef7b00c3")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

MASK = 0xFFFFFFFF

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: the search is hooked to answer with the case's
    index, DAT_007befbb is reseeded per case and the body runs natively over it."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        self.answer = 0
        machine.hook(CALLEE, self.on_search, 3)

    def on_search(self, e):
        self.log.append(("nearest_palette", e.arg(0), e.arg(1), e.arg(2)))
        return self.answer

    def run(self, preset, data_seed):
        machine = self.machine
        machine.w32(DATA, data_seed)
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log), "data": machine.r32(DATA) & 0xFF,
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


# The fixed answers carry distinct low bytes and non-zero high halves, so a byte taken
# from the wrong half or a lost high half shows; the data seeds differ from each answer
# byte, so a missing store shows.
FIXED = ((0xBEEF_00CD, 0x11), (0x0000_0042, 0xCD), (0x5A5A_1234, 0x34),
         (0x0099_00AB, 0xAB))


def fixed_presets():
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": 0x3333_0003,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE, "ecx": 0xFEED_FACE,
             "edx": 0x0049_7270, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) for name in REGISTERS} for _ in range(6)]


def model(preset, answer, data_seed, mutation=None):
    """What the body should hand back from its twenty-three bytes and the case inputs
    alone: one search call on the gold triple, the answer's low byte at DAT_007befbb and
    the full answer in EAX."""
    log = (("nearest_palette", *SEARCH_ARGS),)

    if mutation == "helper_skipped":                       # as if the call did not happen
        log = ()
        eax = preset["eax"] & MASK
        data = data_seed & 0xFF
    else:
        eax = answer & MASK
        data = answer & 0xFF

    registers = {"eax": eax, "ebx": preset["ebx"] & MASK, "ecx": preset["ecx"] & MASK,
                 "edx": preset["edx"] & MASK,
                 "esi": preset["esi"] & MASK, "edi": preset["edi"] & MASK,
                 "ebp": preset["ebp"] & MASK}

    if mutation == "helper_twice":                         # as if the body ran a second time
        log = (log[0], log[0])
    elif mutation == "colour_arg_swapped_rg":              # as if r and g traded places
        log = (("nearest_palette", SEARCH_ARGS[1], SEARCH_ARGS[0], SEARCH_ARGS[2]),)
    elif mutation == "b_dropped":                          # as if the third push carried zero
        log = (("nearest_palette", SEARCH_ARGS[0], SEARCH_ARGS[1], 0),)
    elif mutation == "byte_not_stored":                    # as if DAT_007befbb kept its seed
        data = data_seed & 0xFF
    elif mutation == "stored_from_high_byte":              # as if the high half fed the store
        data = (answer >> 8) & 0xFF
    elif mutation == "stored_inverted":                    # as if the complement were stored
        data = (~answer) & 0xFF

    if mutation == "eax_lost":                             # as if EAX died on the way out
        registers["eax"] = 0
    elif mutation == "eax_is_byte_only":                   # as if only the low byte survived
        registers["eax"] = answer & 0xFF
    elif mutation == "registers_dropped":                  # as if the body cleared them
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_zeroed":
        registers["ebx"] = 0
    elif mutation == "esi_clobbered":                      # as if the answer landed there too
        registers["esi"] = answer & MASK
    elif mutation == "edi_clobbered":
        registers["edi"] = data_seed & 0xFF
    elif mutation == "ebp_not_restored":                   # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                    # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                   # as if the RET cleaned one word more
        esp += 4

    return {"log": log, "data": data, **registers, "esp": esp}


OBSERVABLES = ("log", "data") + REGISTERS + ("esp",)

MUTATIONS = ("helper_skipped", "helper_twice", "colour_arg_swapped_rg", "b_dropped",
             "byte_not_stored", "stored_from_high_byte", "stored_inverted", "eax_lost",
             "eax_is_byte_only", "registers_dropped", "ebx_zeroed", "esi_clobbered",
             "edi_clobbered", "ebp_not_restored", "esp_short_by_four", "esp_long_by_four")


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
    """Run the fixed cases with their answers then random ones and compare against the
    model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        if case_index < len(FIXED):
            answer, data_seed = FIXED[case_index]
        else:
            answer = rng.getrandbits(32) | (rng.getrandbits(8) << 24)
            data_seed = rng.getrandbits(32) & ~0xFF | rng.choice((answer & 0xFF, rng.getrandbits(8)))
        rig.answer = answer
        got = rig.run(preset, data_seed)
        want = model(preset, answer, data_seed, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} answer=0x{answer:08x} "
                    f"data_seed=0x{data_seed:08x} {key}: {difference}")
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
          f"one search on the gold triple, its low byte at DAT_007befbb", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()