# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0041e250 (storm_sector_inflate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_sector_inflate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041e250

FUN_0041e250 (0x41e250..0x41e338, 230 bytes) is the SCOMP.CPP compressed-sector
unpacker core that storm_unpack_forward (0x41e340) calls: it inflates one
zlib-compressed sector into an output buffer and answers the produced size.

    __alloca_probe(0xb7e0)               # a 0xb7e0-byte stack pool, ESP = S below
    z_stream at [S], EBP - 0xb7e0:
      +0x00 next_in   = ECX                the compressed sector
      +0x04 avail_in  = a1                 its size
      +0x0c next_out  = a0                 the output buffer
      +0x10 avail_out = *ESI               read once from the in/out size word
      +0x20/.24       = FUN_0041e080/0xd0  the pool's zalloc/zfree (storm-file.md)
      +0x28           = S+0x38             opaque: a {next,size,base} record whose
                                           capacity is 0xb798 over the pool tail
    inflateInit_(&stream, "1.1.3"@0x6cff00, 0x38)   (RET 4: pops its own word)
      nonzero -> return it at once; no inflate, no inflateEnd
    inflate(&stream, Z_FINISH=4)          (LEA EDX,[EAX+4] over the init's zero EAX)
      result 1 (Z_STREAM_END): *ESI = stream.total_out (+0x14), then inflateEnd,
                                and its result is returned
      result 0 (Z_OK):         inflateEnd first, then -5 (Z_BUF_ERROR)
      other:                   inflateEnd first, then the raw result
    __security_check_cookie([EBP-4] ^ EBP against DAT_0x749de0); RET 8

The oracle runs the real code with three hooks: the zlib trio becomes scripted
stubs (init takes nstack 1 because it does RET 4; inflate and inflateEnd are
register calls, nstack 0), while the alloca probe at 0x6831b0 and the cookie
check at 0x681a48 run stock. On an end result the inflate stub writes its
payload bytes to next_out and stores their length in total_out, so the core's
write-back of *ESI is observable; each case checks the whole stream snapshot,
the final registers including ESP and EIP, and the output buffer. Each region
of a case has its own absolute address, so the model predicts each pointer.
Fixed cases cover a stream end, an end with a negative inflateEnd result, Z_OK,
a raw data error, an init failure that runs nothing else, a null output buffer
on an end result, and a zero capacity with a zero input size; each mutation is
caught by at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41E250
BASE = emu.STACK + emu.STACK_SIZE - 0x1000    # machine.call's argument area top
S = BASE - 0xB7F0                             # the alloca'd z_stream, an absolute address
INIT, INFLATE, END = 0x429A10, 0x429BB0, 0x42B170   # inflateInit_ / inflate / inflateEnd
VERSION_PTR = 0x6CFF00                        # "1.1.3", the string both cores pass
ZALLOC, ZFREE = 0x41E080, 0x41E0D0            # the pool's zalloc / zfree (storm-file.md)
COOKIE_DAT = 0x749DE0                         # __security_check_cookie compares against it
STREAM_SIZE = 0x38                            # inflateInit_'s third word
POOL_SIZE = 0xB798                            # the record's capacity at +0x3c
FRAME_SIZE = 0xB7E0                           # a planted wrong capacity, the frame size
NEXT_IN, AVAIL_IN, NEXT_OUT, AVAIL_OUT, TOTAL_OUT = 0x00, 0x04, 0x0C, 0x10, 0x14
ZALLOC_AT, ZFREE_AT = 0x20, 0x24              # the two function-pointer slots
OPAQUE_AT, RECORD_NEXT, RECORD_SIZE, RECORD_BASE = 0x28, 0x38, 0x3C, 0x40
POOL_DATA = RECORD_BASE + 4                   # the first pool byte, right past the record
SNAPSHOT = range(0x00, 0x50, 4)               # the stream, the record and one pool word
PLANT = 0xA5A5A5A5                            # filler planted over that region before each call
BUFFER_FILL = 0xC3                            # filler byte in the output buffer stand-in
OUT_LEN = 64                                  # bytes of the output buffer stand-in
Z_FINISH = 4                                  # LEA EDX,[EAX+4] over the init's zero EAX
MUT_MINUS5 = (-5) & 0xFFFFFFFF                # the core turns Z_OK into -5

MUTATIONS = (
    "write_back_dropped",           # an end result leaves *ESI at its old value
    "write_back_slot_wrong",        # the write-back reads total_in instead of total_out
    "end_result_ignored",           # an end result returns inflate's 1, not inflateEnd's
    "z_ok_maps_to_zero",            # Z_OK answers 0 instead of -5
    "error_maps_to_minus5",         # a raw data error also answers -5
    "init_failure_runs_pipeline",   # a failed init still inflates and ends
    "flush_arg_wrong",              # the inflate stub is called with flush 0
    "opaque_points_past_record",    # opaque is S+0x3c, past the record's size word
    "record_capacity_wrong",        # the record's capacity is the whole frame, 0xb7e0
    "zalloc_zfree_swapped",         # the stream stores zfree where zalloc belongs
)

# One absolute address block per case, inside the mapped heap and outside the
# bump allocator's reach: an in-pointer stand-in (nothing dereferences next_in),
# an output buffer stand-in and the capacity word at *ESI. A case's out_ptr is
# either its own stand-in or 0, so each pointer is predictable from the case.
IN_BLOCK = 0x21000000
OUT_BLOCK = 0x23000000                        # the stub's payload lands here
CAP_BLOCK = 0x24000000                        # the in/out size word


def out_stand_in(index):
    return OUT_BLOCK + index * 128


class Case:
    """One scripted run: pointers, sizes and what the zlib stubs answer."""

    def __init__(self, index, in_ptr, out_ptr, in_size, cap, init_result,
                 inflate_result, end_result, payload, cookie):
        self.index = index
        self.in_ptr = in_ptr
        self.out_ptr = out_ptr
        self.in_size = in_size
        self.cap = cap
        self.init_result = init_result
        self.inflate_result = inflate_result
        self.end_result = end_result
        self.payload = payload
        self.cookie = cookie

    @property
    def cap_addr(self):
        return CAP_BLOCK + self.index * 64

    @property
    def out_stand_in(self):
        return out_stand_in(self.index)


class Rig:
    """Runs one case against the real code with the zlib trio scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.script = None
        if machine.cstr(VERSION_PTR) != "1.1.3":
            raise SystemExit(f'{VERSION_PTR:#x} is not the version string "1.1.3"')
        machine.hook(INIT, self.on_init, 1)
        machine.hook(INFLATE, self.on_inflate, 0)
        machine.hook(END, self.on_end, 0)

    def on_init(self, current):
        stream = current.mu.reg_read(UC_X86_REG_ECX)
        version = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("inflate_init", current.arg(0), version, stream))
        return self.script.init_result

    def on_inflate(self, current):
        stream = current.mu.reg_read(UC_X86_REG_ECX)
        flush = current.mu.reg_read(UC_X86_REG_EDX)
        result = self.script.inflate_result
        self.events.append(("inflate", flush, stream))
        if result == 1:
            current.w32(stream + TOTAL_OUT, len(self.script.payload))
            if self.script.out_ptr:
                for offset, byte in enumerate(self.script.payload):
                    current.mu.mem_write(self.script.out_ptr + offset, bytes((byte,)))
        return result

    def on_end(self, current):
        stream = current.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("inflate_end", stream, current.r32(stream + TOTAL_OUT)))
        return self.script.end_result

    def run(self, case):
        machine = self.machine
        for offset in SNAPSHOT:
            machine.w32(S + offset, PLANT)
        machine.mu.mem_write(case.out_stand_in, bytes((BUFFER_FILL,)) * OUT_LEN)
        machine.w32(case.cap_addr, case.cap)
        self.script = case
        self.events = []
        machine.call(ADDR, case.out_ptr, case.in_size, ecx=case.in_ptr,
                     regs={"esi": case.cap_addr}, limit=200_000)
        names = ("EAX", "ECX", "EDX", "ESI", "EDI", "EBP", "EBX", "ESP", "EIP")
        registers = {name.lower(): machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                     for name in names}
        return {"events": list(self.events),
                "snapshot": [machine.r32(S + offset) for offset in SNAPSHOT],
                "write_back": machine.r32(case.cap_addr),
                "out_after": bytes(machine.mu.mem_read(case.out_stand_in, OUT_LEN)),
                "registers": registers}


def want_init_fields(case, mutation):
    """The z_stream and pool record as the prologue builds them."""
    values = {
        NEXT_IN: case.in_ptr,
        AVAIL_IN: case.in_size,
        NEXT_OUT: case.out_ptr,
        AVAIL_OUT: case.cap,
        OPAQUE_AT: S + RECORD_NEXT,
        ZALLOC_AT: ZALLOC,
        ZFREE_AT: ZFREE,
        RECORD_NEXT: S + POOL_DATA,
        RECORD_SIZE: POOL_SIZE,
        RECORD_BASE: S + POOL_DATA,
    }
    if mutation == "opaque_points_past_record":
        values[OPAQUE_AT] = S + RECORD_SIZE
    if mutation == "record_capacity_wrong":
        values[RECORD_SIZE] = FRAME_SIZE
    if mutation == "zalloc_zfree_swapped":
        values[ZALLOC_AT], values[ZFREE_AT] = ZFREE, ZALLOC
    return [values.get(offset, PLANT) for offset in SNAPSHOT]


def want_out_after(case, pipeline_ran):
    """The output buffer stand-in once the run finished."""
    if not pipeline_ran or case.out_ptr != case.out_stand_in or case.inflate_result != 1:
        return bytes((BUFFER_FILL,)) * OUT_LEN
    payload = case.payload[:OUT_LEN]
    return (payload + bytes((BUFFER_FILL,)) * OUT_LEN)[:OUT_LEN]


def model(case, mutation):
    """Everything the real code must answer, from the case's inputs alone."""
    fields = want_init_fields(case, mutation)
    events = [("inflate_init", STREAM_SIZE, VERSION_PTR, S)]
    registers = {"eax": None, "ecx": case.cookie, "edx": VERSION_PTR,
                 "esi": case.cap_addr, "edi": 0, "ebp": 0, "ebx": 0,
                 "esp": BASE, "eip": emu.RET_MAGIC}
    write_back = case.cap
    if case.init_result != 0 and mutation != "init_failure_runs_pipeline":
        registers["eax"] = case.init_result & 0xFFFFFFFF   # the init's own answer, nothing else ran
        return events, fields, write_back, want_out_after(case, False), registers
    result = case.inflate_result
    events.append(("inflate", 0 if mutation == "flush_arg_wrong" else Z_FINISH, S))
    if result == 1:
        # the end path: *ESI takes total_out, then inflateEnd's own result comes back
        events.append(("inflate_end", S, len(case.payload)))
        fields[TOTAL_OUT // 4] = len(case.payload)
        write_back = len(case.payload)
        if mutation == "write_back_dropped":
            write_back = case.cap
        elif mutation == "write_back_slot_wrong":
            write_back = PLANT                        # it would read total_in, which stays planted
        registers["eax"] = (1 if mutation == "end_result_ignored" else case.end_result) & 0xFFFFFFFF
    else:
        # inflateEnd runs first; Z_OK is turned into -5 and other results pass through
        events.append(("inflate_end", S, PLANT))
        if result == 0:
            registers["eax"] = (0 if mutation == "z_ok_maps_to_zero" else MUT_MINUS5) & 0xFFFFFFFF
        else:
            eax = result if mutation != "error_maps_to_minus5" else MUT_MINUS5
            registers["eax"] = eax & 0xFFFFFFFF
    registers["edx"] = Z_FINISH
    return events, fields, write_back, want_out_after(case, True), registers


def compare(number, case, got, want):
    """got comes from the real code, want from the model; the two must match."""
    if got["events"] != want[0]:
        raise SystemExit(f"case {number}: call log {got['events']}, want {want[0]}")
    for index, offset in enumerate(SNAPSHOT):
        if got["snapshot"][index] != want[1][index]:
            raise SystemExit(f"case {number}: stream word at S+{offset:#x} is "
                             f"{got['snapshot'][index]:#x}, want {want[1][index]:#x}")
    if got["write_back"] != want[2]:
        raise SystemExit(f"case {number}: *ESI is {got['write_back']:#x}, want {want[2]:#x}")
    if got["out_after"] != want[3]:
        raise SystemExit(f"case {number}: the output buffer differs "
                         f"(first byte {got['out_after'][0] if got['out_after'] else 0:#x})")
    for name, value in want[4].items():
        if got["registers"][name] != value:
            raise SystemExit(f"case {number}: final {name.upper()} is "
                             f"{got['registers'][name]:#x}, want {value:#x}")


def fixed_cases(cookie):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0, IN_BLOCK, out_stand_in(0), 9, 0x100, 0, 1, 0, b"abc", cookie),   # end: *ESI = total_out
        Case(1, IN_BLOCK + 32, out_stand_in(1), 5, 0x200, 0, 1, -6, b"xy", cookie),   # a negative end result
        Case(2, IN_BLOCK + 64, out_stand_in(2), 5, 0x200, 0, 0, 0, None, cookie),     # Z_OK: -5, *ESI stays
        Case(3, IN_BLOCK + 96, out_stand_in(3), 5, 0x200, 0, -3, 0, None, cookie),    # a raw error propagates
        Case(4, IN_BLOCK + 128, out_stand_in(4), 5, 0x200, -8, 1, 0, b"q", cookie),   # init failure runs nothing else
        Case(5, IN_BLOCK + 160, 0, 7, 0x50, 0, 1, 0, b"", cookie),                     # end with a null output buffer
        Case(6, IN_BLOCK + 192, out_stand_in(6), 0, 0, 0, 0, 0, None, cookie),         # zero capacity and size
    ]


def random_cases(rng, n, cookie):
    """Random pointers, sizes and stub answers; one case in five fails the init."""
    cases = []
    for index in range(7, 7 + n):
        in_ptr = 0 if rng.random() < 0.1 else IN_BLOCK + (index % 4_000) * 32
        out_ptr = 0 if rng.random() < 0.1 else out_stand_in(index)
        kind = rng.randrange(5)
        cap = rng.choice((0, rng.getrandbits(32)))
        if kind == 0:
            init_result, inflate_result, end_result = 0, 1, rng.choice((0, -6, 3))
            payload = bytes(rng.randrange(1, 8) for _ in range(rng.randrange(1, 5)))
        elif kind == 1:
            init_result, inflate_result, end_result, payload = 0, 0, rng.choice((0, -2)), None
        elif kind == 2:
            init_result, inflate_result, end_result = 0, rng.choice((-3, -2, -5)), rng.choice((0, -4))
            payload = None
        elif kind == 3:
            init_result = rng.choice((-1, -4, -502))
            init_result, inflate_result, end_result, payload = init_result, rng.getrandbits(32), 0, b""
        else:
            init_result, inflate_result, end_result = 0, rng.randrange(1, 1 << 24), rng.choice((0, 5))
            payload = bytes(rng.randrange(1, 8) for _ in range(rng.getrandbits(6)))
        cases.append(Case(index, in_ptr, out_ptr, rng.getrandbits(32), cap,
                          init_result & 0xFFFFFFFF, inflate_result & 0xFFFFFFFF,
                          end_result & 0xFFFFFFFF, payload, cookie))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    cookie = machine.r32(COOKIE_DAT)             # whatever the image holds there; it stays put
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases(cookie)
    cases = fixed + random_cases(rng, args.count - len(fixed), cookie)

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (storm_sector_inflate)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()