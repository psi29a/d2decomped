# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's hash-table destructor, FUN_00610aa0.

Run: cd tools/emu; .venv/bin/python -u stpl_hash_dtor.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00610aa0

The destructor `d2d_stpl_hash_delete` calls at 0x610d36 (the one call site
XrefsTo shows) and the one names.tsv's `stpl_hash_delete` row names. It takes
the object in ECX and ends on a bare RET, so it cleans no stack word. It opens
an SEH frame, stores the vtable 0x6e62dc at the object, drains the bucket
array at +4 and the second table helper at +0x54 with the stack word 0, runs
`stpl_list_dtor` (FUN_00610550) on +0x54, runs `stpl_table_teardown`
(FUN_0060fd90) on +0x2c and on +4, stores the vtable 0x6e6248 back and closes
the frame. h-strings.md reads 0x6e6248 as the base IgnoreList vtable, so the
destructor puts back the vtable the constructors of this cluster store.

    00610acb  MOV dword ptr [ESI],0x6e62dc    ; the vtable the helpers see
    00610ad4  PUSH 0x0                        ; the word FUN_0060eb70 cleans
    00610adf  CALL 0x0060eb70                 ; on this + 4
    00610ae7  PUSH 0x0                        ; the word FUN_0060ee60 cleans
    00610aeb  CALL 0x0060ee60                 ; on this + 0x54
    00610af6  CALL 0x00610550                 ; on this + 0x54, bare RET
    00610b02  CALL 0x0060fd90                 ; on this + 0x2c, bare RET
    00610b0d  CALL 0x0060fd90                 ; on this + 4, bare RET
    00610b12  MOV dword ptr [ESI],0x6e6248    ; the vtable the constructors store
    00610b29  RET                             ; cleans no stack word

Between the pushes the frame's first word, the -1 the prologue pushed, is
written 3 as a dword and then 2, 1 and 0 as bytes, one before each of the
calls after the first. Nothing in the function reads it back, and the four
helpers are hooked, so the rig reads it at each call and the events carry it.

The frame holds the state word, the handler 0x6ca3b9, the previous FS:[0],
the pushed ECX (rewritten with the object), EBX, ESI and EDI, and the cookie
at 0x749de0 XORed with EBP. FS:[0] is set to the frame during the body and
read back from it on the way out. The four pops of the epilogue read the last
four slots in the order ECX, EDI, ESI, EBX, so ECX leaves holding the cookie
word and the slot the prologue pushed ECX into stays behind. The rig hooks the
four helpers, seeds the object, the frame sentinels and the TEB word, and
reads the object, the two sentinel areas, the frame, FS:[0], ESP and the seven
registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x610aa0 0x610b2a`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_EDI)

import emu

FUNC = 0x610AA0                                # the destructor
NAME = "stpl_hash_dtor"
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec6aff68b9a36c00"   # PUSH EBP, the state word and the handler
                      "64a100000000")          # MOV EAX,FS:[0]
TAIL_AT = FUNC + 0x78
TAIL = bytes.fromhex("8b4df464890d00000000"   # close the frame
                     "595f5e5b8be55dc3")      # the pops, MOV ESP,EBP, POP EBP, RET
START_VTABLE = 0x6E62DC                       # the vtable the helpers see
END_VTABLE = 0x6E6248                         # the base vtable h-strings.md names
HANDLER = 0x6CA3B9                            # the SEH handler word
COOKIE_AT = 0x749DE0                          # the security cookie the frame XORs
COOKIE = 0xBB40E64E                           # the dword there in this image
DRAIN = 0x60EB70                              # stpl_bucket_drain, RET 4
DRAIN_B = 0x60EE60                            # the twin walker, RET 4
LIST_DTOR = 0x610550                          # stpl_list_dtor, bare RET
TEARDOWN = 0x60FD90                           # stpl_table_teardown, bare RET
HELPERS = ((DRAIN, "drain", 1, 0x5A5A5A5A), (DRAIN_B, "drain_b", 1, 0xA5A5A5A5),
           (LIST_DTOR, "list_dtor", 0, 0xC3C3C3C3), (TEARDOWN, "teardown", 0, 0x11111111))
LAST_ANSWER = 0x11111111                      # what the last teardown leaves in EAX
BUCKETS = 0x4                                 # the bucket array the first drain takes
TABLE = 0x2C                                  # the table the first teardown takes
LIST = 0x54                                   # the list the drain and the dtor take
CALL_2_RET = 0x610AF0                         # the word after the second CALL
CALL_5_RET = 0x610B12                         # the word after the last CALL
STATE = (-1, 3, 3, 2, 1, 0)                   # the frame word at each call
OBJ_SIZE = 0x70                               # the bytes the entry may touch
EDGE = 0x10                                   # the bytes read on either side
WINDOW = 0x2C                                 # the frame the entry builds
MASK = 0xFFFFFFFF
CALL_LIMIT = 5000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                       # the return word; the entry takes no word
ENTRY_EBP = ENTRY_ESP - 4                     # the PUSH EBP
ESP_AFTER_RET = ENTRY_ESP + 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class CaseFailure(Exception):
    pass


def dword(value):
    return struct.pack("<I", value & MASK)


def read_dword(data):
    """The first dword of a block, the way game.exe reads it."""
    return int.from_bytes(bytes(data[:4]), "little")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def incoming_of(seed):
    """The registers the entry sees; ECX carries the object."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "edx": 0x30000000 + seed, "esi": 0x40000000 + seed,
            "edi": 0x10000000 + seed, "ebp": 0x7FFE0000 + seed}


# the claim that drops the call, the name the rig records, the field, the stack
# word and the frame word the call sees
PLAN = (
    ("drain_not_made", "drain", BUCKETS, 0, STATE[1]),
    ("drain_b_not_made", "drain_b", LIST, 0, STATE[2]),
    ("list_dtor_not_made", "list_dtor", LIST, None, STATE[3]),
    ("teardown_table_not_made", "teardown", TABLE, None, STATE[4]),
    ("teardown_buckets_not_made", "teardown", BUCKETS, None, STATE[5]),
)
OFFSETS = {"drain": BUCKETS, "drain_b": LIST, "list_dtor": LIST,
           "teardown": (TABLE, BUCKETS)}
FIELDS = ("drain_offset_wrong", "drain_b_offset_wrong", "list_dtor_offset_wrong",
          "teardown_offset_wrong")


class Case:
    """One destruction: the object block, the incoming registers and the TEB."""

    def __init__(self, machine, seed=1):
        self.seed = seed
        self.object = machine.alloc(OBJ_SIZE + EDGE)
        self.block = pattern(OBJ_SIZE + EDGE, seed)
        self.incoming = incoming_of(seed)
        self.fs = 0x1BAD0000 + seed
        self.arm(machine)

    def arm(self, machine):
        """Put the object, the frame sentinels and the TEB word back."""
        machine.mu.mem_write(self.object, self.block)
        machine.mu.mem_write(ENTRY_ESP - WINDOW - EDGE, pattern(EDGE, self.seed + 1))
        above = bytearray(pattern(EDGE, self.seed + 2))
        above[0:4] = dword(emu.RET_MAGIC)
        machine.mu.mem_write(ENTRY_ESP, bytes(above))
        machine.mu.mem_write(emu.TEB, dword(self.fs))


def entry_stack():
    """The ESP machine.call starts FUN_00610aa0 at: a return word, no arguments."""
    return ENTRY_ESP


def slots_of(case, claim):
    """The eleven dwords the frame holds when the entry closes it."""
    slots = [(CALL_2_RET, "ret_second"), (CALL_5_RET, "ret_last"),
             ((COOKIE ^ ENTRY_EBP) & MASK, "cookie"),
             (case.incoming["edi"], "edi"), (case.incoming["esi"], "esi"),
             (case.incoming["ebx"], "ebx"), (case.object, "ecx"),
             (case.fs, "fs"), (HANDLER, "handler"), (STATE[5], "state"),
             (case.incoming["ebp"], "ebp")]
    if claim == "handler_word_lost":
        slots[8] = (0, "handler")
    if claim == "cookie_word_lost":
        slots[2] = (0, "cookie")
    if claim == "state_word_kept":
        slots[9] = (MASK, "state")
    if claim == "pushed_ecx_lost":
        slots[6] = (0, "ecx")
    if claim == "ret_words_swapped":
        slots[0], slots[1] = slots[1], slots[0]
    return slots


def model(case, claim=None):
    """What the run should record and leave, from the disassembly and the case."""
    head = START_VTABLE if claim != "start_vtable_not_written" \
        else read_dword(case.block)
    tail = {"end_vtable_not_written": read_dword(case.block),
            "end_vtable_is_start": START_VTABLE}.get(claim, END_VTABLE)
    plan = PLAN
    if claim == "calls_reordered":
        plan = (PLAN[0], PLAN[2], PLAN[1], PLAN[3], PLAN[4])
    events = []
    for step, (key, name, field, stack, state) in enumerate(plan):
        if claim == key:
            continue
        if claim == name + "_stack_is_one" and stack is not None:
            stack = 1
        if claim == name + "_stack_dropped" and stack is not None:
            stack = None
        if claim == name + "_stack_pushed" and stack is None:
            stack = 0
        if claim == name + "_arg_is_object":
            field = 0
        if step < len(FIELDS) and claim == FIELDS[step]:
            field = (field + 4) & MASK if field else 4
        if claim == "state_words_kept":
            state = MASK
        if claim == "state_words_shifted":
            state = STATE[max(0, step - 1)]
        events.append((name, (case.object + field) & MASK, stack, state, head))

    block = bytearray(case.block)
    block[0:4] = dword(tail)
    if claim == "object_written_past":
        block[OBJ_SIZE:OBJ_SIZE + 4] = dword(MASK)

    kept = dict(case.incoming)
    # the epilogue pops ECX from the cookie slot, so ECX leaves with the cookie
    kept["ecx"] = case.object if claim == "ecx_kept_as_object" \
        else (COOKIE ^ ENTRY_EBP) & MASK
    kept["eax"] = 0 if claim == "last_answer_lost" else LAST_ANSWER
    for name in ("ebx", "esi", "edi", "ebp"):
        if claim == name + "_not_kept":
            kept[name] = 0
    frame = b"".join(dword(value) for value, _ in slots_of(case, claim))
    fs = (ENTRY_EBP - 0xC) if claim == "fs_not_restored" else case.fs
    esp = ESP_AFTER_RET + 4 if claim == "esp_off_by_four" else ESP_AFTER_RET
    return events, bytes(block), frame, fs, kept, esp


CLAIMS = (
    "start_vtable_not_written",
    "end_vtable_not_written",
    "end_vtable_is_start",
    "drain_not_made",
    "drain_arg_is_object",
    "drain_offset_wrong",
    "drain_stack_is_one",
    "drain_b_not_made",
    "drain_b_arg_is_object",
    "drain_b_offset_wrong",
    "drain_b_stack_dropped",
    "list_dtor_not_made",
    "list_dtor_arg_is_object",
    "list_dtor_offset_wrong",
    "list_dtor_stack_pushed",
    "teardown_table_not_made",
    "teardown_buckets_not_made",
    "teardown_offset_wrong",
    "calls_reordered",
    "state_words_kept",
    "state_words_shifted",
    "state_word_kept",
    "handler_word_lost",
    "cookie_word_lost",
    "pushed_ecx_lost",
    "ret_words_swapped",
    "fs_not_restored",
    "last_answer_lost",
    "ecx_kept_as_object",
    "ebx_not_kept",
    "esi_not_kept",
    "edi_not_kept",
    "ebp_not_kept",
    "esp_off_by_four",
    "object_written_past",
)


class World:
    """The rig: the four helpers hooked, each call recorded with the frame word."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        for address, name, nstack, answer in HELPERS:
            machine.hook(address, lambda e, n=name, a=answer: self.on_call(e, n, a), nstack)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_call(self, machine, name, answer):
        """Record the object, the stack word, the frame word and the vtable."""
        ebp = machine.mu.reg_read(UC_X86_REG_EBP)
        stack = machine.arg(0) if name in ("drain", "drain_b") else None
        self.events.append((name, machine.mu.reg_read(UC_X86_REG_ECX), stack,
                            machine.r32(ebp - 4), machine.r32(self.case.object)))
        return answer


def show(events):
    """The recorded calls in hex, for a failure message."""
    return "[" + ", ".join(f"({name}, {ecx:#x}, {stack}, {state & MASK:#x}, {vtable:#x})"
                           for name, ecx, stack, state, vtable in events) + "]"


def verify(machine, world, case, claim=None):
    """One real destruction against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_block, want_frame, want_fs, want_regs, want_esp = model(case, claim)
    machine.call(FUNC, ecx=case.object, limit=CALL_LIMIT, regs=dict(case.incoming))
    mu = machine.mu
    diffs = []
    if world.events != want_events:
        diffs.append(f"the events were {show(world.events)}, the model wants {show(want_events)}")
    got_block = bytes(mu.mem_read(case.object, OBJ_SIZE + EDGE))
    if got_block != want_block:
        diffs.append(describe("object", got_block, want_block))
    got_frame = bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW))
    if got_frame != want_frame:
        diffs.append(describe("frame", got_frame, want_frame))
    got_below = bytes(mu.mem_read(ENTRY_ESP - WINDOW - EDGE, EDGE))
    if got_below != pattern(EDGE, case.seed + 1):
        diffs.append(describe("below", got_below, pattern(EDGE, case.seed + 1)))
    above = bytearray(pattern(EDGE, case.seed + 2))
    above[0:4] = dword(emu.RET_MAGIC)
    got_above = bytes(mu.mem_read(ENTRY_ESP, EDGE))
    if got_above != bytes(above):
        diffs.append(describe("above", got_above, bytes(above)))
    if mu.reg_read(UC_X86_REG_ESP) != want_esp:
        diffs.append(f"ESP left at {mu.reg_read(UC_X86_REG_ESP):#x}, "
                     f"the model wants {want_esp:#x}")
    left_fs = machine.r32(emu.TEB)
    if left_fs != want_fs:
        diffs.append(f"FS:[0] left at {left_fs:#x}, the model wants {want_fs:#x}")
    for name, register in zip(REGISTERS, (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                                          UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_EDI,
                                          UC_X86_REG_EBP), strict=True):
        if mu.reg_read(register) != want_regs[name]:
            diffs.append(f"{name.upper()} left at {mu.reg_read(register):#x}, "
                         f"the model wants {want_regs[name]:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def describe(key, got, want):
    """The first difference of two byte blocks."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return (f"{key} differs at +0x{index:x}: got={left!r} want={right!r}")
    return f"{key}: length got={len(got)} want={len(want)}"


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [Case(machine, seed) for seed in (1, 2, 3, 4, 5, 6, 7, 8)]


def random_cases(rng, machine, count):
    """Destructions with other incoming registers, TEB words and object blocks."""
    return [Case(machine, 100 + rng.randrange(4000)) for _ in range(count)]


def describe_case(case):
    """One line naming the case, for a failure message."""
    return (f"object {case.object:#x}, ecx in {case.incoming['ecx']:#x}, "
            f"ebp in {case.incoming['ebp']:#x}, fs {case.fs:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    for at, stock, what in ((STOCK_AT, STOCK, "head"), (TAIL_AT, TAIL, "tail")):
        if bytes(machine.read(at, len(stock))) != stock:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                             f"{what} bytes the oracle rebuilds")
    if machine.r32(COOKIE_AT) != COOKIE:
        raise SystemExit(f"0x{COOKIE_AT:08x} does not hold the cookie the oracle rebuilds")
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe_case(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()