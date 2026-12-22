#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006610b0 (waypoint_record_copy_out) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python waypoint_record_copy_out.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006610b0

FUN_006610b0 copies one 16-byte waypoint record out to a caller buffer. Two
stack words (RET 0x8): the record at [EBP+8] and the destination at [EBP+0xc].
`Disasm 0x6610b0 0x661130` on 2026-12-22 gives the body:

    006610b6  MOVZX ECX,word ptr [EAX]        ; the record's 16-bit header
    006610b9  CMP CX,0x102 / JZ copy          ; a current header needs no work
    006610c0  TEST CX,CX / JZ normalize       ; a zero header is normalized
    006610c5  CMP CX,0x101 / JZ normalize     ; so is the pre-release one
    006610cc  PUSH 0x113 / CALL 0x00408090    ; the internal-error path, line 0x113
    006610d7  PUSH 0x6cc837 / CALL 0x00408a60
    006610e4  PUSH -0x1 / CALL 0x00681e09     ; exit(-1)
    006610eb  MOV word ptr [EAX],0x102        ; normalize
    006610f0  MOV EDX,[EAX] ... [ECX+0xc],EAX ; four dwords out, in order

act1-end.md:734 lists it among the waypoint bitfield helpers as "copy out", and
`XrefsTo 0x6610b0` on the same date finds two call sites: FUN_005693e0
(`d2s_waypoints_write`, player-frontier.md:157) at 0x569454, which copies the
three per-difficulty records out of player data +0x1c/+0x20/+0x24 into the save
block, and FUN_00584e30 (the waypoint operate, OBJECTS/ObjMode.cpp) at 0x584f00,
which copies one record into a stack local before sending it.

The header test is the same one FUN_00660fd0 runs before releasing a record
(waypoint_lifecycle.py checks that pair): 0x102 passes, 0 and 0x101 are
rewritten to 0x102, and any other value takes the internal-error path. The
diagnostic callees are unnamed in names.tsv and are cited by address here;
runtime-support.md documents FUN_00408090 as returning its caller's address.

One detail decides the rejected-header case: `MOV EAX,[EAX+0xc]` at 0x661103
reads through EAX, and the internal-error path leaves EAX holding the value
FUN_00681e09 answered rather than the record. Stock game.exe's exit does not
return, so that read never happens there; under a hook that answers, the copy
runs from the answer instead. The oracle pins that behaviour by hooking the exit
to a fixed value and checking the destination against it.

The oracle hooks the three diagnostic callees with the nstacks the call site's
cleanups imply (the first two 0 because ADD ESP clears them there, the last 1 so
the -1 is consumed), records their arguments, and checks the destination's 16
bytes, EAX, EIP and ESP against an independent model. Stock game.exe's exit does
not return, so the copy after it is an artifact of the hook; the model claims the
copy runs, which is what the hooked run shows. `--mutation-check` plants one
defect per run and requires each to be caught by a fixed case.
"""
import argparse
import hashlib
import os
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6610B0
HEADER_OK = 0x102                           # a current record header
HEADER_ALT = 0x101                          # the pre-release header, normalized
HEADER_ZERO = 0                             # an empty record, normalized
DIAG_LINE = 0x113                           # the line pushed for the internal error
REPORT_STRING = 0x6CC837                    # the empty string, then "Diablo 2.EXE"
ASSERT_RETURN = 0xCAFEBABE                  # what the FUN_00408090 hook hands back
FATAL_RETURN = 0x20000000                   # what the FUN_00681E09 hook hands back:
                                            # a mapped address, because the copy that
                                            # follows reads through EAX
FATAL_STATUS = (-1) & 0xFFFFFFFF
RECORD_BYTES = 16                           # the header word plus seven words
BLOCK_BYTES = 32                            # room for a too-wide copy to land
ENTRY = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks the diagnostic callees; records their arguments."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(0x408090, self.assert_address, 0)
        machine.hook(0x408A60, self.report, 0)
        machine.hook(0x681E09, self.fatal, 1)

    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return ASSERT_RETURN

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def fatal(self, machine):
        self.calls.append(("fatal", machine.arg(0)))
        return FATAL_RETURN


def pattern(size, base):
    """A block with no two-byte run that a wrong copy width could hide behind."""
    return bytes(((i * 13 + base + (i >> 4)) & 0x7F) | 0x80 for i in range(size))


def simulate(record, read_through, mutation=None):
    """Expected (destination bytes, call records, eax) for one record.

    `read_through` is what the memory at FATAL_RETURN holds: on the rejected
    header path the copy reads through the value the exit hook answered, so the
    block copied out comes from there rather than from the record.
    """
    header = int.from_bytes(record[0:2], "little")
    calls = []

    if header != HEADER_OK:
        if mutation != "diagnostic_never_runs" and header not in (HEADER_ZERO, HEADER_ALT):
            calls.append(("assert", DIAG_LINE))
            report_args = [REPORT_STRING, ASSERT_RETURN, DIAG_LINE]
            if mutation == "report_string_wrong":
                report_args[0] = 0
            if mutation == "diagnostic_line_wrong":
                report_args[2] = DIAG_LINE - 1
            calls.append(("report", *report_args))
            status = 0 if mutation == "fatal_status_wrong" else FATAL_STATUS
            calls.append(("fatal", status))

    body = bytearray(record)
    rejected = (mutation != "diagnostic_never_runs"
                and header != HEADER_OK and header not in (HEADER_ZERO, HEADER_ALT))
    if rejected:
        # the internal-error path leaves EAX at the exit hook's answer, so the
        # copy that follows reads through that value instead of the record
        body = bytearray(read_through)
    normalize = header != HEADER_OK
    if mutation == "zero_treated_as_valid":
        normalize = header != HEADER_ALT
    elif mutation == "alt_header_treated_as_valid":
        normalize = header != HEADER_ZERO
    if normalize:
        body[0:2] = HEADER_OK.to_bytes(2, "little")

    if mutation == "copy_width_short":
        out = bytearray(body[:12])
    elif mutation == "copy_width_long":
        # a fifth dword lands past the 16 bytes the claim covers
        out = bytearray(body) + bytearray(body[12:16])
    else:
        out = bytearray(body)

    if mutation == "dword_order_reversed":
        out = bytearray().join(out[i:i + 4] for i in range(12, -1, -4))

    return bytes(out), calls, int.from_bytes(out[12:16], "little")


def run_case(machine, rig, record, mutation=None):
    """One real call against the model; compares the block, EAX, EIP and ESP."""
    source = machine.alloc(BLOCK_BYTES)
    machine.mu.mem_write(source, pattern(BLOCK_BYTES, 0x11))
    machine.mu.mem_write(source, record + pattern(BLOCK_BYTES - len(record), 0x37))
    destination = machine.alloc(BLOCK_BYTES)
    machine.mu.mem_write(destination, pattern(BLOCK_BYTES, 0x5C))

    rig.calls.clear()
    read_through = machine.read(FATAL_RETURN, RECORD_BYTES)
    want_block, want_calls, want_eax = simulate(
        bytes(machine.read(source, RECORD_BYTES)), read_through, mutation)

    answer = machine.call(FUNC, source, destination, limit=10_000)

    diffs = []
    got_block = machine.read(destination, BLOCK_BYTES)
    if got_block[:RECORD_BYTES] != want_block:
        diffs.append(f"the block copied out is {got_block[:RECORD_BYTES].hex()} "
                     f"want {want_block.hex()}")
    tail = pattern(BLOCK_BYTES, 0x5C)[RECORD_BYTES:]
    if got_block[RECORD_BYTES:] != tail:
        diffs.append(f"bytes past the record were written: "
                     f"{got_block[RECORD_BYTES:].hex()} want {tail.hex()}")
    if answer != want_eax:
        diffs.append(f"EAX {answer:#x} want {want_eax:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("the RET 0x8 did not unwind to a real return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != ENTRY:
        diffs.append(f"ESP {esp:#x} want {ENTRY:#x}: the frame and the two stack words are gone")
    if rig.calls != want_calls:
        diffs.append(f"diagnostic calls {rig.calls} want {want_calls}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


MUTATIONS = [
    "diagnostic_never_runs",
    "diagnostic_line_wrong",
    "report_string_wrong",
    "fatal_status_wrong",
    "zero_treated_as_valid",
    "alt_header_treated_as_valid",
    "copy_width_short",
    "copy_width_long",
    "dword_order_reversed",
]


def fixed_cases():
    """A current header, both normalized ones and two rejected ones; each bend
    diverges on at least one of them."""
    return [
        (HEADER_OK.to_bytes(2, "little") + bytes(range(1, 15)), "current header"),
        (HEADER_ZERO.to_bytes(2, "little") + bytes(range(1, 15)), "zero header"),
        (HEADER_ALT.to_bytes(2, "little") + bytes(range(1, 15)), "pre-release header"),
        ((0x100).to_bytes(2, "little") + bytes(range(1, 15)), "one below the pair"),
        ((0x103).to_bytes(2, "little") + bytes(range(1, 15)), "one above the pair"),
        ((0xFFFF).to_bytes(2, "little") + bytes(range(1, 15)), "all ones"),
    ]


def random_case(rng):
    """A header of any shape over a random payload."""
    header = rng.choice([HEADER_OK, HEADER_ZERO, HEADER_ALT,
                         rng.getrandbits(16), rng.getrandbits(8)])
    payload = bytes(rng.randrange(1, 256) for _ in range(RECORD_BYTES - 2))
    return header.to_bytes(2, "little") + payload, "random"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=50)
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
    rig = Rig(machine)

    cases = list(fixed_cases())
    rng = __import__("random").Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for index, (record, tag) in enumerate(cases):
        try:
            run_case(machine, rig, record)
        except (CaseFailure, RuntimeError) as err:
            raise SystemExit(f"case {index} ({tag}): FAIL: {err}") from None
    print(f"clean run agrees on {len(cases)} cases for FUN_{FUNC:08x} "
          f"waypoint_record_copy_out")

    if not args.mutation_check:
        return
    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for index, (record, _tag) in enumerate(fixed_cases()):
            try:
                run_case(machine, rig, record, mutation=mutation)
            except (CaseFailure, RuntimeError):
                caught_at = index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant FUN_{FUNC:08x}.{mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")
    print(f"ok: {len(MUTATIONS)} mutants caught for FUN_{FUNC:08x} waypoint_record_copy_out")


if __name__ == "__main__":
    main()