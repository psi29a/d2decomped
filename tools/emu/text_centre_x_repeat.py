# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004953c0 (a second copy of the centring helper text_centre_x) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python text_centre_x_repeat.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004953c0

`FUN_004953c0` (0x4953c0..0x49540d) is a fastcall helper: ECX a string id, EDX the x it is centred on, no stack argument.
It returns `EDX - (text width >> 1)`:

    buffer[0xc8] := 0                                   ; rep stosd over ebp-0xc8, 200 bytes of zeros
    ptr = FUN_00524a30(ECX)                             ; the id resolved to a wide pointer, carried on in EDX
    wide_copy(buffer, ptr)                              ; FUN_005267e0: ECX destination, EDX source
    width = FUN_00501820(buffer)                        ; menu.md reads this one as the width
    eax = EDX - ((width + (width < 0 ? 1 : 0)) >> 1)     ; cdq / sub eax,edx rounds a negative width up

The three callees are stubbed: the resolver reads the game's string data, and what this item pins down is the register
roles plus the halving, which an MPQ-dependent run would not isolate. The instruction sequence matches `text_centre_x`
(`FUN_0049aaa0`, names.tsv) instruction by instruction; seven bytes differ, each a call displacement or the address-size prefix
of `rep stosd`.

```sh
cd tools/emu
.venv/bin/python text_centre_x_repeat.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4953C0

STRING_FOR_ID = 0x524A30         # resolves a string id to a wide pointer (indexed-message-copy.md)
WIDE_COPY = 0x5267E0             # ECX destination, EDX source; copies units up to and including the NUL (names.tsv)
TEXT_WIDTH = 0x501820            # measures the copy in ECX (menu.md: "FUN_00501820 (width)")

SAMPLE = "12345678"              # what the stand-in pointer holds, eight wide units then a NUL
UNITS = len(SAMPLE)


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.width = 24                  # what the stand-in measurement answers on the current case
        self.text = self.machine.alloc(UNITS * 2 + 8)
        self.copied = None
        self.trace = []
        self.machine.mu.mem_write(self.text, SAMPLE.encode("utf-16-le") + b"\x00\x00")
        self.machine.hook(STRING_FOR_ID, self.on_string_for_id, 0)
        self.machine.hook(WIDE_COPY, self.on_wide_copy, 0)
        self.machine.hook(TEXT_WIDTH, self.on_text_width, 0)

    def on_string_for_id(self, e):
        index = e.mu.reg_read(UC_X86_REG_ECX)
        self.trace.append(("resolve", index))
        return self.text                 # a wide pointer the copy and the measurement both read

    def on_wide_copy(self, e):
        source = e.mu.reg_read(UC_X86_REG_EDX)
        units = 0
        while units < UNITS + 2:
            unit = int.from_bytes(self.machine.read(source + units * 2, 2), "little")
            if unit == 0:
                break
            units += 1
        data = self.machine.read(source, (units + 1) * 2)
        destination = e.mu.reg_read(UC_X86_REG_ECX)
        self.machine.mu.mem_write(destination, bytes(data))
        self.copied = data[:UNITS * 2]
        self.trace.append(("copy", units))
        return 0

    def on_text_width(self, e):
        self.trace.append(("width",))
        return self.width & 0xFFFFFFFF

    def run(self, string_id, x):
        mu = self.machine.mu
        self.trace = []
        self.copied = None
        try:
            result = self.machine.call(FUNC, regs={"ECX": string_id, "EDX": x}, limit=400)
        except emu.UcError as err:
            raise CaseFailure(f"id {string_id} at x {x}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"id {string_id} at x {x}: did not return")
        return {"trace": tuple(self.trace), "copied": self.copied, "result": result & 0xFFFFFFFF}


def want(string_id, x, width_value, mutation=None):
    """The three calls in order and the centred x they add up to."""
    halved = (width_value >> 1) & 0xFFFFFFFF
    if mutation == "halve_rounded_up":
        halved = ((width_value + 1) >> 1) & 0xFFFFFFFF
    elif mutation == "no_halving":
        halved = width_value & 0xFFFFFFFF
    result = (x - halved) & 0xFFFFFFFF
    trace = [("resolve", string_id), ("copy", UNITS), ("width",)]
    if mutation == "measure_skipped":
        trace = trace[:2]
    return {"trace": tuple(trace), "copied": SAMPLE.encode("utf-16-le"), "result": result}


def check_case(rig, string_id, x, width_value, mutation=None):
    rig.width = width_value
    got = rig.run(string_id, x)
    expected = want(string_id, x, width_value, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"id {string_id} at x {x}, width {width_value}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=8)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    # Odd widths leave the halving's direction visible, a negative one shows the rounding cdq/sub adds.
    combos = [(0x1234, 400, 24), (0x1234, 401, 25), (0x2B3B, 700, -8), (0x2B3B, 99, 7)]
    cases = combos * max(1, args.count // len(combos))
    for string_id, x, width_value in cases:
        check_case(rig, string_id, x, width_value)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} text_centre_x_repeat")

    if args.mutation_check:
        mutants = [
            ("mutant rounds the halving up", "halve_rounded_up"),
            ("mutant subtracts the whole width", "no_halving"),
            ("mutant skips the measurement", "measure_skipped"),
        ]
        for label, mutation in mutants:
            try:
                check_case(rig, 0x1234, 400, 25, mutation=mutation)
            except CaseFailure as err:
                print(f"{label}: caught - {err}")
            else:
                raise SystemExit(f"{label} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()