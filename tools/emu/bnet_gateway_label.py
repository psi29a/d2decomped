# SPDX-License-Identifier: GPL-3.0-or-later
"""The title's gateway-label writer of game.exe 1.14d, against a model from its
disassembly and probes.

Run: cd tools/emu && .venv/bin/python bnet_gateway_label.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00431af0

`FUN_00431af0` (0x431af0..0x431c26, no arguments, a void answer) writes the text
of the BATTLE.NET gateway button from the current gateway's name. Callers per
XrefsTo on 2026-12-15: d2d_title_rules_title_primary_bottoms (the title build,
both expansion variants, at 0x4336f3 and 0x433737) and FUN_00434600 (the gateway
list's handler, at 0x4346eb). The order the instructions show:

    00431af3  MOV EAX,[DAT_0077abf0] ; the Battle.net client interface
    00431af8  MOV ECX,[EAX + 0x98]   ; its gateway slot; CALL ECX answers an object
    00431b12  CALL FUN_005180a0      ; BNGatewayAccess::Name([obj + 0xc]) — the index
                                     ; is read from the object, stdcall RET 8
    00431b1f  CALL FUN_004135d0      ; the narrow name into [ebp-0x300], size word 0x100
    00431b44  CALL FUN_00526320      ; utf8_to_units: [ebp-0x300] -> units at [ebp-0x500]
    00431b5d  CALL FUN_00524a30      ; TBL string id 0x2b29 (its text is not traced)
    00431b6a  CALL FUN_005267e0      ; wide_copy: the label's units at [ebp-0x700]
    00431b8b  CALL FUN_00681ef0      ; clears [ebp-0x200] (STOSD.REP already did)
    00431baa  CALL FUN_005269d0      ; stack words size 0x100, dest [ebp-0x200],
                                     ; source the label, argument the wide name
    00431bb2..00431c06  over the result: each unit below 0x100 is replaced by
                                     ; word[2*unit + 0x730578], the loop's bound comes
                                     ; fresh from FUN_00526800 (wide_length) each round
    00431c1c  CALL FUN_005009d0      ; ECX [DAT_007795ac] the record, EDX 0xa, the mapped
                                     ; buffer and a zero on the stack

A disassembly detail worth keeping: the Name call pushes three words but cleans
two (RET 8), so the leading `PUSH 0x100` survives as the third argument of the
FUN_004135d0 copy — the hook's cleanup count for Name reproduces that exactly.

Two probes on 2026-12-15 fixed what reading left open: the table at 0x730578 is
the cp1252 uppercase table (a-z to A-Z plus the accented runs, unit 0 the only
entry mapping to zero and no entry reaching 0x100 or above), so the tail loop
uppercases in one pass and its length never shrinks; and FUN_00524a30's text for
id 0x2b29 is untraced, so this oracle scripts it.

The observables of a case are the full event list (each hooked callee with its
targets, stack arguments and frame offsets), the final mapped units handed to
FUN_005009d0 and the record pointer it receives. Every string helper is a
synthetic stub, not an equivalent: narrow bytes are widened one unit per byte
and the copy reads bytes, so this check covers call ordering and the uppercase
loop, not the real string conversion. FUN_00526800 (wide_length) runs for real.
Fixed cases walk the boundaries (empty name or label, a name longer than the
copy cap, a 0xFF byte, an accented-only string, the format size cap exactly met);
random cases draw short names and labels from ASCII, cp1252 letters and 0xFF.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EBP, UC_X86_REG_EDX

FUNC = 0x431AF0
NAME = "bnet_gateway_label"
IFACE_G = 0x77ABF0                  # DAT_0077abf0: the Battle.net client interface
IFACE_METHOD = 0x98                 # the slot holding the gateway object's getter
G_RECORD = 0x7795AC                 # DAT_007795ac: the gateway button's record pointer
TBL_ID = 0x2B29                     # the TBL string id behind the label text
CP_TABLE = 0x730578                 # cp1252 uppercase words, probed 2026-12-15
COPY_SIZE = 0x100                   # the stack word the Name call leaves behind
FRAME_SLOTS = {"copy": -0x300, "name_units": -0x500, "label_units": -0x700, "out": -0x200}
NAME_GET = 0x5180A0                 # BNGatewayAccess::Name(int), RET 8
STR_COPY = 0x4135D0                 # the narrow copy (dst, src, size)
UTF8_TO_UNITS = 0x526320            # utf8_to_units: ECX dst, EDX src, stack count
TBL_STRING = 0x524A30               # the TBL resolver: ECX an id, EAX a pointer
WIDE_COPY = 0x5267E0                # wide_copy: ECX dst (units), EDX src (narrow)
SCRATCH_CLEAR = 0x681EF0            # the clear of [ebp-0x200]
FORMAT = 0x5269D0                   # stack words size, dest, source, argument
SINK = 0x5009D0                      # record, kind, text and zero — FUN_00431af0 is void
MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "558beca1f0ab77008b889800000081ec000700005657ffd18b480c68000100005150e889650e00"
    "508d9500fdffff52e8ac1afeff33c0b9800000008dbd00fbfffff3ab68000100008d9500fdffff"
    "8d8d00fbffffe8d7470f0033c0b9800000008dbd00f9fffff3abb9292b0000e8ce2e0f008bd0"
    "8d8d00f9ffffe8714c0f0033c06800010000b9800000008dbd00feffff50f3ab8d8500feffff50"
    "e8600325008d8d00fbffff518d9500f9ffff528d8500feffff506800010000e8214e0f0083c41c"
    "8d8d00feffff33f6e8414c0f0085c07e45eb0b8da424000000008d6424000fb7847500feffff"
    "663d0001730d0fb7c80fb7044d78057300eb030fb7c06689847500feffff8d8d00feffff83c6"
    "01e8fc4b0f003bf07cc88b0dac9577006a008d9500feffff52ba0a000000e8afed0c005f5e"
    "8be55dc3")
# the tail loop runs wide_length natively each round, so a 0xFF-unit buffer is slow
CALL_LIMIT = 5_000_000


def read_nul(machine, addr):
    """Bytes up to the first NUL; every scripted buffer is NUL-terminated in place."""
    out = bytearray()
    for step in range(0x400 // 4):
        b = machine.mu.mem_read(addr + step, 1)[0]
        if b == 0:
            break
        out.append(b)
    return bytes(out)


def read_units(machine, addr):
    """u16 units up to the first zero unit; runs never leave their frame slot."""
    out = []
    for index in range(COPY_SIZE):
        value = struct.unpack("<H", machine.mu.mem_read(addr + 2 * index, 2))[0]
        if value == 0:
            break
        out.append(value)
    return out


def pack_units(units):
    """A unit run terminated by one zero unit, as wide strings sit in the frame."""
    return struct.pack("<%dH" % (len(units) + 1), *(units + [0]))


MUTATIONS = ("name_idx_zero", "tbl_id_is_next", "to_units_offsets_swapped",
             "format_args_swapped", "format_cap_doubled", "map_threshold_0xfe",
             "mapping_never_applied", "loop_skips_first_unit", "sink_second_word_is_one")

POOL = bytes(range(0x20, 0x7F)) + b"\xe1\xe9\xf4\xfe\xff"


def fixed_cases():
    """Twelve shapes: the copy cap, the format cap, empties, mapping characters."""
    return [
        {"name": b"East", "label": b"Battle.net:", "idx": 3},
        {"name": b"Z\xe9r\xf4", "label": b"Ladder", "idx": 0},
        {"name": b"\xffaB\x7b\xff", "label": b"cursed \xe1", "idx": -5},      # 0xFF + casefold
        {"name": b"x" * 400, "label": b"Long", "idx": 7},                     # copy cap
        {"name": b"", "label": b"Gateway", "idx": 1},
        {"name": b"Solo", "label": b"", "idx": 2},
        {"name": b"", "label": b"", "idx": 9},                                # empty result
        {"name": b"ZZ9-.!~", "label": b"UPPERCASE ONLY", "idx": 4},           # identity map
        {"name": b"\xe1\xe9\xee", "label": b"\xf2\xf4", "idx": 6},            # accented only
        {"name": b"n", "label": b"y" * 0xFE, "idx": 8},                        # format cap exact
        {"name": b"z" * 0xF9, "label": b"", "idx": 11},
        {"name": bytes(random.Random(47).choice(POOL) for _ in range(23)),
         "label": bytes(random.Random(48).choice(POOL) for _ in range(17)), "idx": 66},
    ]


def random_case(rng):
    """A short name and label from ASCII, cp1252 letters and 0xFF."""
    name = bytes(rng.choice(POOL) for _ in range(rng.randrange(0, 48)))
    label = bytes(rng.choice(POOL) for _ in range(rng.randrange(0, 48)))
    return {"name": name, "label": label, "idx": rng.randrange(-2, 512)}


def expected(case, ctx, mutation=None):
    """What the function should do for this case, from its inputs only."""
    name, label = case["name"], case["label"]
    idx = 0 if mutation == "name_idx_zero" else case["idx"]
    table = ctx["table"]
    events = [("name", ctx["obj"], idx & MASK)]

    # the narrow copy stops at the source NUL or at size - 1 bytes plus a NUL
    copied = name[:COPY_SIZE - 1]
    events.append(("str_copy", FRAME_SLOTS["copy"] & MASK, len(copied)))

    name_units = list(copied)
    dst_off, src_off = FRAME_SLOTS["name_units"], FRAME_SLOTS["copy"]
    if mutation == "to_units_offsets_swapped":
        dst_off, src_off = src_off, dst_off
    events.append(("to_units", dst_off & MASK, src_off & MASK, len(name_units)))

    tbl_id = TBL_ID + 1 if mutation == "tbl_id_is_next" else TBL_ID
    events.append(("tbl_string", tbl_id))

    label_units = list(label)
    events.append(("wide_copy", FRAME_SLOTS["label_units"] & MASK, len(label_units)))

    # the formatter concatenates source then argument, capped at size - 1 plus a NUL
    cap = COPY_SIZE * 2 - 2 if mutation == "format_cap_doubled" else COPY_SIZE - 1
    parts = (name_units, label_units) if mutation == "format_args_swapped" else (label_units, name_units)
    formatted = (parts[0] + parts[1])[:cap] + [0]
    events.append(("format", COPY_SIZE, FRAME_SLOTS["out"] & MASK,
                   FRAME_SLOTS["label_units"] & MASK, FRAME_SLOTS["name_units"] & MASK,
                   len(formatted)))

    # the tail uppercases every unit below the threshold; the length never shrinks,
    # so one pass over the fixed length models the per-round wide_length calls
    mapped = list(formatted)
    start = 1 if mutation == "loop_skips_first_unit" else 0
    for position in range(start, len(mapped)):
        unit = mapped[position]
        low = 0xFE if mutation == "map_threshold_0xfe" else 0xFF
        if mutation != "mapping_never_applied" and unit <= low:
            mapped[position] = table[unit]

    # the sink reads units up to the first zero, never past the terminator
    final = []
    for unit in mapped:
        if unit == 0:
            break
        final.append(unit)

    second_word = 1 if mutation == "sink_second_word_is_one" else 0
    events.append(("sink", ctx["record"], 0xA, FRAME_SLOTS["out"] & MASK,
                   second_word, tuple(final)))
    return events


class Rig:
    """One emulator; each case re-plants the interface, the object and both strings."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.table = struct.unpack("<256H", machine.read(CP_TABLE, 0x200))
        self.events, self.ebp = [], 0
        self.obj, self.record = machine.alloc(16), machine.alloc(16)
        self.name_buf = self.label_buf = 0
        stub = machine.alloc(16)
        iface = machine.alloc(0xA0)
        machine.w32(iface + IFACE_METHOD, stub)
        machine.w32(IFACE_G, iface)
        machine.hook(stub, lambda current: self.obj & MASK, 0)
        machine.hook(NAME_GET, self.on_name_get, 2)
        machine.hook(STR_COPY, self.on_str_copy, 0)
        machine.hook(UTF8_TO_UNITS, self.on_to_units, 1)
        machine.hook(TBL_STRING, self.on_tbl_string, 0)
        machine.hook(WIDE_COPY, self.on_wide_copy, 0)
        machine.hook(SCRATCH_CLEAR, self.on_scratch_clear, 3)
        machine.hook(FORMAT, self.on_format, 4)
        machine.hook(SINK, self.on_sink, 2)

    def on_name_get(self, current):
        """BNGatewayAccess::Name(this, idx): log the pair, answer the case's name."""
        self.ebp = current.mu.reg_read(UC_X86_REG_EBP)
        self.events.append(("name", current.arg(0) & MASK, current.arg(1) & MASK))
        return self.name_buf

    def on_str_copy(self, current):
        """FUN_004135d0(dst, src, size): the truncated narrow copy."""
        dst, source, size = current.arg(0), current.arg(1), current.arg(2)
        copied = read_nul(self.machine, source)[:size - 1]
        self.machine.mu.mem_write(dst, copied + b"\x00")
        self.events.append(("str_copy", (dst - self.ebp) & MASK, len(copied)))
        return 0

    def on_to_units(self, current):
        """utf8_to_units(ECX dst, EDX src, stack count): one unit per narrow byte."""
        destination = current.mu.reg_read(UC_X86_REG_ECX)
        source = current.mu.reg_read(UC_X86_REG_EDX)
        count = current.arg(0)
        units = list(read_nul(self.machine, source))[:count]
        self.machine.mu.mem_write(destination, pack_units(units))
        self.events.append(("to_units", (destination - self.ebp) & MASK,
                            (source - self.ebp) & MASK, len(units)))
        return 0

    def on_tbl_string(self, current):
        """FUN_00524a30(ECX an id): log it and answer the case's label text."""
        self.events.append(("tbl_string", current.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return self.label_buf

    def on_wide_copy(self, current):
        """FUN_005267e0(ECX units dst, EDX narrow src)."""
        destination = current.mu.reg_read(UC_X86_REG_ECX)
        source = current.mu.reg_read(UC_X86_REG_EDX)
        units = list(read_nul(self.machine, source))
        self.machine.mu.mem_write(destination, pack_units(units))
        self.events.append(("wide_copy", (destination - self.ebp) & MASK, len(units)))
        return 0

    def on_scratch_clear(self, current):
        """FUN_00681ef0(arg0 a buffer, arg1 a flag byte, arg2 a size): zero it."""
        target, _, size = (current.arg(i) for i in range(3))
        self.machine.mu.mem_write(target, b"\x00" * size)
        return 0

    def on_format(self, current):
        """FUN_005269d0(size, dest, source, argument): concatenate the two unit runs."""
        size, dest = current.arg(0), current.arg(1)
        source, argument = read_units(self.machine, current.arg(2)), read_units(self.machine, current.arg(3))
        formatted = (source + argument)[:size - 1] + [0]
        self.machine.mu.mem_write(dest, struct.pack("<%dH" % len(formatted), *formatted))
        self.events.append(("format", size, (dest - self.ebp) & MASK,
                            (current.arg(2) - self.ebp) & MASK, (current.arg(3) - self.ebp) & MASK,
                            len(formatted)))
        return 0

    def on_sink(self, current):
        """FUN_005009d0(ECX the record, EDX a kind, stack the text and a zero)."""
        units = read_units(self.machine, current.arg(0))
        self.events.append(("sink", current.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            current.mu.reg_read(UC_X86_REG_EDX) & MASK,
                            (current.arg(0) - self.ebp) & MASK, current.arg(1) & MASK, tuple(units)))
        return 0

    def run(self, case):
        self.events = []
        self.machine.mu.mem_write(self.obj + 8, struct.pack("<II", 1, case["idx"] & MASK))
        self.name_buf = self.machine.put(case["name"] + b"\x00")
        self.label_buf = self.machine.put(case["label"] + b"\x00")
        self.machine.w32(G_RECORD, self.record)
        self.machine.call(FUNC, limit=CALL_LIMIT)
        return {"events": list(self.events)}


def describe(got, want):
    """The first difference between two event lists."""
    if len(got) != len(want):
        return f"event count got={len(got)} want={len(want)}"
    for number, (left, right) in enumerate(zip(got, want, strict=True)):
        if left != right:
            return f"event {number}: got={left!r} want={right!r}"
    return None


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; report the first difference."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        ctx = {"obj": rig.obj, "record": rig.record, "table": rig.table}
        want = expected(case, ctx, mutation)
        difference = describe(got["events"], want)
        if difference:
            return f"case {number} FUN_{FUNC:08x}: {difference}"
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()