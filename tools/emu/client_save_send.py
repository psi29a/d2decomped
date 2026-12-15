# SPDX-License-Identifier: GPL-3.0-or-later
"""The save sender of game.exe 1.14d's net family, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python client_save_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052e110

`FUN_0052e110` (0x52e110..0x52e256, 327 bytes, final RET 4 at 0x52e254; ESI a client live-in and one stack
argument that only the drop path consumes, `RET 4`) flushes the buffered game-state
save in opcode-0xb3 chunks. net-join.md's Send section describes it as "one chunk
per six calls". XrefsTo on 2026-12-15 found four callers: FUN_0052e9c0 (0x52ea54),
FUN_0052e320 (0x52e386), FUN_0052e2a0 (0x52e301) and FUN_005303d0 (0x530481); three
of them drain in a loop while client_save_ready answers nonzero, each pushing the
save-holder's owner as the stack argument.

The order the instructions show:

    0052e116  CALL FUN_00538fc0      ; client_save_ready(ESI): bit 0x10 of +0x3d4 and
                                     ; a buffer at +0x17c (clients_small.py verified it)
    0052e125  counter at client +0x184: nonzero steps it down by one; zero reloads it
                                     ; to 5 and sends the next chunk
    0052e13e  a null buffer (+0x17c) exits after that reload
    header    at the FUN_0040b430 allocation ([client+0x1a8]+0x1c as the file line's
                                     ; context, file 0x6d5d1c, line 0x904): [0]=0xb3,
                                     ; [1]=the length clamped to 255 when remaining is
                                     ; not below it (signed), [2]=one when nothing was
                                     ; sent yet, [3..6]=the total size at +0x180
    payload   min(remaining, 255) bytes at buffer+sent; a zero count skips the copy
                                     ; (TEST EBX / JLE before the loop)
    0052e1e0  CALL FUN_0052b330      ; send(0, socket, chunk, 7+length); a zero answer
                                     ; is a failure
    success   adds the length to the sent accumulator (+0x188), clears the error
                                     ; counter (+0x1c4) and calls client_save_free
                                     ; (FUN_00538f10) once the buffer is fully flushed;
                                     ; failure steps the error counter instead
    tail      FUN_0040b480 logs the chunk free under line 0x92a, then an error count
                                     ; of three or more (signed JGE) runs client_save_free
                                     ; and FUN_0052caf0 (net-join.md's drop) with the
                                     ; stack argument in ECX

The oracle calls it once per case, like T471 did for a single scatter attempt; the
drain loops live in the callers. The observables are the event list (ready, alloc,
send, optional save_free, log_free, optional drop pair), the final values of the
counter, accumulator and error fields, and the exact chunk bytes the allocation
receives — header included — against a Python model built from those inputs alone.
Fixed cases cover not-ready, tick-down, null buffer, full flush, the 255 clamp on both
sides of its boundary, failure at two and three, a zero-length chunk and an error
count cleared by success; random cases draw counters, sizes, sent offsets and results.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x52E110
NAME = "client_save_send"
SAVE_READY = 0x538FC0               # client_save_ready(ECX client) -> nonzero when sendable
SAVE_FREE = 0x538F10                # client_save_free(ECX client): the flush/drop cleanup
ALLOC = 0x40B430                    # alloc_checked(file, line, flag) with a handle in ECX
LOG_FREE = 0x40B480                 # the chunk's log-free under line 0x92a
SEND = 0x52B330                     # send(0, socket, buffer, length) -> status word
DROP = 0x52CAF0                     # net-join.md's client drop (saves and removes)
CLIENT_BUF_OFF = 0x17C              # the save buffer head
CLIENT_SIZE_OFF = 0x180             # its total size
CLIENT_COUNTER_OFF = 0x184          # the six-calls counter, reload value 5
CLIENT_SENT_OFF = 0x188             # bytes sent so far
CLIENT_LOGPTR_OFF = 0x1A8           # a pointer whose +0x1c is the alloc's context word
CLIENT_ERRORS_OFF = 0x1C4           # send-failure counter, three or more drops
OPCODE = 0xB3
HEADER_SIZE = 7
FILE_ID = 0x6D5D1C
LINE_SEND = 0x904
LINE_LOG = 0x92A
ALLOC_CODE = 0x107
CHUNK_SIZE = 300                    # one region per call; real chunks are at most 262 bytes
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "558bec83ec088bcee8a3ae000085c00f842c0100008b868401000085c074"
    "0f83c0ff8986840100008be55dc204008b8e7c01000085c9c78684010000"
    "050000000f84fb0000008b8688010000538b9e8001000003c82bd881fbff"
    "00000057894dfc7c05bbff0000008b86a80100008b481c6a006804090000"
    "681c5d6d00ba07010000e899d2edff8bf8c607b3885f0183be8801000000"
    "8d47070f94c185db884f028b96800100008957037e1a895df8908b4dfc8a"
    "11881083c10183c001836df801894dfc75ea8b0e8d43075057516a00e84b"
    "d1ffff85c07427019e880100008b86880100003b868001000075078bcee8"
    "0cad0000c786c401000000000000eb078386c4010000018b86a80100008b"
    "481c6a00682a090000681c5d6d008bd7e84dd2edff83bec4010000035f5b"
    "7c138bcee8cbac00008b4d086a008bd6e89fe8ffff8be55dc20400")
CALL_LIMIT = 200_000


def pattern_bytes(count):
    """Deterministic filler for a buffer; the copy loop must track offsets exactly."""
    return bytes((i * 7 + 3) & 0xFF for i in range(count))


def fixed_cases():
    """Not-ready, tick-down, null buffer, clamps on both sides and the error paths."""
    base = {"ready": 1, "counter": 0, "sent": 0, "errors": 0, "send_result": 1,
            "passthrough": 0xC0FFEE}
    cases = [
        dict(base, ready=0, counter=7),                            # not ready: nothing moves
        dict(base, counter=3),                                     # the tick down to 2
        dict(base, buf_size=0),                                    # null buffer: reload only
        dict(base, buf_size=10, pattern=b"ABCDEFGHIJ"),            # one full small chunk
        dict(base, buf_size=700, sent=400),                        # the clamp bites, partial flush
        dict(base, buf_size=655, sent=400),                        # exactly 255 left: boundary
        dict(base, buf_size=10, send_result=0, errors=2),          # failure reaches three: drop
        dict(base, buf_size=10, send_result=0, errors=1),          # failure stays at two
        dict(base, buf_size=5, sent=5),                            # zero-length chunk, header only
        dict(base, buf_size=300, errors=4),                        # success clears four
    ]
    for case in cases:
        case.setdefault("buf_size", 64)
        if "pattern" not in case and case["buf_size"]:
            case["pattern"] = pattern_bytes(case["buf_size"])
    return cases


def random_case(rng):
    """A client state with sizes that keep the remaining count non-negative."""
    sent = rng.randrange(0, 700)
    size = sent + rng.randrange(0, 400)          # remaining may be zero: a header-only chunk
    return {"ready": rng.randrange(2), "counter": rng.choice([0, 0, 1, 2, 3, 4, 5]),
            "sent": sent, "size": size, "buf_size": size,
            "pattern": pattern_bytes(size), "errors": rng.randrange(0, 5),
            "send_result": rng.choice([1, 1, 0]),
            "passthrough": rng.getrandbits(32)}


class Rig:
    """One emulator; each case plants a client and the scripted callee answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.events, self.case = [], None
        self.client = machine.alloc(0x200)
        self.log_struct = machine.alloc(0x20)
        self.chunk = machine.alloc(CHUNK_SIZE)
        self.handle = 0x52E1
        machine.w32(self.log_struct + 0x1C, self.handle)
        machine.hook(SAVE_READY, self.on_ready, 0)
        machine.hook(SAVE_FREE, self.on_save_free, 0)
        machine.hook(ALLOC, self.on_alloc, 3)
        machine.hook(LOG_FREE, self.on_log_free, 3)
        machine.hook(SEND, self.on_send, 4)
        machine.hook(DROP, self.on_drop, 1)

    def on_ready(self, current):
        """client_save_ready(ECX client): the case's scripted answer."""
        self.events.append(("ready", current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.case["ready"]

    def on_save_free(self, current):
        """client_save_free(ECX client)."""
        self.events.append(("save_free", current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 0

    def on_alloc(self, current):
        """alloc_checked ECX handle; EDX the code; the stack words file, line and flag."""
        self.events.append(("alloc", current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            current.arg(0) & 0xFFFFFFFF, current.arg(1) & 0xFFFFFFFF,
                            current.arg(2) & 0xFFFFFFFF,
                            current.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return self.chunk

    def on_log_free(self, current):
        """FUN_0040b480 ECX handle, EDX the chunk region."""
        self.events.append(("log_free", current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            current.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
        return 0

    def on_send(self, current):
        """FUN_0052b330: stack words zero, socket and chunk, then the length; EDX stale."""
        self.events.append(("send", current.arg(0) & 0xFFFFFFFF,
                            current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            current.arg(2) & 0xFFFFFFFF,
                            current.arg(3) & 0xFFFFFFFF))
        return self.case["send_result"]

    def on_drop(self, current):
        """FUN_0052caf0 ECX the passed-through argument, EDX the client."""
        self.events.append(("drop", current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            current.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            current.arg(0) & 0xFFFFFFFF))
        return 0

    def run(self, case):
        machine = self.machine
        self.case = case
        self.events = []
        size = case["buf_size"]
        head = 0
        if size:
            head = machine.alloc(size + 64)
            machine.mu.mem_write(head, case.get("pattern", pattern_bytes(size))[:size])
        machine.w32(self.client, 0x7B4)                    # the socket word at client +0
        machine.w32(self.client + CLIENT_BUF_OFF, head)
        machine.w32(self.client + CLIENT_SIZE_OFF, case.get("size", size))
        machine.w32(self.client + CLIENT_COUNTER_OFF, case["counter"])
        machine.w32(self.client + CLIENT_SENT_OFF, case["sent"])
        machine.w32(self.client + CLIENT_LOGPTR_OFF, self.log_struct)
        machine.w32(self.client + CLIENT_ERRORS_OFF, case["errors"])
        machine.mu.mem_write(self.chunk, bytes(CHUNK_SIZE))
        machine.call(FUNC, case["passthrough"], regs={"esi": self.client}, limit=CALL_LIMIT)
        state = tuple(machine.r32(self.client + offset) for offset in
                      (CLIENT_COUNTER_OFF, CLIENT_SENT_OFF, CLIENT_ERRORS_OFF))
        return {"events": list(self.events), "state": state, "chunk": machine.read(self.chunk, CHUNK_SIZE)}


def expected(case, ctx, mutation=None):
    """What the function should do for this case, from its inputs only."""
    events = [("ready", ctx["client"])]
    counter, sent, errors = case["counter"], case["sent"], case["errors"]
    if not case["ready"]:
        return events, (counter, sent, errors), None
    if counter != 0:
        counter -= 1
        return events, (counter, sent, errors), None
    reload_value = 6 if mutation == "counter_reloads_to_six" else 5
    counter = reload_value
    size = case.get("size", case["buf_size"])
    if not case["buf_size"]:
        return events, (counter, sent, errors), None
    remaining = size - sent
    cap = 254 if mutation == "length_capped_at_254" else 255
    length = min(remaining, cap)
    first = int(sent == 0)
    if mutation == "first_flag_inverted":
        first = 1 - first
    size_word = sent.to_bytes(4, "little") if mutation == "size_word_is_sent" else size.to_bytes(4, "little")
    opcode = 0xB2 if mutation == "opcode_wrong" else OPCODE
    payload_source = case.get("pattern", pattern_bytes(case["buf_size"]))
    chunk_payload = (payload_source[:length] if mutation == "payload_from_tail"
                     else payload_source[sent:sent + length])
    chunk = bytes([opcode, length & 0xFF, first]) + size_word + chunk_payload
    send_length = length if mutation == "send_len_ignores_header" else HEADER_SIZE + length
    events.append(("alloc", ctx["handle"], FILE_ID, LINE_SEND, 0, ALLOC_CODE))
    events.append(("send", 0, ctx["socket"], ctx["chunk"], send_length))
    if case["send_result"]:
        sent += length
        if sent == size:
            events.append(("save_free", ctx["client"]))
        if mutation != "error_counter_never_reset":
            errors = 0
    else:
        errors += 1
    events.append(("log_free", ctx["handle"], ctx["chunk"]))
    threshold = 4 if mutation == "drop_threshold_four" else 3
    if errors >= threshold:
        events.append(("save_free", ctx["client"]))
        events.append(("drop", case["passthrough"], ctx["client"], 0))
    return events, (counter, sent, errors), chunk


MUTATIONS = ("opcode_wrong", "length_capped_at_254", "first_flag_inverted",
             "size_word_is_sent", "payload_from_tail", "error_counter_never_reset",
             "drop_threshold_four", "counter_reloads_to_six", "send_len_ignores_header")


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
        ctx = {"client": rig.client, "chunk": rig.chunk, "handle": rig.handle, "socket": 0x7B4}
        want_events, want_state, want_chunk = expected(case, ctx, mutation)
        difference = describe(got["events"], want_events)
        if difference:
            return f"case {number} FUN_{FUNC:08x}: {difference}"
        if got["state"] != want_state:
            return (f"case {number} FUN_{FUNC:08x}: state: got={tuple(hex(v) for v in got['state'])} "
                    f"want={tuple(hex(v) for v in want_state)}")
        if want_chunk is not None:
            padded = want_chunk + bytes(CHUNK_SIZE - len(want_chunk))
            if got["chunk"] != padded:
                return (f"case {number} FUN_{FUNC:08x}: chunk: got={got['chunk'].hex()} "
                        f"want={padded.hex()}")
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