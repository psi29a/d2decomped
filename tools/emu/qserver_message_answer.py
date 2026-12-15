# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0052cc20 of game.exe 1.14d, the class-2 pump turn that answers a QServer message with
a client packet, against a model written from its disassembly and Ghidra's decompilation.

Run: cd tools/emu && .venv/bin/python qserver_message_answer.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0052cc20

`FUN_0052cc20` (0x52cc20..0x52cec8, **ECX** a message packet, plain `RET`) is the class-2
handler of the pump. The packet's first word names a client and the byte at +5 picks an action
through the index table at 0x52cee0 into the jump table at 0x52cecc:

    opcode 1 and 0xfd -> 0x52cce7, a snapshot reply of 0x165 or 0xbd bytes
    opcode 0xfa       -> 0x52cc67, an ip text answer with the counter raised by one
    opcode 0xfb       -> 0x52cc8d, an ip text answer, a drop, then the counter lowered
    opcode 0xfc       -> 0x52cccc, an ip text answer only
    anything else     -> the epilogue at once

The test `opcode - 1 <= 0xfc` runs first, so 0 and anything from 0xfe up leave without doing
anything. The snapshot reply runs when the server object pointer at 0x883d50 is set and both
its +0x10 word and its method at +0x30 are nonzero. That method fills a snapshot through ECX,
and the reply shuffles it into a packet on the function's own frame: ten dwords from
snapshot+0x0..+0x24 land at P+1, P+5 .. P+0x25 with four bytes between them, `FUN_004135d0`
copies the name at snapshot+0x28 to P+0x29 with a 0x80 limit, eight dwords move from
snapshot+0xf0 to P+0xc1, and the tail comes from snapshot+0xa8..+0xe6 with two additions, one
difference against the counter at 0x883d64 and one word copy. A memset zeroes P+0x11b for
0x4a bytes. The packet then goes out through `FUN_0052b330(2, client, P, len)`.

`FUN_0052b490` (the ip text) is hooked to write a canned 16-byte pattern, `FUN_0052b330` logs
its arguments and keeps the bytes it was handed, `FUN_0052b570` (the drop) is logged, and the
method at +0x30 runs from a stub slot holding a fixed snapshot. The string copy at 0x4135d0
runs for real, so the model follows its rule: at most limit-1 bytes of source, then one NUL.
`InterlockedIncrement` and `InterlockedDecrement` are emu's own.

`d2d` cites this address in a comment in docs/research/re/net-join.md without porting it.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

import emu

FUNC = 0x52CC20            # the function; ECX carries the packet, plain RET
IP_TEXT = 0x52B490         # FUN_0052b490 (client, out, len): fills an ip text
SEND = 0x52B330            # FUN_0052b330 (mode, client, buf, len)
DROP_IP = 0x52B570         # FUN_0052b570: one stack argument
MEMSET_THUNK = 0x681EF0    # the thunk the snapshot reply's memset goes through
CLIENT_OBJ = 0x883D50      # the server object pointer; +0x10 and its method at +0x30 matter
COUNTER = 0x883D64         # raised on 0xfa, lowered on 0xfb

SNAPSHOT_SIZE = 0x120      # what the hooked method fills through ECX; reads reach +0x118
NAME_FIELD = 0x28          # where the name sits inside the snapshot
HEAD_COPIES = ((0x01, 0x00), (0x05, 0x04), (0x09, 0x08), (0x0D, 0x0C), (0x11, 0x10),
               (0x15, 0x14), (0x19, 0x18), (0x1D, 0x1C), (0x21, 0x20), (0x25, 0x24))
TAIL_COPIES = ((0xA9, 0xA8), (0xB1, 0xB4), (0xB9, 0xC0), (0xBD, 0xEC), (0xE1, 0x110),
               (0xE5, 0xC4), (0xE9, 0xC8), (0xED, 0xCC), (0xF1, 0xD0), (0xF7, 0xD6),
               (0xFB, 0xDA), (0xFF, 0xDE), (0x103, 0xE2), (0x107, 0xE6), (0x10B, 0xAC),
               (0x10F, 0xB0), (0x117, 0xBC))
SUM_PAIR = (0xAD, 0xB0, 0xAC)      # payload+0xad gets snapshot+0xb0 + snapshot+0xac
DIFF_FIELD = (0xB5, 0xBC)         # payload+0xb5 adds the difference to snapshot+0xbc
DIFF_STORE = 0x113                # the difference itself lands here, against the counter
WORD_COPY = (0xF5, 0xD4)          # a word from snapshot+0xd4 to payload+0xf5
BLOCK_FROM, BLOCK_TO, BLOCK_DWORDS = 0xF0, 0xC1, 8   # eight dwords move down here
MEMSET_TO, MEMSET_LEN = 0x11B, 0x4A

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M = 0xFFFFFFFF
IP_PATTERN = bytes(range(0x30, 0x40))     # what the hooked ip text writes
FRAME_WINDOW = 0x800                     # the frame region zeroed before each call

# opcode -> the block it reaches; the snapshot blocks carry their own reply length
BLOCKS = {1: "snapshot", 0xFD: "snapshot", 0xFA: "ip_raise", 0xFB: "ip_drop", 0xFC: "ip"}
SNAP_LEN = {1: 0x165, 0xFD: 0xBD}

CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY = SP_INIT - 4                        # the return address only; this call takes no argument
ESP_AFTER_RET = ENTRY + 4                  # a plain RET pops that word


def dword(buf, offset):
    """The little-endian word a snapshot field holds."""
    return int.from_bytes(buf[offset:offset + 4], "little")


def bounded(text, limit):
    """What FUN_004135d0(dst, src, limit) leaves: at most limit-1 bytes of source, then a NUL."""
    if text is None:
        return b""
    return text[:limit - 1] + b"\x00"


def fixed_cases():
    """Hand-picked cases: one per block, the three ways the snapshot reply declines, two edges."""
    base = dict(opcode=1, client=0x1234, counter=7, name=b"snapshot-name\x00", obj_set=True,
                field_word=0x11, method_set=True)

    def add(**over):
        return {**base, **over}

    return [
        add(),                                  # a snapshot reply with the long length
        add(opcode=0xFD),                       # the same block with the short length
        add(opcode=0xFA),                       # an ip text answer that raises the counter
        add(opcode=0xFB),                       # ...one with a drop and a lowering
        add(opcode=0xFC),                       # an ip text answer on its own
        add(opcode=2, obj_set=False),           # the server object pointer is null
        add(opcode=0xFD, field_word=0),         # the word at +0x10 is zero
        add(opcode=0xFA, method_set=False),     # the method at +0x30 is zero
        add(opcode=0xFE),                       # outside the range the test allows
        add(opcode=0, counter=0, name=b""),     # no counter and an empty name
        add(name=(b"long-name-" * 30)[:200] + b"\x00"),   # a name past the copy limit
    ]


def make_case(rng):
    opcode = rng.choice(list(BLOCKS) + [rng.randrange(0, 256)])
    return dict(opcode=opcode, client=rng.getrandbits(32), counter=rng.randrange(-2, 0x100),
                name=bytes(rng.randrange(0x20, 0x7F) for _ in range(rng.randrange(0, 48))) + b"\x00",
                obj_set=rng.getrandbits(1), field_word=rng.choice((0, rng.randrange(1, 0xFFFF))),
                method_set=rng.getrandbits(1))


def snapshot_bytes(name):
    """The bytes the hooked method leaves at its output: a pattern with the name over +0x28."""
    buf = bytearray(SNAPSHOT_SIZE)
    for offset in range(0, SNAPSHOT_SIZE - 3, 4):
        struct.pack_into("<I", buf, offset, (0x1000 + offset * 4) & M)
    text = bytes(name or b"") + b"\x00"
    buf[NAME_FIELD:NAME_FIELD + len(text)] = text
    return bytes(buf)


def declines(case):
    """Whether the case leaves without sending anything."""
    if not 0 < case["opcode"] <= 0xFD or not case["obj_set"]:
        return True
    action = BLOCKS.get(case["opcode"])
    if action is None:
        return True                         # an opcode outside the table reaches the epilogue
    if action != "snapshot":
        return False                        # the ip answers do not read the object's words
    return case["field_word"] == 0 or not case["method_set"]


def expected(case, mutation=None):
    """The call log and the bytes of the packet this case sends."""
    if declines(case):
        return (), b""
    action = BLOCKS[case["opcode"]]
    counter, name = case["counter"], case["name"]

    if action != "snapshot":
        calls = [("ip_text", case["client"]), ("send", 2, case["client"], 0x10)]
        if action == "ip_drop":
            calls.append(("drop", case["client"]))
        return tuple(calls), bytes([case["opcode"]]) + bytes(15)

    limit = 0x81 if mutation == "name_limit_off_by_one" else 0x80
    length = SNAP_LEN[case["opcode"]]
    if mutation == "packet_length_swapped":
        length = {1: 0xBD, 0xFD: 0x165}[case["opcode"]]

    snapshot = snapshot_bytes(name)
    payload = bytearray(max(SNAP_LEN.values()))      # the frame holds the long form either way
    payload[0] = case["opcode"] & 0xFF

    head = list(HEAD_COPIES)
    if mutation == "head_fields_swapped":                       # the two sources trade places
        head[0], head[1] = (head[0][0], head[1][1]), (head[1][0], head[0][1])
    for dest, source in head:
        payload[dest:dest + 4] = snapshot[source:source + 4]

    copied = bounded(name, limit)
    payload[0x29:0x29 + len(copied)] = copied

    left, addend, other = SUM_PAIR
    value = dword(snapshot, addend) & M if mutation == "sum_addend_dropped" \
        else (dword(snapshot, addend) + dword(snapshot, other)) & M
    payload[left:left + 4] = struct.pack("<I", value)

    difference = dword(snapshot, 0xB8) - counter if mutation != "counter_ignored" \
        else dword(snapshot, 0xB8)
    payload[DIFF_STORE:DIFF_STORE + 4] = struct.pack("<I", difference & M)

    field, source = DIFF_FIELD
    if mutation == "term_sum_dropped":
        value = dword(snapshot, source) & M
    else:
        value = (dword(snapshot, source) + difference) & M
    payload[field:field + 4] = struct.pack("<I", value)

    if mutation != "word_field_dropped":
        payload[WORD_COPY[0]:WORD_COPY[0] + 2] = snapshot[WORD_COPY[1]:WORD_COPY[1] + 2]
    for dest, source in TAIL_COPIES:
        payload[dest:dest + 4] = snapshot[source:source + 4]

    dwords = BLOCK_DWORDS - 1 if mutation == "block_copy_short" else BLOCK_DWORDS
    payload[BLOCK_TO:BLOCK_TO + 4 * dwords] = snapshot[BLOCK_FROM:BLOCK_FROM + 4 * dwords]
    payload[MEMSET_TO:MEMSET_TO + MEMSET_LEN] = bytes(MEMSET_LEN)

    return (("snapshot_fill", case["client"]), ("send", 2, case["client"], length)), \
        bytes(payload[:length])


MUTATIONS = ("name_limit_off_by_one", "head_fields_swapped", "sum_addend_dropped",
             "counter_ignored", "term_sum_dropped", "word_field_dropped", "block_copy_short",
             "packet_length_swapped")


def describe(got, want_calls, want_payload):
    """Where the packet or the call log first differs."""
    if got["calls"] != want_calls:
        for index, (a, b) in enumerate(zip(got["calls"], want_calls, strict=True)):
            if a != b:
                return f"call {index}: got {a!r} want {b!r}"
        return f"{len(got['calls'])} calls against {len(want_calls)} wanted"
    if len(got["payload"]) != len(want_payload):
        return f"packet length: got {len(got['payload']):#x} bytes want {len(want_payload):#x}"
    for offset, (a, b) in enumerate(zip(got["payload"], want_payload, strict=True)):
        if a != b:
            return f"packet +{offset:#x}: got {a:#04x} want {b:#04x}"
    return "no difference"


class Rig:
    """One emulator with the buffers planted and this file's helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.case = {}
        self.calls = ()
        self.captured = b""
        for addr, fn, nstack in ((IP_TEXT, self.on_ip_text, 3), (SEND, self.on_send, 4),
                                 (DROP_IP, self.on_drop, 1)):
            self.machine.hook(addr, fn, nstack)
        machine = self.machine
        candidate = emu.STUB + 16 * (len(machine.slots) + 1)
        while candidate in machine.slots or candidate == emu.RET_MAGIC:
            candidate += 16
        machine.slots[candidate] = ("snapshot_method", lambda e: (self.on_snapshot(e), 0))
        self.method_address = candidate
        # __security_check_cookie asks IsDebuggerPresent; the answer only changes its exit path
        for slot_addr, (slot_name, _fn) in list(machine.slots.items()):
            if slot_name == "IsDebuggerPresent":
                machine.slots[slot_addr] = (slot_name, lambda e: (0, 1))

    def on_ip_text(self, e):
        self.calls += ((("ip_text",) + (e.arg(0),)),)
        e.mu.mem_write(e.arg(1), IP_PATTERN)
        return 0

    def on_send(self, e):
        mode, client, buf, length = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        self.calls += ((("send", mode, client, length)),)
        self.captured = e.read(buf, min(length, 0x800))
        return 0

    def on_drop(self, e):
        self.calls += ((("drop",) + (e.arg(0),)),)
        return 0

    def on_snapshot(self, e):
        """The method the server object holds at +0x30: it fills the snapshot through ECX."""
        out = int(e.mu.reg_read(UC_X86_REG_ECX))
        self.machine.mu.mem_write(out, snapshot_bytes(self.case["name"]))
        self.calls += (("snapshot_fill", self.case["client"]),)
        return 0

    def run(self, case):
        machine = self.machine
        self.case = case
        self.calls = ()
        self.captured = b""
        packet = machine.alloc(16)
        machine.w32(packet, case["client"] & M)
        machine.mu.mem_write(packet + 5, bytes([case["opcode"] & 0xFF]))

        object_ptr = 0
        if case["obj_set"]:
            object_ptr = machine.alloc(0x40)
            machine.w32(object_ptr + 0x10, case["field_word"])
            machine.w32(object_ptr + 0x30, self.method_address if case["method_set"] else 0)
        machine.w32(CLIENT_OBJ, object_ptr)
        machine.w32(COUNTER, case["counter"] & M)
        machine.mu.mem_write(ENTRY - FRAME_WINDOW, bytes(FRAME_WINDOW))   # zero the frame region

        machine.call(FUNC, regs=dict(ecx=packet), limit=CALL_LIMIT)
        return {"calls": self.calls, "payload": self.captured,
                "counter": machine.r32(COUNTER), "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def check(exe, seed, count, mutation=None):
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = dict(fixed[number - 1]) if number <= len(fixed) else make_case(rng)
        try:
            got = rig.run(case)
        except SystemExit as err:
            return f"case {number}: exit {err}"
        want_calls, want_payload = expected(case, mutation)
        if got["calls"] != want_calls or got["payload"] != want_payload:
            found = describe(got, want_calls, want_payload)
            return f"case {number} FUN_{FUNC:08x}: {found}"
        if got["esp"] != ESP_AFTER_RET:
            return f"case {number} FUN_{FUNC:08x}: esp got {got['esp']:#x} want {ESP_AFTER_RET:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description="FUN_0052cc20 of game.exe 1.14d")
    parser.add_argument("--exe", required=True)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"unexpected game.exe sha256 {digest}")

    if args.mutation_check:
        failures = []
        for mutation in MUTATIONS:
            found = check(args.exe, args.seed + 1, 40, mutation)
            print("not caught" if found is None else f"caught {mutation}: {found}")
            if found is None:
                failures.append(mutation)
        if failures:
            raise SystemExit(f"mutations that survived: {', '.join(failures)}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} qserver_message_answer")
        return 0

    found = check(args.exe, args.seed, args.count)
    if found:
        raise SystemExit(found)
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} qserver_message_answer ({len(fixed_cases())} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())