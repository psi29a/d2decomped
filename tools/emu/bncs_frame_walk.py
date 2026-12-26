# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0051c760 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python bncs_frame_walk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051c760

`bncs_frame_walk` (0x51c760..0x51c7d7, 117 bytes, ECX a buffer, EDX its
length, plain RET): walks a BNCS receive buffer of 0xFF-prefixed frames and
dispatches each one:

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX/EBX/ESI/EDI
    MOV EBX,ECX                      ; the buffer start
    MOV [EBP-4],EDX                  ; the window length
    MOV ESI,EBX                      ; the scan cursor
  loop: CMP byte ptr [ESI],0xff      ; a frame starts with 0xFF...
        JZ record                    ; ...so stop the scan on it
        MOV EAX,ESI ; SUB EAX,EBX    ; consumed
      scan: CMP EAX,EDX ; JGE record ; ADD ESI,1 ; ADD EAX,1
            CMP byte ptr [ESI],0xff ; JNZ scan   ; re-sync on the next 0xFF
  record: MOVZX ECX,word ptr [ESI+2] ; the frame's total length (a word; this
                                      ; reads past the window when the scan
                                      ; stopped at its end - unused then)
        MOV EAX,EBX ; SUB EAX,ESI ; ADD EAX,EDX  ; remaining = length - consumed
        CMP EAX,4 ; JC skip          ; a frame needs its 4 header bytes...
        MOVZX EDI,CX ; CMP EAX,EDI ; JL skip     ; ...and to fit entirely
        MOV CL,byte ptr [ESI+1]      ; the packet id (bncs_packet_dispatch's fastcall CL)
        LEA EAX,[EDI-4] ; PUSH EAX   ; its payload length (a word minus 4, wrapping)
        LEA EDX,[ESI+4] ; CALL 0x521B00          ; bncs_packet_dispatch(id, data, len-4)
        MOV EDX,[EBP-4] ; ADD ESI,EDI            ; on to the next frame
        JMP loop
  skip: MOV EDI,EBX ; SUB EDI,ESI ; ADD EDI,EDX  ; remaining again
        PUSH EDI ; PUSH ESI ; PUSH EBX ; CALL 0x6829C0   ; memmove(buffer, cursor, remaining)
        MOV EAX,EDI                                ; the leftover count is the answer
        POP ... ; RET

So it answers how many bytes did not form a whole frame, and on a nonzero
answer moves those bytes (a truncated last frame's tail, or nothing when the
window ended exactly on a frame border) to the buffer's front - its only
caller, FUN_0051c7e0 at 0x51c925 (Ghidra XrefsTo), is the BNCS socket-read
loop: it reads into a 0x2000 stack buffer and keeps the answer as the next
round's offset. The frame format - 0xFF marker, id byte, total-length word,
payload - matches bncs_packet_dispatch's fastcall contract (bncs-packet-
dispatch.md). A frame whose length word is 0 never advances the cursor and
re-dispatches forever; that input class is documented, not tested.

The oracle hooks bncs_packet_dispatch at 0x521B00 (nstack 1: it logs the id
in ECX, the data pointer in EDX and the payload length from the stack, reads
up to 32 of those bytes and answers 0), and leaves the memmove as game.exe's
code. Each case writes its window into a 512-byte buffer pre-filled with the
case's fill byte (0xC3 unless overridden - one case fills 0x00 so a length
word straddling the window's end stays small), so reads past the window have
known content. The observables are the answer, the first length+8 buffer
bytes afterwards (the memmove's effect) and the dispatch log. Every mutant is
caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: initial_ff_check_dropped, resync_stop_dropped, limit_ge_vs_gt,
len_word_swapped, id_offset_wrong, payload_offset_wrong, no_advance,
tail_not_moved, answer_is_consumed, ff_marker_value_wrong, record_min_size_3.

`d2d` has no port of this yet (0 porté).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x51C760                   # bncs_frame_walk
DISPATCH = 0x521B00               # bncs_packet_dispatch, hooked here
FILLER = 0xC3                     # a buffer's default pre-fill byte
BUFFER_SIZE = 512
DATA_CAP = 32                     # how many dispatched bytes are logged
CALL_LIMIT = 20000

MUTATIONS = ("initial_ff_check_dropped", "resync_stop_dropped",
             "limit_ge_vs_gt", "len_word_swapped", "id_offset_wrong",
             "payload_offset_wrong", "no_advance", "tail_not_moved",
             "answer_is_consumed", "ff_marker_value_wrong",
             "record_min_size_3")

OBSERVABLES = ("answer", "buffer", "dispatches")


class Rig:
    """One emulator; each case writes its window into a pre-filled buffer,
    calls the walker once and logs what bncs_packet_dispatch was handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.dispatches = []
        self.buffer = 0
        m = self.machine
        m.hook(DISPATCH, self.on_dispatch, 1)

    def on_dispatch(self, c):
        packet_id = c.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        data_ptr = c.mu.reg_read(UC_X86_REG_EDX)
        length = c.arg(0)
        take = DATA_CAP if length >= DATA_CAP else max(length, 0)
        self.dispatches.append((packet_id, data_ptr - self.buffer,
                                length, bytes(c.mu.mem_read(data_ptr, take))))
        return 0

    def setup(self, case):
        m = self.machine
        self.dispatches = []
        self.buffer = m.alloc(BUFFER_SIZE)
        fill = case.get("fill", FILLER)
        m.mu.mem_write(self.buffer, bytes([fill]) * BUFFER_SIZE)
        window = case["bytes"][:case["length"]]
        m.mu.mem_write(self.buffer, window)
        return case["length"]                     # the window EDX names, even when
        #                                         it runs past case["bytes"] into fill

    def run(self, length):
        m = self.machine
        answer = m.call(FUNC, ecx=self.buffer, edx=length, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self, length):
        return {"answer": self.answer & 0xFFFFFFFF,
                "buffer": bytes(self.machine.read(self.buffer, length + 8)),
                "dispatches": list(self.dispatches)}


def frame(packet_id, payload, total=None):
    """One 0xFF-prefixed frame: marker, id byte, the total-length word."""
    length = len(payload) + 4 if total is None else total
    return bytes([0xFF, packet_id]) + length.to_bytes(2, "little") + payload


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    window = case["bytes"][:case["length"]]
    fill = case.get("fill", FILLER)

    def mem(offset):
        if 0 <= offset < len(window):
            return window[offset]
        return fill                           # reads past the window see the fill

    limit = case["length"]
    marker = 0xFE if mutation == "ff_marker_value_wrong" else 0xFF
    dispatches = []
    buffer_after = bytearray(window)
    buffer_after.extend([fill] * BUFFER_SIZE)  # the untouched pre-fill stays:
    #                                          memmove only overwrites `remaining`
    pos = 0
    while True:
        head_stop = mem(pos) == marker and mutation != "initial_ff_check_dropped"
        if not head_stop:                     # the scan for the next 0xFF
            consumed = pos
            while True:
                over = consumed > limit if mutation == "limit_ge_vs_gt" \
                    else consumed >= limit
                if over:
                    break
                pos += 1
                consumed += 1
                if mem(pos) == marker and mutation != "resync_stop_dropped":
                    break
        length_word = int.from_bytes(
            bytes([mem(pos + 3), mem(pos + 2)]) if mutation == "len_word_swapped"
            else [mem(pos + 2), mem(pos + 3)], "little")
        remaining = limit - pos
        minimum = 3 if mutation == "record_min_size_3" else 4
        if remaining < minimum or remaining < length_word:
            break                             # the skip path answers `remaining`
        packet_id = mem(pos) if mutation == "id_offset_wrong" else mem(pos + 1)
        data_at = pos + 3 if mutation == "payload_offset_wrong" else pos + 4
        payload_length = (length_word - 4) & 0xFFFFFFFF   # what dispatch is handed
        take = max(min(payload_length, DATA_CAP), 0)      # and reads that many bytes
        dispatches.append((packet_id, data_at, payload_length,
                           bytes(mem(data_at + index) for index in range(take))))
        last = pos
        pos += length_word if mutation != "no_advance" else 0
        if mutation == "no_advance" and pos == last:
            break                             # this mutant never advances
    if remaining < 0:                         # the limit_ge_vs_gt overrun; its
        remaining &= 0xFFFFFFFF               # memmove would fault - answered as is
    elif mutation != "tail_not_moved" and remaining > 0:
        for index in range(remaining):        # memmove(buffer, cursor, remaining)
            buffer_after[index] = mem(pos + index)
    if mutation == "answer_is_consumed":
        return {"answer": pos & 0xFFFFFFFF,
                "buffer": bytes(buffer_after[:limit + 8]),
                "dispatches": dispatches}
    return {"answer": remaining & 0xFFFFFFFF,
            "buffer": bytes(buffer_after[:limit + 8]),
            "dispatches": dispatches}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = []
    cases.append({"bytes": frame(0x12, b"abcd"), "length": 8})           # exact fit
    cases.append({"bytes": frame(0x34, b"wxyz") + frame(0x56, b"pqrs"),
                  "length": 16})                                         # two frames
    cases.append({"bytes": bytes([0x00, 0x11]) + frame(0x78, b"qrst"),
                  "length": 14})                        # garbage before a frame,
    #                                                       window past its bytes
    partial = bytes([0x00]) + frame(0x9A, b"uvwx")      # a truncated last frame:
    cases.append({"bytes": partial[:7], "length": 7})   # leftover moved to the front
    cases.append({"bytes": frame(0xBC, b"", total=2), "length": 10})     # word < 4:
    #                                                          wraps, never advances
    cases.append({"bytes": bytes([FILLER]) * 4, "length": 4})            # no frame
    three = bytes([0x00, 0x00, 0xFF, 0x41, 0x02])                        # a marker at
    cases.append({"bytes": three, "length": 5, "fill": 0x00})            # limit-3 with
    #                                                          the zero fill: its length
    #                                                          word straddles the window
    #                                                          end and reads as 2, so the
    #                                                          min-size-3 mutant dispatches
    #                                                          what the real walk skips
    return cases


def random_case(rng):
    """A random window of frames, garbage and truncation."""
    out = bytearray()
    for _ in range(rng.randrange(0, 4)):
        if rng.random() < 0.3:
            out += bytes(rng.randrange(1, 0xFF) for _ in range(rng.randrange(1, 4)))
        else:
            payload = bytes(rng.randrange(0x30, 0x7F)
                            for _ in range(rng.randrange(0, 8)))
            total = len(payload) + 4
            if rng.random() < 0.2:               # total never 0: that re-dispatches
                total = rng.choice((1, 2, 3,     # forever (documented, untested)
                                    len(payload) + 4 + rng.randrange(1, 4)))
            out += frame(rng.randrange(0, 0x5E), payload, total=total)
    length = len(out)
    if out and rng.random() < 0.5:
        length -= rng.randrange(0, min(5, len(out)) + 1)     # truncate the window
    return {"bytes": bytes(out), "length": max(length, 0)}


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            length = rig.setup(case)
            answer = rig.run(length)
            rig.answer = answer
            got = rig.observe(length)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} bncs_frame_walk")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()