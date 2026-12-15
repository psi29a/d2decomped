# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x31 CHANGEPASSWORD sender of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python logon_change_password_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051a7d0

`FUN_0051a7d0` (280 bytes, `0x51a7d0..0x51a8e8`, one stack argument, `RET 0x4`)
is the sender of logon message 0x31, CHANGEPASSWORD ([battlenet.md](../../docs/design/battlenet.md),
src-logon-word-dispatch.md). `ECX` carries a string that ends up in the packet
as-is (up to 0xFF bytes plus the NUL), `EDX` a string whose lowercase copy is
hashed first, and the stack argument a third string hashed last. In order:

    0051a7f8  CALL 0x004135d0            ; copy EDX's string into bufA at [EBP-0x104]
    0051a809  MOV ESI,EAX                ; len1 = strlen(bufA), FUN_00413750
    0051a813  CALL dword ptr [0x006cc518]; CharLowerBuffA(bufA, len1)
    0051a819  CALL dword ptr [0x006cc260]; GetTickCount -> [EBP-0x120]
    0051a825  MOV EAX,[0x008818bc]       ; the reply word -> [EBP-0x11C]
    0051a83d  CALL 0x005209d0            ; digest1 = XSHA1(bufA, len1) -> [EBP-0x118]
    0051a84f  CALL 0x004135d0            ; copy the stack argument's string into bufA (overwrite)
    0051a85b  CALL 0x00413750            ; len2 = strlen(bufA)
    0051a86a  CALL dword ptr [0x006cc518]; CharLowerBuffA(bufA, len2)
    0051a87c/82 tick and word copied to [EBP-0x250] and [EBP-0x24C]
    0051a896  CALL 0x005209d0            ; digest2 = XSHA1([EBP-0x120], 0x1c) = tick, word, digest1 -> [EBP-0x248]
    0051a8a8  CALL 0x005209d0            ; digest3 = XSHA1(bufA, len2) -> [EBP-0x234]
    0051a8ba  CALL 0x004135d0            ; copy ECX's string into [EBP-0x220], returns its length
    0051a8bf  ADD EAX,0x31               ; the send's stack length: that length + the prefix and the NUL
    0051a8cb  CALL 0x0051c5c0            ; send: CL = 0x31, EDX = [EBP-0x250], stack length

The packet is `tick || word || digest2 || digest3 || string1`: a 0x30-byte
prefix plus the NUL-terminated copy of `ECX`'s string, and the send's length
argument equals that whole size. The hash `FUN_005209d0` runs under a SHA-1
replacement hook like bnsend.py; `DAT_008818bc` is the reply word
`logon_reply_word_set` stores ([src-logon-reply-words.md](../../docs/research/re/src-logon-reply-words.md)).
The string copy `FUN_004135d0` and `strlen` `FUN_00413750` run for real, and its
return value is the number of bytes written before the NUL (its epilogue at
`0x4136c3`: `SUB EAX,[EBP+8]; ADD EAX,EDI`). The answer is 1 (`MOV EAX,0x1` at
`0x51a8d7`) whatever the send returns; the stack cookie check leaves `ECX` at the
cookie value `DAT_00749de0`. The two imports `CharLowerBuffA` and `GetTickCount`
are scripted from the slot table, and the reply word is written before each
call so its read site at `0x51a825` is observable.

The observables of a case are the send calls (id, the bytes read with the length
argument, the length argument), the three hash inputs in order, the input string
buffers untouched, and the seven registers. The fixed cases walk eight shapes
(empty strings, case mixtures, a string past the 0xFF cut, tick 0, an all-ones
word) with their own registers and seeds; the random cases draw printable-ASCII
strings of any length up to the cut plus some. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only: d2d has no counterpart of this sender (not compared).
"""
import argparse
import hashlib
import os
import random
import string
import struct
from pathlib import Path

import emu
from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP

FUNC = 0x51A7D0
NAME = "logon_change_password_send"
SEND = 0x51C5C0                           # fastcall: id in CL, data in EDX, length on the stack
HASH = 0x5209D0                           # XSHA1: out in ECX, data in EDX, length on the stack
TOKEN = 0x8818BC                          # the reply word read at 0x51a825
COOKIE = 0x749DE0                         # the stack-cookie global the cookie check leaves in ECX
LOWER_SLOT = "CharLowerBuffA"
TICK_SLOT = "GetTickCount"
MESSAGE = 0x31
PREFIX = 0x30                             # tick + word + digest2 + digest3
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec81ec50020000a1e09d740033c58945fc538b5d0856576800010000528d"
                      "85fcfeffff508bf9e8d38defff8d8dfcfeffff51e8478fefff8bf0568d95fcfe"
                      "ffff52ff1518c56c00ff1560c26c008985e0feffffa1bc188800568d95fcfeff"
                      "ff8d8de8feffff8985e4feffffe88e6100006800010000538d8dfcfeffff51e8"
                      "7c8defff8d95fcfeffff52e8f08eefff8bf0568d85fcfeffff50ff1518c56c00"
                      "8b8de0feffff8b95e4feffff898db0fdffff8995b4fdffff6a1c8d95e0feffff"
                      "8d8db8fdffffe835610000568d95fcfeffff8d8dccfdffffe823610000680001"
                      "0000578d85e0fdffff50e8118defff83c031508d95b0fdffffb131e8f01c0000"
                      "8b4dfc5f5e33cdb8010000005be8667116008be55dc20400")
ALPHABET = string.printable.strip()       # printable ASCII, no byte 0x00
MASK = 0xFFFFFFFF
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CALL_LIMIT = 100_000
SLACK = 8                                 # bytes written past each string's NUL, to show the input is untouched


def copied(text):
    """What FUN_004135d0 leaves for a source of `text`: at most 0xFF bytes, then a NUL."""
    return text[:0xFF] + b"\x00"


def sha1(blob):
    return hashlib.sha1(blob).digest()


def lowercase(blob):
    """ASCII A-Z to a-z; the harness's CharLowerBuffA replacement."""
    return bytes(byte + 32 if 0x41 <= byte <= 0x5A else byte for byte in blob)


def before_nul(text):
    """The length of the copy: text cut at the first NUL or at the 0xFF cap."""
    return min(text.index(0), 0xFF) if 0 in text else min(len(text), 0xFF)


def digests(a, b, tick, word, mutation=None):
    """The three digest inputs and the packet's digest pair, from the disassembly order."""
    a_len = before_nul(a)
    d1_in = lowercase(copied(a)[:a_len])
    if mutation == "digest1_is_raw":
        d1_in = copied(a)[:a_len]
    d1 = sha1(d1_in)
    prefix = struct.pack("<II", tick, word)
    if mutation == "word_is_zero":
        prefix = struct.pack("<II", tick, 0)
    elif mutation == "prefix_words_swapped":
        prefix = struct.pack("<II", word, tick)
    blob2 = prefix + d1
    if mutation == "digest2_excludes_digest1":
        blob2 = prefix
    d2 = sha1(blob2)
    b_len = before_nul(b)
    d3_in = lowercase(copied(b)[:b_len])
    d3 = sha1(d3_in)
    return d1_in, blob2, d3_in, d2, d3


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only; nothing is read back from a hook."""
    (p_string, a_string, b_string, tick, word, registers) = case
    (d1_in, blob2, d3_in, d2, d3) = digests(a_string, b_string, tick, word, mutation)
    hashes = (d1_in, blob2, d3_in)
    if mutation == "hashes_missing":
        hashes = ()
    elif mutation == "digest_order_swapped":
        hashes = (d3_in, blob2, d1_in)

    p_copy = copied(p_string)
    if mutation == "string_field_is_second":
        p_copy = copied(a_string)
    elif mutation == "copy_cap_is_0x100":
        p_copy = p_string[:0x100] + b"\x00"

    packet_prefix = struct.pack("<II", tick, word)
    if mutation == "packet_without_tick":
        packet_prefix = struct.pack("<I", 0) + struct.pack("<I", word)
    elif mutation == "packet_words_swapped":
        packet_prefix = struct.pack("<II", word, tick)
    digest2, digest3 = (d3, d2) if mutation == "digests_in_packet_swapped" else (d2, d3)
    packet = packet_prefix + digest2 + digest3 + p_copy

    sends = ()
    length = len(p_copy) + PREFIX
    if mutation == "length_off_by_one":
        length -= 1
    elif mutation == "length_is_string_only":
        length = len(p_copy)
    if mutation != "send_missing":
        ident = MESSAGE
        if mutation == "id_is_createaccount":
            ident = 0x3D
        sends = ((ident, packet, length),)

    inputs = b"".join(text + b"\x00" + b"\xCD" * SLACK for text in (p_string, a_string, b_string))
    result = {"sends": sends, "hashes": hashes, "inputs": inputs}
    result.update(dict(registers))                     # EBX/ESI/EDI/EBP come back as they came in
    result["eax"] = 1
    if mutation == "answer_is_zero":
        result["eax"] = 0
    elif mutation == "answer_is_incoming":
        result["eax"] = registers["eax"]
    return result


MUTATIONS = ("send_missing", "id_is_createaccount", "length_off_by_one",
             "length_is_string_only", "digest_order_swapped", "hashes_missing",
             "digests_in_packet_swapped", "packet_without_tick", "packet_words_swapped",
             "word_is_zero", "digest1_is_raw", "digest2_excludes_digest1",
             "string_field_is_second", "copy_cap_is_0x100", "answer_is_zero",
             "answer_is_incoming", "edx_off_by_four")


def fixed_cases():
    """Nine shapes from the boundaries: empty strings, case mixtures, strings
    past the 0xFF cut on every field, tick 0 and an all-ones word."""
    upper = b"ABCdef123!@#"
    mixed = b"Qz9kLp2vRmQz9kLp2vRm"
    lower = b"abcd.efg+hij"
    long_string = (b"Xy9#." * 60)[:0x120]                  # past the 0xFF cut
    return [
        (b"", b"", b"", 0x5F000000, 0xDEADBEEF),
        (b"packet string", upper, lower, 0x12345678, 0),
        (b"\xff\xfe\xfd\xfc", mixed.lower(), b"word two", 0xFFFFFFFF, 0x00000001),
        (b"accents \xc3\xa9", b"Caf\xc3\xa9", b"Caf\xc3\x89e", 7, 0x5A5A5A5A),
        (b"P" * 10, long_string, mixed, 0, 0x0FFFFFFF),
        (b"C" * 0xFF, b"A" * 0xFF, b"B" * 0xFF, 0xF00D_FACE, 0x7FFFFFFF),
        (b"\x01\x02\x03", b"\xff\xfe", b"\x04\x05", 0xCDEF0123, 0x13579BDF),
        (b"x" * 10, b"z" * 8, b"y" * 9, 0x2468ACE0, 0xA5A5A5A5),
        (long_string, b"packet string", lower, 0x0BADF00D, 0x12345678),
    ]


def random_case(rng):
    """Random printable-ASCII strings of any length (some past the cut), tick and reply word."""
    def one_string():
        size = rng.choice([0, 1, rng.randrange(0x20), rng.randrange(0xFF + 2),
                           rng.randrange(0x100 + 0x80)])
        return "".join(rng.choice(ALPHABET) for _ in range(size)).encode()

    strings = (one_string(), one_string(), one_string())
    registers = {name: rng.getrandbits(32) for name in ("eax", "ebx", "esi", "edi", "ebp")}
    registers["ebp"] = 0x7FFE0000 + (registers["ebp"] & 0xFFFF)
    return (strings[0], strings[1], strings[2], rng.getrandbits(32), rng.getrandbits(32), registers)


def numbered(cases):
    """Give each fixed case its own seven incoming registers (ECX/EDX are set by
    the caller to the string pointers, so EBX stays free)."""
    out = []
    for index, five in enumerate(cases):
        base = (0x0C000000 + index * 0x11111) & MASK
        registers = {"eax": (base ^ 0x5A5A5A5A) & MASK, "ebx": base,
                     "esi": (base ^ 0x3C3C3C3C) & MASK, "edi": (base + 0x10) & MASK,
                     "ebp": 0x7FFE0000 + index}
        out.append((*five[:5], registers))
    return out


class Rig:
    """One emulator; each case re-rolls the registers, the strings and the reply word."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.sends, self.hashes = [], []
        for name in (LOWER_SLOT, TICK_SLOT):
            found = [address for address, (slot, _) in machine.slots.items() if slot == name]
            if len(found) != 1:
                raise SystemExit(f"no single {name} import stub")
            machine.slots[found[0]] = (name, self.on_lower if name == LOWER_SLOT else self.on_tick)
        machine.hook(SEND, self.on_send, 1)
        machine.hook(HASH, self.on_hash, 1)
        self.buffers = [machine.alloc(0x280) for _ in range(3)]

    def on_lower(self, current):
        """CharLowerBuffA(hbuf, len): ASCII case-fold in place; the count it returns."""
        buffer_address, length = current.arg(0), current.arg(1)
        blob = bytes(current.mu.mem_read(buffer_address, length)) if length else b""
        folded = bytearray()
        changed = 0
        for byte in blob:
            if 0x41 <= byte <= 0x5A:
                folded.append(byte + 32)
                changed += 1
            else:
                folded.append(byte)
        current.mu.mem_write(buffer_address, bytes(folded))
        return changed, 2

    def on_tick(self, current):
        """GetTickCount: the tick this case scripts."""
        return self.current["tick"], 0

    def on_hash(self, current):
        """FUN_005209d0 (XSHA1: out in ECX, data in EDX, length on the stack): log the input, write SHA-1."""
        out = current.mu.reg_read(UC_X86_REG_ECX)
        data = current.mu.reg_read(UC_X86_REG_EDX)
        length = current.arg(0)
        blob = bytes(current.mu.mem_read(data, length)) if length else b""
        self.hashes.append(blob)
        current.mu.mem_write(out, sha1(blob))
        return 0

    def on_send(self, current):
        """FUN_0051c5c0 (fastcall: id in CL, data in EDX, length on the stack): log it."""
        ident = current.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        length = current.arg(0)
        data = bytes(current.mu.mem_read(current.mu.reg_read(UC_X86_REG_EDX), length)) if length else b""
        self.sends.append((ident, data, length))
        return 0

    def run(self, case):
        """Write the strings and the reply word, call with ECX/EDX and one stack
        argument, and return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        p_string, a_string, b_string, tick, word, registers = case
        self.current = {"tick": tick}
        self.sends, self.hashes = [], []
        for address, text in zip(self.buffers, (p_string, a_string, b_string), strict=True):
            mu.mem_write(address, text + b"\x00" + b"\xCD" * SLACK)
        machine.w32(TOKEN, word)
        machine.call(FUNC, self.buffers[2], ecx=self.buffers[0], edx=self.buffers[1],
                     limit=CALL_LIMIT, regs=registers)
        result = {"sends": tuple(self.sends), "hashes": tuple(self.hashes),
                  "inputs": b"".join(bytes(mu.mem_read(a, len(text) + 1 + SLACK)) for a, text in zip(self.buffers, (p_string, a_string, b_string), strict=True)),
                  "esp": mu.reg_read(UC_X86_REG_ESP), "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def describe(got, want):
    """A short line naming the first difference of two observables."""
    if isinstance(got, (bytes, tuple)):
        got_bytes = got if isinstance(got, bytes) else repr(got).encode()
        want_bytes = want if isinstance(want, bytes) else repr(want).encode()
        for position in range(min(len(got_bytes), len(want_bytes))):
            if got_bytes[position] != want_bytes[position]:
                return (f"first difference at +0x{position:x}: got=0x{got_bytes[position]:02x} "
                        f"want=0x{want_bytes[position]:02x} (length {len(got_bytes)}/{len(want_bytes)})")
        return f"prefix equal, length got={len(got_bytes)} want={len(want_bytes)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = numbered(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    cookie = rig.machine.r32(COOKIE)
    # the function's own frame: its EBP is four below the entry ESP (PUSH EBP),
    # so the packet pointer it leaves in EDX is that minus 0x250
    entry_ebp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8 - 4
    for number, raw in enumerate(cases):
        got = rig.run(raw)
        want = model(raw, mutation)
        want["ecx"] = cookie                     # the cookie check leaves ECX at the cookie value
        want["edx"] = entry_ebp - 0x250         # the packet pointer MOV EDX,[EBP-0x250] keeps in EDX
        if mutation == "edx_off_by_four":
            want["edx"] += 4
        for key in ("sends", "hashes", "inputs"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x}: {key}: "
                        f"{describe(got[key], want[key])}")
        for name in REGISTERS:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} register {name}: "
                        f"got=0x{got[name]:08x} want=0x{want[name]:08x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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