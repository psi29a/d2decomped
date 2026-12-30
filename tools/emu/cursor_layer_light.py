# SPDX-License-Identifier: GPL-3.0-or-later
"""The light and draw mode of each layer of a unit under the cursor (FUN_00470ec0) vs rules::CursorLight.

    D2_MPQ_DIR=/path/to/mpqs .venv/bin/python cursor_layer_light.py [--mutation-check] [--exe /path/to/game.exe]

# gaps-runs: FUN_00470ec0

FUN_00470ec0 (ECX x, EAX y, ESI the unit; stack: light, the flash flag, the overlays flag) runs for real over a
three-layer COF: its record reads (FUN_004db050 the transparent byte, FUN_004db140 the effect) are real; the
cursor test (FUN_00464370), the layer's effect (FUN_004db360), the cel lookups and the cel draw FUN_004f6480 are
hooked. Every hovered / light / see-through combination is compared.
"""
import argparse
import hashlib
import itertools
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00470EC0
LIMIT = 200000
LIGHTS = (0, 10, 31, 32, 33, 40, 63, 100, 127, 128, 200, 255)
# A layer: (the effect FUN_004db360 gives or None, its COF record is transparent).
LAYERS = ((None, False), (1, False), (None, True), (2, True))
COF_EFFECT = 3


class Rig:
    """game.exe with a made-up unit, COF and hooks."""

    def __init__(self, exe):
        """Lay out the unit and hook every callee but the two COF record reads."""
        self.e = emu.Emu(str(exe))
        e = self.e
        self.unit, self.cof, self.order, self.holder, self.node, self.record = (e.alloc(0x200) for _ in range(6))
        e.w32(self.holder + 0x14, self.cof)
        e.w32(self.node + 8, self.holder)                      # the node of mode 0 (FUN_00621190's)
        e.w32(self.record + 0x28, self.node)
        self.layers, self.hovered, self.drawn = (), False, []
        for address, nstack, value in (
                (0x621190, 1, 0), (0x645270, 6, 0), (0x45AFC0, 0, 0), (0x45AFD0, 0, 0), (0x4F51D0, 0, 0),
                (0x45AE90, 0, 0), (0x4F5170, 0, 0), (0x4709A0, 3, 1), (0x621810, 3, 0), (0x64F380, 5, 0),
                (0x46E5A0, 1, 1), (0x46FA80, 1, 1), (0x463E10, 0, self.record), (0x4DB040, 0, self.cof),
                (0x477530, 0, 0), (0x620100, 1, 0), (0x4DB2E0, 7, 0), (0x4DB110, 1, self.order),
                (0x63A790, 1, 0), (0x4DBB50, 6, 1), (0x463DD0, 0, 0)):
            e.hook(address, lambda _, value=value: value, nstack)
        e.hook(0x464370, lambda _: int(self.hovered), 0)
        e.hook(0x4DB570, lambda current: current.arg(0), 1)
        e.hook(0x4DB360, self._effect, 2)
        e.hook(0x4F6480, self._draw, 6)

    def _effect(self, current):
        """The layer (EDX) has its effect or none."""
        effect = self.layers[current.mu.reg_read(emu.UC_X86_REG_EDX)][0]
        if effect is None:
            return 0
        current.w32(current.arg(0), effect)
        return 1

    def _draw(self, current):
        """Record a cel's (light, draw mode)."""
        self.drawn.append((current.arg(3) & 0xFF, current.arg(4)))
        return 0

    def run(self, layers, hovered, light):
        """game.exe's (light, mode) for each layer."""
        e = self.e
        self.layers, self.hovered, self.drawn = layers, hovered, []
        cof = bytearray(0x1C + 9 * len(layers))
        cof[0] = len(layers)
        for index, (_, transparent) in enumerate(layers):
            cof[0x1C + 9 * index:0x1C + 9 * index + 5] = bytes((index, 0, 0, transparent, COF_EFFECT))
        e.mu.mem_write(self.cof, bytes(cof))
        e.mu.mem_write(self.order, bytes(range(len(layers))))
        e.call(FUNC, light, 0, 0, ecx=0, regs={"eax": 0, "esi": self.unit}, limit=LIMIT, require_return=True)
        return self.drawn


def model(layers, hovered, light, mutation):
    """rules::CursorLight and the draw mode beside it."""
    out = []
    for effect, transparent in layers:
        faded = effect is not None
        bright = hovered and not faded and (not transparent or mutation == "bright-transparent")
        level = light
        if bright or (mutation == "bright-faded" and hovered):
            level = min(max(light * 2, 0x40), 0xFF)
            if mutation != "no-carry":
                light = level
        mode = effect if faded else COF_EFFECT if transparent else 7 if bright else 5
        out.append((level, mode))
    return out


def main():
    """Compare game.exe with the model; with --mutation-check, every mutant must differ."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    rig = Rig(exe)
    cases = [(layers, hovered, light) for layers in itertools.product(LAYERS, repeat=3)
             for hovered in (False, True) for light in LIGHTS]
    game = [rig.run(*case) for case in cases]
    wrong = [case for case, got in zip(cases, game) if got != model(*case, None)]
    print(f"{len(cases)} cursor layer lights, {len(wrong)} wrong")
    if wrong:
        raise SystemExit(f"first wrong: {wrong[0]} game {rig.run(*wrong[0])}")
    if args.mutation_check:
        mutants = ("no-carry", "bright-transparent", "bright-faded")
        for mutation in mutants:
            if all(got == model(*case, mutation) for case, got in zip(cases, game)):
                raise SystemExit(f"mutant {mutation} not caught")
        print(f"{len(mutants)} mutants caught")


if __name__ == "__main__":
    main()
