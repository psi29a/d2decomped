# SPDX-License-Identifier: GPL-3.0-or-later
r"""perspective_project_point against game.exe (FUN_006b9860).

    cd tools/emu && .venv/bin/python perspective_project_point.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b9860

FUN_006b9860 (0x6b9860..0x6b990e, 174 bytes) is the corner projection helper
the blitters share: sprite_quad_cull_blit (0x6b67a9 et al), tile_shadow_perspective_blit
(0x6b843d et al) and wall_tile_perspective (0x6b8a2e et al) each push three stack
words - a depth word z, then two output pointers - with x in ECX and y in EDX,
and clean up via RET 0xc (trace: /tmp/t549_main.txt, XrefsTo the same day).

For one point it does, all in 32-bit wrap-around arithmetic:

- subtracts the projection origin pair [0x981740] / [0x981744];
- scales each axis by 24 then arithmetic-shifts >>16 into screen units;
- sums them (the diagonal distance along s), multiplies by 724, and forms the
  depth d = t*886 + (z*1228)<<9;
- indexes the 0x2000-entry scale table at 0x981748 - the "projected slopes"
  tile_shadow_perspective_blit.py documents - with ((d>>20) - 0x1000) & 0x1fff;
- writes to *out1 ((y-x)*scale*724)>>20 plus half of [0x7c9138], and to *out2
  (((z*1228*886 - t<<9)>>10*scale)>>20) minus 0x20 plus half of [0x7c913c]. The
  halves come from CDQ; SUB EAX,EDX; SAR EAX,1, so a negative odd global rounds
  toward zero before the halving (the same pair tile_shadow_perspective_blit.py
  fills as the view width/height globals).

## Oracle

The rig writes its own origin pair, the two half terms and a per-index scale
pattern over the table, then runs the real function over junk-filled output
buffers; the model replays the formula and compares both output words, the
untouched guard words around them, the kept EBX/ESI/EDI and ESP after return.
Six fixed cases: an off-origin corner with negative view globals, a plain screen
corner, both axes behind the origin, a depth that wraps the index low, a far
corner past a full turn and coordinates at the signed extremes. Eight planted
defects - `origin_not_subtracted`, `swaps_w_sign`, `drops_z`,
`index_bias_dropped`, `table_mask_narrowed`, `coord_shift_unsigned`,
`halve_plain` and `y_bias_positive` - diverge on a fixed case (the self-check
proves it), so each is caught at the default count and at `--count 1`. Random
cases re-roll coordinates, depth and the global pair.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B9860           # perspective_project_point: x in ECX, y in EDX, RET 0xc
ORIG_X_G = 0x981740       # projection origin x word
ORIG_Y_G = 0x981744       # projection origin y word
TAB = 0x981748            # 0x2000 dwords of projected slopes, indexed by depth
HALF_X_G = 0x7C9138       # the width global whose half lands in out1
HALF_Y_G = 0x7C913C       # the height global whose half lands in out2
OUT_LEN = 0x20            # junk-filled buffer; the two outputs land at +0 and +4
JUNK = 0xDEADF00D
LIMIT_INSTR = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED

M = 0xFFFFFFFF


def _signed(w):
    w &= M
    return w - (1 << 32) if w >> 31 else w


def _word(v):
    return v & M


def tab_fill(i):
    """The per-index scale pattern the rig writes and the model reads."""
    return _word(i * i * 2654435761 + i * 709 + 13)


class CaseFailure(Exception):
    pass


CLAIMS = ("origin_not_subtracted", "swaps_w_sign", "drops_z",
          "index_bias_dropped", "table_mask_narrowed", "coord_shift_unsigned",
          "halve_plain", "y_bias_positive")


def project(x, y, z, ox, oy, gx, gy, claim=None):
    """The model: returns (out1 word, out2 word) for one point."""
    if claim == "origin_not_subtracted":
        ax = _signed(x)
        ay = _signed(y)
    else:
        ax = _signed(_word(x - ox))
        ay = _signed(_word(y - oy))
    tx = _word(ax * 24)
    ty = _word(ay * 24)
    if claim == "coord_shift_unsigned":
        xa = tx >> 16
        ya = ty >> 16
    else:
        xa = _signed(tx) >> 16
        ya = _signed(ty) >> 16
    s_w = _word(xa + ya)
    t_w = _word(s_w * 724)
    zs = 0 if claim == "drops_z" else z
    zs_w = _word(_signed(zs) * 1228)
    d_w = _word(_word(t_w * 886) + _word(zs_w << 9))
    depth = _signed(d_w) >> 20
    biased = depth if claim == "index_bias_dropped" else depth - 0x1000
    mask = 0x0FFF if claim == "table_mask_narrowed" else 0x1FFF
    scale = tab_fill(_word(biased) & mask)
    w_w = _word((xa - ya) if claim == "swaps_w_sign" else (ya - xa))
    out1_part = _signed(_word(_word(w_w * scale) * 724)) >> 20
    def half(g):
        return (_signed(g) >> 1 if claim == "halve_plain"
                else _signed(_word(g + (1 if _signed(g) < 0 else 0))) >> 1)

    out1 = _word(out1_part + half(gx))
    v_w = _word(zs_w * 886 - _word(t_w << 9))
    out2_part = _signed(_word((_signed(v_w) >> 10) * scale)) >> 20
    bias = 0x20 if claim == "y_bias_positive" else -0x20
    out2 = _word(out2_part + half(gy) + bias)
    return (out1, out2)


def _self_check():
    """Every claim must diverge from the baseline formula on a fixed case."""
    caught = set()
    for _name, spec, _label in FIXED:
        base = project(**spec)
        for claim in CLAIMS:
            if project(claim=claim, **spec) != base:
                caught.add(claim)
    return caught


# Fixed scenarios (tuned so each defect diverges here): all coordinates and
# globals are words; the depth word z and the two half-term globals go negative
# or far so the index, the sign handling and the rounding terms all move.
FIXED = [
    ("off_origin_corner_negative_globals",
     dict(x=_word(10850), y=_word(-410 + 8000), z=-517, ox=0x2800, oy=8000,
          gx=_word(-5), gy=_word(-9)),
     "a corner past an off-origin pair with odd negative half globals"),
    ("plain_screen_corner",
     dict(x=546800, y=131200, z=256, ox=0, oy=0, gx=640, gy=480),
     "a plain corner with the zero origin and positive view globals"),
    ("both_axes_behind_the_origin",
     dict(x=_word(300000 - 900000), y=_word(300000 - 650000), z=-2048,
          ox=300000, oy=300000, gx=417, gy=643),
     "both axes behind the origin with a negative depth word"),
    ("depth_wraps_the_index_low",
     dict(x=_word(250000 + 41000), y=_word(250000 - 98000), z=-63,
          ox=250000, oy=250000, gx=_word(-7), gy=255),
     "a shallow corner whose depth wraps the biased index near zero"),
    ("far_corner_past_a_full_turn",
     dict(x=_word(900000 + 1370000), y=_word(900000 + 611000), z=98304,
          ox=900000, oy=900000, gx=1023, gy=-15),
     "a far corner whose depth passes the bias by a full table wrap"),
    ("coordinates_at_the_signed_extremes",
     dict(x=_word(-2147480000), y=_word(2147000000), z=_word(-2147483648),
          ox=_word(1000000000), oy=_word(-500000000), gx=3, gy=_word(-1)),
     "coordinates at the signed extremes with a negative full-range depth"),
]

_missing = [c for c in CLAIMS if c not in _self_check()]
if _missing:
    raise AssertionError(f"the fixed cases do not catch {_missing}")


def random_case(rng):
    def rword():
        return rng.randrange(0, 1 << 32)

    def rcoord():
        return rng.choice((rng.randrange(-0x400000, 0x400000),
                           rng.randrange(-0x8000000, 0x8000000), rword()))
    z = rng.choice((rng.randrange(-65536, 65536), rword()))
    return dict(x=rcoord(), y=rcoord(), z=z, ox=rcoord() & M,
                oy=rcoord() & M, gx=rword(), gy=rword())


def build(machine, spec):
    """Script one case: the globals for this point plus a junk-filled output buffer."""
    machine.w32(ORIG_X_G, _word(spec["ox"]))
    machine.w32(ORIG_Y_G, _word(spec["oy"]))
    machine.w32(HALF_X_G, _word(spec["gx"]))
    machine.w32(HALF_Y_G, _word(spec["gy"]))
    out = machine.alloc(OUT_LEN)
    for off in range(0, OUT_LEN, 4):
        machine.w32(out + off, JUNK)
    return out


def check(machine, spec, claim=None):
    out = build(machine, spec)
    want = project(claim=claim, **{k: v for k, v in spec.items()})
    machine.call(FUNC, _word(spec["z"]), out, out + 4,
                 ecx=_word(spec["x"]), edx=_word(spec["y"]), limit=LIMIT_INSTR,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    diffs = []
    got = [machine.r32(out), machine.r32(out + 4)]
    if got != list(want):
        diffs.append(f"outputs: got {[f'{v:#010x}' for v in got]}, model says "
                     f"{[f'{v:#010x}' for v in want]}")
    guards = [machine.r32(out + off) for off in range(8, OUT_LEN, 4)]
    if any(v != JUNK for v in guards):
        diffs.append(f"guard words: got {[f'{v:#010x}' for v in guards]}, all {JUNK:#010x}")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got "
                     f"{machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP)):
        after = machine.mu.reg_read(register) & M
        if after != keep:
            diffs.append(f"register kept value: got {after:#010x}, want {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(machine, spec, label, claim=None):
    try:
        check(machine, spec, claim=claim)
    except CaseFailure as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    machine.mu.mem_write(TAB, b"".join(
        tab_fill(i).to_bytes(4, "little") for i in range(0x2000)))

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = f"random x={spec['x']:#x} y={spec['y']:#x} z={spec['z']:#x}"
            failed = run_case(machine, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x} "
          f"perspective_project_point")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()