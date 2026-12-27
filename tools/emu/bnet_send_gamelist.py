# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044a590 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_send_gamelist.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044a590

`bnet_send_gamelist` sends the Battle.net MCP 0x05 GAMELIST request
(0x44a590..0x44a600, ECX a filter block, DX the request id, plain RET;
docs/design/battlenet.md's id-05 sender row):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x40c ; PUSH ESI ; PUSH EDI
    PUSH 0 ; MOV SI,DX ; MOV EDI,ECX
    CALL FUN_00449bf0                     ; publish_arg_79929c(0) (ret 4,
                                          ; measured exit 0x449bfc)
    MOV EAX,[EDI + 0x14]                  ; the filter's +0x14 dword
    MOV ECX,EDI ; PUSH 0x400 ; LEA EDX,[EBP - 0x4]
    LEA EDI,[EBP - 0x405]                 ; past the 7-byte prefix
    MOV dword ptr [EBP - 0x4],0x0         ; the length slot, zeroed
    MOV byte ptr [EBP - 0x40c],0x5        ; packet[0]: MCP 0x05
    MOV word ptr [EBP - 0x40b],SI         ; packet[1..2]: the request id
    MOV dword ptr [EBP - 0x409],EAX       ; packet[3..6]: the filter field
    MOV word ptr [0x00798f8c],SI          ; the id replies compare against
    CALL FUN_0044a170                     ; (ECX bytes, EDX &length, EDI dest,
                                          ; stack cap; ret 4) grows the length
                                          ; by the bytes' size with its NUL and
                                          ; copies them (mcp-connect.md:148)
    MOV EAX,[EBP - 0x4] ; MOV EDX,[0x00798fb4] ; ADD EAX,0x7
    PUSH EAX ; LEA ECX,[EBP - 0x40c] ; PUSH ECX ; PUSH EDX
    CALL FUN_006bc8a0                     ; the realm connection's send:
                                          ; (ctx, packet, length), ret 0xc
                                          ; (measured exits 0x6bc9f1, 0x6bca06)
    POP EDI ; POP ESI ; MOV ESP,EBP ; POP EBP ; RET

The sole caller FUN_00445020 at 0x445080 passes a zeroed 0x18-byte filter on
its frame (ORing 0x800 into +0x14 when the character record's +0x1ef has bit
2, chatdlg.md:369) and DX the next request id from DAT_0070cd60, skipping 0;
it keeps that id in DAT_0077bbdc. The three callees are hooked: publish_arg_79929c
logs its word (the merged bnet_send_request_ladder_data.py oracle does the
same), the copy helper writes what mcp-connect.md documents, and the send
records context, packet bytes and length; the function's own return EAX is
the send's answer. The observables are the ordered call log, the DAT_00798f8c
word afterwards and that return value. The oracle pre-fills the length slot
with a known word so "the slot is not zeroed" has a concrete predicted value;
the real code overwrites it with 0 before the helper reads it.

The fixed cases cover a zeroed filter, the hardcore +0x14 field, a filter
whose bytes start with text, request id 0 and an id with its high bit set,
and a short string plus a small field; every mutant is caught by a fixed
case, so `--count 1` proves the same as the full run. The mutants:
wrong_opcode, id_word_big_endian, id_global_not_stored, publish_arg_is_one,
publish_skipped, prefix_dword_zeroed, filter_field_is_byte,
copy_dest_overlaps_prefix, copy_source_is_the_field, copy_cap_wrong,
length_slot_not_zeroed, send_length_is_copy_only, send_arguments_swapped.

`d2d` has no port of this yet (0 porté).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44A590                  # bnet_send_gamelist (MCP 0x05)
PUBLISH_ARG = 0x449BF0           # publish_arg_79929c, ret 4
STRING_COPY = 0x44A170           # the MCP string copier, ret 4
MCP_SEND = 0x6BC8A0              # the realm connection's send, ret 0xc
OP = 0x05                        # the GAMELIST request id byte
ID_GLOBAL = 0x798F8C             # the id the 0x05/0x06 replies compare against
CTX_GLOBAL = 0x798FB4            # DAT_00798fb4, the realm connection
PREFIX_LEN = 7                   # [op][id word][filter +0x14 dword]
COPY_CAP = 0x400                 # the limit pushed for the copy helper
FILTER_SPAN = 0x40               # the filter block plus the zero tail the copy reads in
ID_MARKER = 0xBEEF               # what DAT_00798f8c holds before the call
FILL_SLOT = 0xF1F1F1F1           # the length slot's pre-filled contents
CALL_LIMIT = 100000


def normalize(filter_bytes):
    """The case's filter bytes padded to FILTER_SPAN with zeros, so the copy
    helper always finds its NUL inside what was written."""
    return bytes((filter_bytes + b"\x00" * FILTER_SPAN)[:FILTER_SPAN])


class Rig:
    """One emulator; each case materializes its filter block and presets the
    two globals, and the three hooks record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.spec = None
        m = self.machine
        m.hook(PUBLISH_ARG, self.on_publish, 1)
        m.hook(STRING_COPY, self.on_string_copy, 1)
        m.hook(MCP_SEND, self.on_send, 3)

    def on_publish(self, c):
        self.calls.append(("publish", c.arg(0)))
        return 0

    def on_string_copy(self, c):
        src = c.mu.reg_read(UC_X86_REG_ECX)
        len_ptr = c.mu.reg_read(UC_X86_REG_EDX)
        dest = c.mu.reg_read(UC_X86_REG_EDI)
        before = c.r32(len_ptr)
        data = c.cstr(src).encode("latin-1") + b"\x00"   # size with the NUL
        self.calls.append(("string_copy", src, len_ptr, before, dest, c.arg(0)))
        c.mu.mem_write(dest, data)
        c.w32(len_ptr, (before + len(data)) & 0xFFFFFFFF)
        return dest + len(data)

    def on_send(self, c):
        ctx = c.arg(0)
        plen = c.arg(2)
        self.calls.append(("send", ctx, bytes(c.mu.mem_read(c.arg(1), plen)),
                           plen))
        return self.spec["send_ret"]

    def setup(self, spec):
        """Materialize the case: write the padded filter block, mark the id
        global and preset the connection slot."""
        m = self.machine
        self.calls = []
        filt = normalize(spec["filter"])
        filt_ptr = m.alloc(FILTER_SPAN)
        m.mu.mem_write(filt_ptr, filt)
        m.w32(ID_GLOBAL, ID_MARKER)
        m.w32(CTX_GLOBAL, spec["ctx"] & 0xFFFFFFFF)
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        m.w32(base - 12, FILL_SLOT)            # the length slot's frame place
        self.spec = dict(spec, filter=filt, filter_ptr=filt_ptr)
        return self.spec

    def run(self):
        m = self.machine
        spec = self.spec
        answer = m.call(FUNC, ecx=spec["filter_ptr"],
                        edx=spec["req_id"] & 0xFFFF, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        self.answer = answer

    def observe(self):
        return {"calls": list(self.calls),
                "id_word": self.machine.r16(ID_GLOBAL),
                "state": (self.answer,)}


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    frame = base - 8                          # EBP once PUSH EBP has run
    packet = frame - 0x40C                    # the packet's first byte
    len_slot = frame - 4

    calls = []
    if mutation != "publish_skipped":
        calls.append(("publish", 1 if mutation == "publish_arg_is_one" else 0))

    filt = case["filter"]
    req_id = case["req_id"] & 0xFFFF
    op = 0x06 if mutation == "wrong_opcode" else OP
    id_bytes = req_id.to_bytes(2, "big" if mutation == "id_word_big_endian"
                               else "little")
    field = int.from_bytes(filt[0x14:0x18], "little")
    if mutation == "prefix_dword_zeroed":
        field = 0
    elif mutation == "filter_field_is_byte":
        field = filt[0x14]
    prefix = bytes([op]) + id_bytes + field.to_bytes(4, "little")

    source_start = 0x14 if mutation == "copy_source_is_the_field" else 0
    text = filt[source_start:].split(b"\x00", 1)[0]
    data = text + b"\x00"                     # what the helper copies
    dest = packet + (0 if mutation == "copy_dest_overlaps_prefix" else PREFIX_LEN)
    cap = 0x40C if mutation == "copy_cap_wrong" else COPY_CAP
    before = FILL_SLOT if mutation == "length_slot_not_zeroed" else 0
    calls.append(("string_copy", case["filter_ptr"], len_slot, before,
                  dest, cap))

    plen = (before + len(data) + PREFIX_LEN) & 0xFFFFFFFF
    if mutation == "send_length_is_copy_only":
        plen = (before + len(data)) & 0xFFFFFFFF
    buf_pred = bytearray(prefix)
    dest_off = 0 if mutation == "copy_dest_overlaps_prefix" else PREFIX_LEN
    buf_pred[dest_off:dest_off + len(data)] = data

    ctx = case["ctx"] & 0xFFFFFFFF
    if mutation == "send_arguments_swapped":
        calls.append(("send", packet, ctx, b"", plen))
    else:
        calls.append(("send", ctx, bytes(buf_pred[:plen]), plen))

    id_word = ID_MARKER if mutation == "id_global_not_stored" else req_id
    return {"calls": calls, "id_word": id_word,
            "state": (case["send_ret"] & 0xFFFFFFFF,)}


MUTATIONS = ("wrong_opcode", "id_word_big_endian", "id_global_not_stored",
             "publish_arg_is_one", "publish_skipped", "prefix_dword_zeroed",
             "filter_field_is_byte", "copy_dest_overlaps_prefix",
             "copy_source_is_the_field", "copy_cap_wrong",
             "length_slot_not_zeroed", "send_length_is_copy_only",
             "send_arguments_swapped")

OBSERVABLES = ("calls", "id_word", "state")


def case(filter=b"", req_id=0x0042, ctx=0x11223344, send_ret=1):
    return {"filter": filter, "req_id": req_id, "ctx": ctx,
            "send_ret": send_ret}


HARDCORE = b"\x00" * 0x14 + (0x800).to_bytes(4, "little")   # chatdlg.md:369


def fixed_cases():
    """A zeroed filter; the hardcore field with an endian-sensitive id; a
    filter whose bytes start with text over a small field; request id 0; a
    short string with the highest id bound; and a high-bit id word."""
    return [
        case(),                                              # zeroed, id 0x42
        case(HARDCORE, req_id=0x0201, ctx=0xDEADBEEF, send_ret=0),
        case(b"abc\x00" + b"\x00" * 0x10 + (0xABCD).to_bytes(4, "little"),
             req_id=0xCDEF),                                 # text plus field
        case(HARDCORE, req_id=0x0000, ctx=0),                 # id 0
        case(b"\x01\x02\x03\x00" + b"\x00" * 0x10 + (9).to_bytes(4, "little"),
             req_id=0xFFFE, send_ret=0xFFFFFFFF),
        case(b"\x00" * 0x18, req_id=0x8000, ctx=1, send_ret=2),   # high bit
    ]


def random_case(rng):
    """A filter of any length up to 0x20 from a mixed alphabet (the padding
    keeps the copy helper's NUL inside what was written), an id anywhere in
    16 bits, and arbitrary context and send answers."""
    alphabet = b"\x00\x00abcdefgh\x7f\xff"
    length = rng.randrange(0, 0x21)
    body = bytes(rng.choice(alphabet) for _ in range(length))
    return case(body, req_id=rng.getrandbits(16), ctx=rng.getrandbits(32),
                send_ret=rng.getrandbits(32))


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
    for number, spec in enumerate(cases):
        try:
            filled = rig.setup(spec)
            rig.run()
            got = rig.observe()
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(filled, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} bnet_send_gamelist")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()