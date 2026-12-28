# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the missile packet builder FUN_0059fee0 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_packet_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059fee0

FUN_0059fee0 (`0x59fee0..0x5ffec`, two stack words and `ret 8`) takes a client
record in ECX, a value it only carries into the call below, a unit pointer at
`[esp]` and a flag at `[esp+4]`. When that unit is a missile it queues a
32-byte S->C record:

    0059fee8  mov esi,[ebp+8] / test esi,esi       ; a null unit answers here
    0059fef1  je  answer
    0059fef7  cmp dword [esi],3 / jne answer       ; the unit's type must be 3
    0059ff01  mov edx,esi / mov ecx,eax            ; fastcall: EDX the unit, and
                                                  ; that incoming EDX, which its
                                                  ; body never reads
    0059ff05  call 0x552fd0                        ; a null answer answers here
    0059ff14..0059ff19  the id at [esi+4], signed below zero out
    0059ff1f..0059ff2b  against [[0x744304]+0xb6c], the missiles count
                                                  ; (datatbls.md:49)
    0059ff31..0059ff3f  id * 0x1a4 + [[0x744304]+0xb64]; a row of zero out
    0059ff45..0059ff4e  the row's byte +4 ANDed with DAT_006ce27c; zero out
    0059ff54..0059ff6f  a 32-byte local at [EBP-0x20] zeroed, its first byte
                                                  ; then set to 0x73
    0059ff73  call 0x64a3e0 (ret 4)                ; the unit's id into +5 as a
                                                  ; word: [unit+4] for a type of
                                                  ; 3, else 0
    0059ff7e  call 0x45adf0 / 0059ff88 CALL 0x45ae20 ; thiscall on the unit: types
              ; 2, 4 and 5 answer [[unit+0x2c]+0xc] and [+0x10]; a missile (type
              ; 3) takes the other branch, where path_get_x / path_get_y
              ; (FUN_006488c0 / FUN_00648900, each `ret 4`) answer the
              ; zero-extended words at its path +2 / +6, into +7 and +0xb
    0059ff8d..0059ffab  with the flag set, FUN_00648a00/FUN_00648a10 (each `ret
              4`) on [unit+0x2c]: its words +0x10 and +0x12 zero-extended into
                                                  ; +0xf and +0x13
    0059ffaf  call 0x64a380 (ret 4)                ; the sign-extended word at
              ; [unit+0x14]+0x10 into +0x17
    0059ffb8..0059ffc1  the first byte of FUN_00552fd0's answer into +0x19 and
              ; its dword +0xc into +0x1a
    0059ffc4  call 0x64a210 (ret 4)                ; missile_get_c: the sign-
                                                  ; extended word at [unit+0x14]
                                                  ; +0xc into +0x1e as a byte
    0059ffd4  call 0x625480 (ret 0xc)              ; unit_stat_value(unit, 0x148,
              ; 0) into +0x1f as a byte
    0059ffe1  call 0x53da10                        ; scmd_copy_32(client in ECX,
                                                  ; &record): FUN_0053b280 (ret 8)
              ; queues those 32 bytes with that client in EDI

Only caller (`XrefsTo 0x59fee0`, re-checked 2026-12-23): `FUN_00571f90` at
0x5721c2, which pushes `FUN_006486c0(unit[+0x2c])` (that block's getter of
+0x7c) as the flag and the unit as the record, with a client in ECX.

## The oracle

A fake unit, its missile data block, the block at its +0x2c, the lookup answer
and the tables are planted per case: the type, the id, the missiles count at
`[0x744304]+0xb6c`, the row base at `+0xb64`, the rows' flags and the mask byte
at DAT_006ce27c. FUN_00552fd0, unit_stat_value (FUN_00625480) and the packet
queue (FUN_0053b280) are hooked as recorders; every other field comes out of
game.exe's own reads, so the 32 bytes are the original's. The model derives
the same gates and the same bytes from the planted numbers and diffs them,
calls in order included, against the run.

`--mutation-check` bends the model one defect at a time and requires each to
fail; the fixed cases go first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EDI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x59FEE0
STOCK = bytes.fromhex("558bec83ec205356")   # push ebp; mov ebp,esp; sub esp,0x20; push ebx/esi
assert len(STOCK) == 8, f"STOCK is {len(STOCK)} bytes"

TABLES_G = 0x744304            # the data-tables pointer (datatbls.md:49)
MISSILE_BASE = 0xB64           # its missiles rows
MISSILE_COUNT = 0xB6C          # how many of them
ROW_STRIDE = 0x1A4
MASK_G = 0x6CE27C              # DAT_006ce27c, the byte a row's +4 is ANDed with
ROW_FLAGS = 0x04               # that row flag, inside the row

LOOKUP = 0x552FD0              # FUN_00552fd0: fastcall, and its ECX never read
STAT_VALUE = 0x625480          # unit_stat_value(unit, stat id, layer): ret 0xc
QUEUE = 0x53B280               # FUN_0053b280, the S->C packet queue: ret 8
STAT_ID = 0x148
FAULT_EIP = 0x59FF4B             # the row flag read that faults on an unmapped row

UNIT_SIZE = 0x60
DATA_SIZE = 0x60
SUB_SIZE = 0x40
BLOCK_SIZE = 0x40
TABLES_SIZE = 0xB80
ROW_ENTRIES = 64              # rows of the fake missiles table a case plants
ROWS_MARGIN = 8               # rows planted below its base, for a negative id
ROW_SPAN = 512                # the widest span a case asks for
OPEN_ROW = 0x05               # a row flag that passes every mask used here
MASK_ALL = 0xFF
TAG_BYTE = 0x73                # the record's first byte
PACKET_SIZE = 0x20
CALL_LIMIT = 20_000

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def _signed(raw, width):
    """Bytes read as a signed value of `width` bytes."""
    assert len(raw) == width
    return int.from_bytes(raw, "little", signed=True)


def _s32(value):
    """A dword read as a signed value, which the id gates compare it against."""
    return _signed(struct.pack("<I", value & MASK32), 4)


def _s16(word):
    """A word read as a signed value."""
    return _signed(struct.pack("<H", word & 0xFFFF), 2)


FAULT = "fault"


def _readable(machine, address):
    """Whether a row's flag byte is at an address the original can read: with
    the zero-row gate dropped and a row of zero, it reaches address 4."""
    try:
        machine.mu.mem_read(address, 1)
    except UcError:
        return False
    return True


def _byte_at(machine, address):
    """One byte of memory at an address game.exe reaches."""
    return bytes(machine.mu.mem_read(address, 1))[0]


class World:
    """One emulator's hooks: the lookup, the stat getter and the packet queue."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.lookup_answer = 0
        self.stat_value = 0
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head "
                             f"bytes the oracle reads")
        machine.hook(LOOKUP, self._lookup, 0)
        machine.hook(STAT_VALUE, self._stat, 3)
        machine.hook(QUEUE, self._queue, 2)

    def _lookup(self, event):
        """FUN_00552fd0: the registers it is called with, and the answer given."""
        self.log.append(("lookup", event.mu.reg_read(UC_X86_REG_EDX),
                         event.mu.reg_read(UC_X86_REG_ECX)))
        return self.lookup_answer

    def _stat(self, event):
        """unit_stat_value: its three arguments and the value given."""
        self.log.append(("stat",) + tuple(event.arg(index) for index in range(3)))
        return self.stat_value

    def _queue(self, event):
        """FUN_0053b280: the client in EDI, the size and the bytes queued."""
        self.log.append(("send", event.mu.reg_read(UC_X86_REG_EDI), event.arg(1),
                         bytes(event.read(event.arg(0), PACKET_SIZE))))
        return 0


def plant(machine, case):
    """The fake blocks in memory: the tables and mask first, then the unit and
    what it points at."""
    machine.w32(TABLES_G, case["tables"])
    machine.mu.mem_write(MASK_G, bytes([case["mask"]]))
    machine.w32(case["tables"] + MISSILE_BASE, case["rows_base"] & MASK32)
    machine.w32(case["tables"] + MISSILE_COUNT, case["row_count"] & MASK32)
    for index in range(case["row_span"]):
        machine.mu.mem_write(case["rows"] + ROW_STRIDE * (index - ROWS_MARGIN) + ROW_FLAGS,
                             bytes([case["row_flags"][index]]))
    machine.w32(case["unit"], case["type"])
    machine.w32(case["unit"] + 0x04, case["unit_id"] & MASK32)
    machine.w32(case["unit"] + 0x14, case["data"])
    machine.w32(case["unit"] + 0x2C, case["sub"])
    machine.w32(case["data"] + 0xC, case["data_c"] & MASK32)
    machine.w32(case["data"] + 0x10, case["data_10"] & MASK32)
    machine.mu.mem_write(case["sub"] + 2, _dword16(case["path_x"]))
    machine.mu.mem_write(case["sub"] + 6, _dword16(case["path_y"]))
    machine.w32(case["sub"] + 0x10, case["path_10"] & MASK32)
    machine.w32(case["sub"] + 0x12, case["path_12"] & 0xFFFF)
    machine.mu.mem_write(case["answer_block"],
                         bytes([case["lookup_first"]] + [0] * (BLOCK_SIZE - 1)))
    machine.w32(case["answer_block"] + 0xC, case["lookup_word"] & MASK32)


def record(case, claim=None):
    """The 32 bytes game.exe's own reads put together from the planted numbers,
    with one defect of the model planted through `claim`."""
    out = bytearray(PACKET_SIZE)
    identity = case["unit_id"] & MASK32
    # path_12 is planted over the block's +0x12, so the dword at +0x10 that
    # FUN_00648a00 and FUN_00648a10 read holds both words.
    pair_word = case["path_10"] & 0xFFFF
    target_word = case["path_12"] & 0xFFFF

    out[0] = 0 if claim == "tag_missing" else TAG_BYTE
    low, high = ((identity >> 8) & 0xFF, (identity >> 16) & 0xFF) \
        if claim == "id_word_shifted" else (identity & 0xFF, (identity >> 8) & 0xFF)
    out[5], out[6] = low, high

    # A missile takes the path branch of both getters: the zero-extended
    # words at its path +2 and +6.
    position = [_dword32(word) for word in (_word(case["path_x"]), _word(case["path_y"]))]
    if claim == "position_fields_swapped":
        position.reverse()
    out[7:11], out[11:15] = position

    if case["flag"] and claim != "conditional_fields_skipped":
        words = [pair_word, target_word]
        if claim == "conditional_words_sign_extended":
            words = [_s16(word) & MASK32 for word in words]
        out[15:19], out[19:23] = [_dword32(word) for word in words]

    data_word = case["data_10"] if claim != "target_field_offset_wrong" else case["path_x"]
    out[23:25] = _dword16(data_word)

    lookup_fields = [case["lookup_first"], case["lookup_word"]]
    if claim == "lookup_fields_swapped":
        lookup_fields.reverse()
    out[25], out[26:30] = lookup_fields[0] & 0xFF, _dword32(lookup_fields[1])

    stat_source = case["data_10"] if claim == "stat_field_offset_wrong" else case["data_c"]
    out[30] = stat_source & 0xFF
    out[31] = case["stat"] & 0xFF
    return bytes(out)


def _word(value):
    """The zero-extended word a path getter or a missile field answers."""
    return value & 0xFFFF


def _dword16(value):
    """A word as the two bytes it is stored in."""
    return _word(value).to_bytes(2, "little")


def _dword32(value):
    """A value as the four bytes a dword store keeps."""
    return (value & MASK32).to_bytes(4, "little")


def expected(machine, case, claim=None):
    """The calls game.exe makes and the record it queues for one case, with
    `claim` bending one of the model's gates or fields. An empty log means a
    null unit; a log without a "send" row means the gates stopped it."""
    log = []
    if case["unit_null"]:
        return [], None
    if case["type"] != 3 and claim != "type_gate_dropped":
        return [], None
    log.append(("lookup", case["unit"], case["edx"]))
    signed = _s32(case["unit_id"] & MASK32)
    row = (case["unit_id"] * ROW_STRIDE + case["rows_base"]) & MASK32
    stops = ((not case["lookup"] and claim != "lookup_gate_dropped")
             or (signed < 0 and claim != "id_signed_gate_dropped")
             or (signed >= case["row_count"] and claim != "count_gate_dropped")
             or (not row and claim != "row_zero_gate_dropped"))
    if stops:
        return log, None
    address = (row + ROW_FLAGS) & MASK32
    if not _readable(machine, address):
        return log + [(FAULT, address)], None
    flag = _byte_at(machine, address)
    kept = bool(flag & case["mask"])
    if claim == "mask_gate_or":
        kept = bool(flag or case["mask"])
    elif claim == "mask_gate_dropped":
        kept = True
    if not kept:
        return log, None
    log.append(("stat", case["unit"], STAT_ID, 0))
    packed = record(case, claim)
    log.append(("send", case["client"], PACKET_SIZE, packed))
    return log, packed


def verify(machine, world, case, claim=None):
    """Run the builder and diff its calls and the queued record against the
    model."""
    plant(machine, case)
    world.lookup_answer = case["lookup"]
    world.stat_value = case["stat"]
    world.log.clear()
    # The model reads the planted row flag, so it runs before the call can
    # touch that byte.
    want_log, _ = expected(machine, case, claim)
    model_faults = bool(want_log) and want_log[-1][0] == FAULT
    faulted = False
    try:
        machine.call(FUNC, 0 if case["unit_null"] else case["unit"], case["flag"],
                     ecx=case["client"], edx=case["edx"], limit=CALL_LIMIT,
                     require_return=True)
    except RuntimeError as err:
        if not str(err).startswith(f"emu fault at {FAULT_EIP:08x}:"):
            raise CaseFailure(f"the run stopped before returning: {err}") from None
        faulted = True
    if model_faults != faulted:
        raise CaseFailure(f"the model{' reads an unmapped row' if model_faults else ' sees a send'} "
                          f"but the run {'faulted' if faulted else 'did not'}")
    want_log = [row for row in want_log if row[0] != FAULT]
    if world.log != want_log:
        raise CaseFailure(f"calls: got {world.log} want {want_log}")
    return case


def make(machine, seed, **overrides):
    """A case: the numbers game.exe reads and the blocks they are planted in.
    The rows span covers every id a case or its mutants can reach, so the flag
    byte is always one this model planted."""
    rng = random.Random(seed)
    case = {"seed": seed, "type": 3,
            "unit_id": rng.choice((0, 1, 7, 42, 63)),
            "flag": rng.choice((0, 1)),
            "edx": rng.choice((0, 0x1234, 0xDEADBEEF)),
            "unit_null": False,
            "data_c": rng.randrange(-0x8000, 0x8000),
            "data_10": rng.randrange(-0x8000, 0x8000),
            "path_x": rng.choice((-2, 0, 1, 0x7FF)),
            "path_y": rng.choice((-1, 0, 3, 0x7FFF)),
            "path_10": rng.choice((0, 5, 0xFFFF, 0x8000_0001)),
            "path_12": rng.choice((0, 3, 0xBEEF)),
            "rows_base": None, "row_count": rng.choice((0, 1, 8, ROW_ENTRIES)),
            "row_flags": tuple(rng.choice((0, 1, 4, 5, 0x80)) for _ in range(ROW_ENTRIES)),
            "mask": rng.choice((0xFF, 0x04, 0x80)),
            "lookup_first": rng.randrange(256),
            "lookup_word": rng.choice((0, 1, 0x1122_3344)),
            "stat": rng.choice((0, 1, 0x7F, 0xFF))}
    case.update(overrides)

    case["unit"] = machine.alloc(UNIT_SIZE)
    case["data"] = machine.alloc(DATA_SIZE)
    case["sub"] = machine.alloc(SUB_SIZE)
    case["client"] = machine.alloc(BLOCK_SIZE)
    case["tables"] = machine.alloc(TABLES_SIZE)
    case["answer_block"] = machine.alloc(BLOCK_SIZE)
    span = min(max(_s32(case["unit_id"]) + 1, ROW_ENTRIES), ROW_SPAN)
    block = machine.alloc(ROW_STRIDE * (span + ROWS_MARGIN))
    case["row_span"] = span + ROWS_MARGIN
    case["rows"] = block + ROW_STRIDE * ROWS_MARGIN
    flags = (case["row_flags"],) * case["row_span"] if isinstance(case["row_flags"], int) \
        else tuple(case["row_flags"])
    case["row_flags"] = flags[:case["row_span"]] + (0,) * max(0, case["row_span"] - len(flags))
    if case["rows_base"] is None:
        case["rows_base"] = case["rows"]
    case.setdefault("lookup", case["answer_block"])   # the answer a lookup gives
    return case


FIXED = (
    ("missile_send", {"flag": 1, "row_flags": OPEN_ROW}),
    ("flag_clear", {"flag": 0, "row_flags": OPEN_ROW}),
    ("null_unit", {"unit_null": True, "flag": 1, "row_flags": OPEN_ROW}),
    ("type_not_a_missile", {"type": 4, "flag": 1, "row_flags": OPEN_ROW}),
    ("id_negative", {"unit_id": -3, "flag": 1, "row_count": ROW_ENTRIES,
                     "row_flags": OPEN_ROW, "mask": MASK_ALL}),
    ("id_past_count", {"row_count": 2, "unit_id": 9, "flag": 1,
                       "row_flags": OPEN_ROW, "mask": MASK_ALL}),
    ("row_of_zero", {"rows_base": 0, "unit_id": 0, "flag": 1, "row_count": ROW_ENTRIES,
                     "row_flags": OPEN_ROW, "mask": MASK_ALL}),
    ("mask_clear", {"mask": 0, "flag": 1, "row_flags": OPEN_ROW}),
    ("lookup_null", {"lookup": 0, "unit_id": 3, "flag": 1, "row_count": ROW_ENTRIES,
                     "row_flags": OPEN_ROW, "mask": MASK_ALL}),
    ("id_at_count_minus_one", {"unit_id": ROW_ENTRIES - 1, "row_count": ROW_ENTRIES,
                               "flag": 1, "row_flags": OPEN_ROW, "mask": MASK_ALL}),
    ("id_past_the_rows", {"unit_id": 300, "row_count": ROW_SPAN, "flag": 1,
                          "row_flags": OPEN_ROW, "mask": MASK_ALL}),
    ("negative_words", {"data_c": -2, "data_10": -1, "path_x": -2, "path_y": -1,
                        "path_12": 0xBEEF, "flag": 1, "row_flags": OPEN_ROW}),
    ("conditional_words", {"flag": 1, "path_10": 0x8000, "path_12": 0xBEEF,
                           "row_flags": OPEN_ROW, "mask": MASK_ALL}),
)

CLAIMS = ("type_gate_dropped", "lookup_gate_dropped", "id_signed_gate_dropped",
          "count_gate_dropped", "row_zero_gate_dropped", "mask_gate_or",
          "mask_gate_dropped", "tag_missing", "id_word_shifted",
          "position_fields_swapped", "conditional_fields_skipped",
          "conditional_words_sign_extended", "target_field_offset_wrong",
          "lookup_fields_swapped", "stat_field_offset_wrong")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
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
    world = World(machine)

    fixed = []
    for index, (name, overrides) in enumerate(FIXED):
        case = make(machine, 502_960 + index * 83, **overrides)
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(machine, seed + made)
        if made % 4 == 0:
            case["lookup"] = 0
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} missile_packet_send")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(machine, step)
                    if (step // 3) % 2 == 0:
                        case["lookup"] = 0
                    label = f"seed {step}"
                baseline(machine, world, case, label)
                try:
                    verify(machine, world, case, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


def baseline(machine, world, case, label):
    """The model and the run agree before any defect is planted."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"baseline probe failed ({label}): {err}") from None


def run_case(machine, world, case):
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"case failed (seed {case['seed']}): {err}") from None


if __name__ == "__main__":
    main()