# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040bcf0 (the annotated stack dump) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python annotated_stack_dump.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040bcf0

FUN_0040bcf0 (ECX the process handle, EDX the CONTEXT, stack the module list) writes the
annotated dump exceptions.md describes: the title, the Eip line, then one line per chunk
of the stack from Esp. A chunk takes min(left, 0x10) bytes, prints the address, the bytes
as `" %02X%02X%02X%02X"` groups, `((0x10 - used) * 9 >> 2) + 2` spaces of padding and the
bytes as text with a low-7-bits-below-0x20 byte shown as `.`. A chunk whose dword falls
inside a listed module stops right after that dword and carries a
`// 0x%08X - %s - %s+%04X` comment, or the `%s='%s'` form with FUN_004113e0's escaping
when the symbol is `` `string' `` at displacement 0; it counts three lines. An
IsBadReadPtr chunk copies `"<unreadable>"` and ends the dump, and so does 400 lines.
Two details the asm fixes: the dump reads the symbol name at +0x14 of the record it hands
SymGetSymFromAddr, and FUN_004113e0 tests its byte signed, so 0x80 and up escape like the
control bytes.

The oracle hooks the logger FUN_00410740 and the helpers the function calls through
(0x413a40, 0x413800, 0x4135d0, 0x6841e9, the assert triple and the cookie check) and
points `[0x75cff4]` (SymGetSymFromAddr) and `[0x6cc238]` (IsBadReadPtr) at stubs of its
own. The rest runs for real: FUN_0040bcb0, the two inline module searches, the ASCII
column and FUN_004113e0. The captured line list is diffed against a model of the same
rules; the mutants plant an off-by-one in the chunk bound, a wrong padding count, a
changed ASCII mask, a dropped mapped-hit stop, a lost or reshaped comment, a wrong line
step, a broken 400-line cap, a missed unreadable chunk and a wrong escape. Each is
caught at the default count and at --count 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40BCF0
LOG_PRINTF_TO = 0x410660
LOG = 0x410740
SPRINTF = 0x413A40
STRCAT = 0x413800
STRNCPY = 0x4135D0
STRICMP = 0x6841E9
ASSERT_LINE = 0x408090
ASSERT_LOG = 0x408A60
FATAL = 0x681E09
COOKIE = 0x681A48
SYM_FROM_ADDR = 0x75CFF4          # the process handle's dbghelp slot, filled at run time
BAD_READ = 0x6CC238               # the KERNEL32 import slot
NAME_FIELD = 0x14                 # where the dump reads the symbol name out of the record
STACK_LEFT = 0x1000
LINE_CAP = 0x190
CHUNK = 0x10
NODE_NAME = 0x104
NODE_BASE = 0x204
NODE_SIZE = 0x208
NODE_NEXT = 0x20C
EIP_FIELD = 0xB8
ESP_FIELD = 0xC4
FMT_EIP = 0x6CD938
FMT_ADDR = 0x6CD924
FMT_TEXT = 0x6CD90C
FMT_QUAD = 0x6CD910
FMT_COMMENT = 0x6CD890
FMT_COMMENT_TEXT = 0x6CD8C8
FMT_NULL = 0x6CEC98
STRING_SYMBOL = "`string'"
ESCAPE_SIZE = 0x50
CALL_LIMIT = 40_000_000


class CaseFailure(Exception):
    pass


class Aborted(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def byte_at(data, pos):
    """data[pos] as an unsigned byte, 0 past the end."""
    return data[pos] & 0xFF if 0 <= pos < len(data) else 0


def quad_of(data, pos, claim=None):
    """The four bytes at pos as hex text, zero-filled past the end."""
    if claim == "quad_little_endian":
        seq = [byte_at(data, pos + i) for i in range(3, -1, -1)]
    else:
        seq = [byte_at(data, pos + i) for i in range(4)]
    return " " + "".join("%02X" % b for b in seq)


def find_module(mods, value):
    """FUN_0040bcb0 and the two inline searches: base <= value < base + size, unsigned."""
    for base, size, name in mods:
        end = _u32(base + size)
        if _u32(value) >= base and _u32(value) < end:
            return (base, size, name)
    return None


def escape_text(machine, value, size, claim=None):
    """FUN_004113e0 with a null quote byte: a byte signed below 0x20 (so 0x80 and up too)
    becomes \\r, \\n, \\t or \\xHH."""
    budget = size if claim == "escape_size_full" else size - 1
    out = bytearray()
    pos = 0
    while budget > 0:
        c = byte_at(machine.read(value + pos, 1), 0)
        if c == 0:
            break
        pos += 1
        budget -= 1
        if 0x20 <= c < 0x80 or claim == "escape_unsigned_test":
            out.append(c)
            continue
        if claim != "escape_no_marker":
            out.append(0x5C)
        if budget == 0:
            break
        budget -= 1
        if c == 0x0D:
            out.append(0x72)
            continue
        if c == 0x0A:
            out.append(0x6E)
            continue
        if c == 0x09:
            out.append(0x74)
            continue
        if budget < 2:
            break
        out.append(0x78)
        high = (c >> 4) & 0xF
        low = c & 0xF
        out.append(high + (0x30 if high < 10 else (0x37 if claim != "escape_lower_hex" else 0x57)))
        out.append(low + (0x30 if low < 10 else (0x37 if claim != "escape_lower_hex" else 0x57)))
        budget -= 2
    return out.decode("latin-1")


def model(machine, cfg, claim=None):
    """The lines FUN_0040bcf0 must write, as (kind, ...) tuples."""
    mods = cfg["modules"]
    out = [("printf", ""), ("printf", "Annotated stack dump")]
    eip = machine.r32(cfg["ctx"] + 0xB4) if claim == "eip_from_ebp" else cfg["eip"]
    node = None if claim == "eip_module_unknown" else find_module(mods, eip)
    sym = cfg["symbols"].get(eip)
    out.append(("eip", eip, node[2] if node else "unknown",
                "unknown" if (sym is None or claim == "eip_symbol_unknown") else sym[0],
                0 if sym is None else sym[1]))
    lines = 0
    left = STACK_LEFT
    lp = cfg["start"]
    cap = LINE_CAP + 1 if claim == "line_cap_one_more" else LINE_CAP
    while True:
        if lines >= cap:
            break
        out.append(("addr", lp))
        room = min(left, CHUNK)
        if claim == "chunk_from_left":
            room = left
        elif claim == "chunk_minus_one":
            room = (room - 1) & ~3
        unreadable = claim != "unreadable_never" and any(lp < hi and lo < lp + room for lo, hi in cfg["bad"])
        if unreadable:
            out.append(("copy", "<unreadable>"))
            if claim == "unreadable_after_text":
                out.append(("text", ""))
            break
        used = 0
        hexed = ""
        mapped = False
        while used < room:
            value = machine.r32(lp + used)
            hexed += quad_of(machine.read(lp + used, 4), 0, claim)
            if find_module(mods, value):
                mapped = True
                if claim != "mapped_no_stop":
                    used += 4 if claim != "mapped_flag_late" else 0
                    break
            used += 4
        spaces = ((((CHUNK - used) * 9) & 0xFFFFFFFF) >> 2) if claim != "padding_no_shift" else ((CHUNK - used) * 9)
        if claim == "padding_minus_two":
            spaces += 1
        elif claim == "padding_from_chunk":
            spaces = (((CHUNK - 4) * 9) >> 2) + 2
        else:
            spaces += 2
        spaces = max(spaces, 0)
        text = ""
        for i in range(used):
            b = byte_at(machine.read(lp + i, 1), 0)
            low = b if claim == "ascii_high_bit" else b & 0x7F
            mark = 0x2E if low < (0x1F if claim == "ascii_mask_0x1f" else 0x20) else (low if claim == "ascii_no_mask" else b)
            text += chr(mark)
        out.append(("text", hexed + " " * spaces + text))
        if mapped and claim != "no_comment":
            value = machine.r32(lp + used - 4)
            hit = find_module(mods, value)
            if hit is None:
                raise Aborted(0x3A5)
            sym2 = cfg["symbols"].get(value)
            name = sym2[0] if sym2 else "unknown"
            disp = 0 if (sym2 is None or claim == "comment_disp_zero") else sym2[1]
            quoted = (sym2 is not None and name.lower() == STRING_SYMBOL and disp == 0
                      and claim != "string_symbol_ignored")
            if quoted:
                body = escape_text(machine, value, ESCAPE_SIZE, claim)
                out.append(("comment_text", value, node[2] if (claim == "comment_first_module" and node) else hit[2],
                            name, body))
            else:
                out.append(("comment", value, node[2] if (claim == "comment_first_module" and node) else hit[2],
                            name, disp))
            lines += 1 if claim == "line_step_one" else 3
        lines += 1
        if claim == "left_not_decremented":
            left = STACK_LEFT
        elif claim == "left_from_chunk":
            left -= room
        else:
            left -= used
        lp = _u32(lp + used)
        if left <= 0:
            break
    return out


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.lines = []
        self.symbols = {}
        self.bad = []

    def install(self):
        m = self.machine

        def on_printf(e):
            self.lines.append(("printf", m.cstr(e.arg(1))))
            return 0

        def on_log(e):
            fmt = e.arg(1) & 0xFFFFFFFF
            if fmt == FMT_EIP:
                self.lines.append(("eip", e.arg(2), m.cstr(e.arg(3)), m.cstr(e.arg(4)), e.arg(5)))
            elif fmt == FMT_ADDR:
                self.lines.append(("addr", e.arg(2)))
            elif fmt == FMT_TEXT:
                self.lines.append(("text", m.cstr(e.arg(2))))
            elif fmt == FMT_COMMENT:
                self.lines.append(("comment", e.arg(2), m.cstr(e.arg(3)), m.cstr(e.arg(4)), e.arg(5)))
            elif fmt == FMT_COMMENT_TEXT:
                self.lines.append(("comment_text", e.arg(2), m.cstr(e.arg(3)), m.cstr(e.arg(4)), m.cstr(e.arg(5))))
            else:
                raise CaseFailure(f"unexpected log format {fmt:08x}")
            return 0

        def on_sprintf(e):
            """0x413a40 is snprintf: destination, room, format."""
            fmt = e.arg(2) & 0xFFFFFFFF
            if fmt == FMT_QUAD:
                written = (" %02X%02X%02X%02X" % tuple(e.arg(3 + i) & 0xFF for i in range(4))).encode()
            elif fmt == FMT_NULL:
                written = b"<NULL>"
            else:
                raise CaseFailure(f"unexpected sprintf format {fmt:08x}")
            dst = e.arg(0)
            tail = len(m.cstr(dst))
            room = max(e.arg(1) - tail - 1, 0)
            written = written[:room]
            m.mu.mem_write(dst + tail, written + b"\0")
            return len(written)

        def on_strcat(e):
            dst = e.arg(0)
            m.mu.mem_write(dst + len(m.cstr(dst)), m.cstr(e.arg(1)).encode() + b"\0")
            return 0

        def on_strncpy(e):
            body = m.cstr(e.arg(1))[:max(e.arg(2) - 1, 0)]
            m.mu.mem_write(e.arg(0), body.encode() + b"\0")
            self.lines.append(("copy", body))
            return len(body)

        def on_stricmp(e):
            a = m.cstr(e.arg(0)).lower()
            b = m.cstr(e.arg(1)).lower()
            return 0 if a == b else (1 if a > b else -1)

        def on_sym(e):
            entry = self.symbols.get(e.arg(1) & 0xFFFFFFFF)
            m.w32(e.arg(2), 0 if entry is None else entry[1])
            if entry is None:
                return 0
            m.mu.mem_write(e.arg(3) + NAME_FIELD, entry[0].encode() + b"\0")
            return 1

        def on_bad(e):
            lo = e.arg(0) & 0xFFFFFFFF
            hi = _u32(lo + e.arg(1))
            return 1 if any(lo < hi2 and lo2 < hi for lo2, hi2 in self.bad) else 0

        def on_assert(e):
            self.lines.append(("assert", e.arg(0) & 0xFFFFFFFF))
            return 0

        m.hook(LOG_PRINTF_TO, on_printf, 0)
        m.hook(LOG, on_log, 0)
        m.hook(SPRINTF, on_sprintf, 0)
        m.hook(STRCAT, on_strcat, 3)
        m.hook(STRNCPY, on_strncpy, 3)
        m.hook(STRICMP, on_stricmp, 0)
        m.hook(ASSERT_LINE, on_assert, 0)
        m.hook(ASSERT_LOG, lambda e: 0, 0)
        m.hook(FATAL, lambda e: (_ for _ in ()).throw(Aborted(-1)), 1)
        m.hook(COOKIE, lambda e: 0, 0)

        slot = emu.STUB + 16 * (len(m.slots) + 1)
        m.slots[slot] = ("SymGetSymFromAddr", lambda e: (on_sym(e), 4))
        m.w32(SYM_FROM_ADDR, slot)
        slot = m.r32(BAD_READ)
        m.slots[slot] = ("IsBadReadPtr", lambda e: (on_bad(e), 2))


def make_case(machine, seed):
    """A module list over a heap block, that block's bytes, and the CONTEXT."""
    rng = random.Random(seed)
    pool = machine.alloc(0x800)
    mods = []
    for i in range(rng.randrange(1, 4)):
        base = _u32(pool + i * 0x100)
        size = rng.choice((0x40, 0x80, 0x100))
        mods.append((base, size, "mod%02d.dll" % i))
    if len(mods) > 1 and rng.random() < 0.3:
        mods[1] = (mods[0][0], mods[0][1], mods[1][2])         # an overlap: the head wins
    density = rng.choice((0.0, 0.15, 0.35, 0.6))
    data = bytearray(rng.randrange(256) for _ in range(STACK_LEFT + 0x40))
    symbols = {}
    for off in range(0, STACK_LEFT, 4):
        if rng.random() < density:
            base, size, _ = rng.choice(mods)
            value = _u32(base + rng.randrange(max(size - 0x60, 1)))
            data[off:off + 4] = value.to_bytes(4, "little")
            roll = rng.random()
            if roll < 0.25:
                length = rng.randrange(1, 60)
                text = bytes(rng.randrange(1, 256) for _ in range(length))
                machine.mu.mem_write(value, text + b"\0")
                symbols[value] = (rng.choice((STRING_SYMBOL, "Str'", "sym_a")), 0)
            elif roll < 0.55:
                symbols[value] = (STRING_SYMBOL, rng.randrange(1, 8))
            else:
                symbols[value] = ("sym_%04x" % rng.randrange(0x10000), rng.randrange(0x10000))
    block = machine.alloc(STACK_LEFT + 0x40)
    machine.mu.mem_write(block, bytes(data))
    ctx = machine.alloc(0x100)
    eip = _u32(rng.choice(mods)[0] + rng.randrange(0x40)) if rng.random() < 0.7 else rng.randrange(1 << 32)
    if rng.random() < 0.5:
        symbols[eip] = ("entry_%04x" % rng.randrange(0x10000), rng.randrange(0x10000))
    machine.w32(ctx + EIP_FIELD, eip)
    machine.w32(ctx + ESP_FIELD, block)
    bad = []
    if rng.random() < 0.35:
        cut = _u32(block + rng.randrange(4, STACK_LEFT - 0x40, 4))
        bad.append((cut, _u32(cut + 0x40)))
    return dict(modules=mods, start=block, ctx=ctx, eip=eip, symbols=symbols, bad=bad)


def build(machine, cfg):
    """The module list, chained the way FUN_0040bc50 leaves it."""
    head = 0
    tail = 0
    for base, size, name in cfg["modules"]:
        node = machine.alloc(0x210)
        machine.mu.mem_write(node + NODE_NAME, name.encode() + b"\0")
        machine.w32(node + NODE_BASE, base)
        machine.w32(node + NODE_SIZE, size)
        machine.w32(node + NODE_NEXT, 0)
        if tail:
            machine.w32(tail + NODE_NEXT, node)
        else:
            head = node
        tail = node
    return head


def verify(machine, rig, cfg, claim=None):
    rig.lines = []
    rig.symbols = cfg["symbols"]
    rig.bad = cfg["bad"]
    head = build(machine, cfg)
    try:
        want = model(machine, cfg, claim)
    except Aborted as stop:
        raise CaseFailure(f"the model aborted at line 0x{stop.args[0]:x}") from None
    try:
        machine.call(FUNC, head, ecx=0x1234, edx=cfg["ctx"], limit=CALL_LIMIT)
    except Aborted as stop:
        raise CaseFailure(f"the dump aborted at line 0x{stop.args[0]:x}") from None
    got = rig.lines
    if got != want:
        for i, (g, w) in enumerate(zip(got, want)):
            if g != w:
                raise CaseFailure(f"line {i}: got {g} want {w}")
        raise CaseFailure(f"{len(got)} lines want {len(want)}: first extra {got[len(want):][:2]}")


CLAIMS = (
    "chunk_minus_one",
    "chunk_from_left",
    "quad_little_endian",
    "padding_minus_two",
    "padding_no_shift",
    "padding_from_chunk",
    "ascii_mask_0x1f",
    "ascii_no_mask",
    "ascii_high_bit",
    "mapped_no_stop",
    "mapped_flag_late",
    "no_comment",
    "comment_first_module",
    "string_symbol_ignored",
    "comment_disp_zero",
    "line_step_one",
    "line_cap_one_more",
    "unreadable_never",
    "unreadable_after_text",
    "escape_no_marker",
    "escape_size_full",
    "escape_lower_hex",
    "escape_unsigned_test",
    "eip_module_unknown",
    "eip_symbol_unknown",
    "left_not_decremented",
    "eip_from_ebp",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0040bcf0 annotated_stack_dump")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0040bcf0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()