# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0051c190 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python server_dns_override_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051c190

`server_dns_override_get` (the gap map's 125 bytes at 0x51c190, last instruction
the bare RET at 0x51c20c; ECX the output buffer, EDX its size limit):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x104
    [EBP-4] := [0x749de0] ^ EBP           ; the security canary
    PUSH ESI ; PUSH EDI
    ESI := ECX ; EDI := EDX               ; dst and its size limit
    MOV byte [ESI],0                      ; the pre-NUL of the output buffer
    PUSH 0x881838 ; CALL 0x5186d0         ; Load(gateway object), answer ignored
    EAX := [0x881844]                     ; the object's currentIndex (obj+0xc)
    PUSH EDI ; PUSH EAX ; PUSH 0x881838 ; CALL 0x518040
                                          ; DNS(obj, idx): pops two words, the
                                          ; leftover size word is the copy's third
                                          ; argument (bnet_gateway_label.py:25)
    PUSH EAX ; PUSH ESI ; CALL 0x4135d0   ; strncpy3(dst, dns, size)
    PUSH 0x100 ; LEA ECX,[EBP-0x104] ; PUSH ECX ; PUSH 0 ; PUSH 0x6cc8b8 ...
    CALL 0x414e50                         ; GetPrivateProfileStringA("Diablo II",
                                          ; "BNETIP", 0, buf, 0x100), RET 0x14
    TEST EAX,EAX ; JZ skip                ; a zero length skips the override copy
    PUSH EDI ; LEA EDX,[EBP-0x104] ; PUSH EDX ; PUSH ESI ; CALL 0x4135d0
                                          ; the override overwrites dst, and the
                                          ; bytes past its NUL are NOT cleared
 skip: MOV ECX,[EBP-4] ; POP EDI ; XOR ECX,EBP ; POP ESI
    CALL 0x681a48                         ; __security_check_cookie
    MOV ESP,EBP ; POP EBP ; RET           ; EAX is the last call's leftover

So it copies the current gateway's DNS name into the caller's buffer, then
replaces it with the BNETIP override when the ini/registry value exists
(design/battlenet.md:41; out-of-scope.tsv:452 lists this function under the
Battle.net layer, like the MCP-layer senders already with oracles in tools/emu).
Its callers per XrefsTo on 2026-12-24 are FUN_0051f310 at 0x51f37f (the
download thread's server list step, bnclient.md:276, with ECX a local buffer and
EDX 0x100) and the block at 0x51d0df.

The helpers' conventions come from their disassembly and bnetgw.py: Load reads
its object from [EBP+8] (ret 4); DNS (0x518040) tail-calls Nth (0x517fd0), which
walks the packed triple buffer - a "ver\\0""idx2\\0" header then one dns\\0gmt\\0name\\0
record per gateway, double-NUL-terminated (gateway-ini.md:69) - past 3*idx-1
strings and answers that string's start, which is the dns of record idx-1 for a
well-formed buffer, or the object base itself when the buffer is null, idx < 1,
idx > numGateways ([obj+8]) or a walk offset reaches bufferSize ([obj+0x14]);
FUN_004135d0 copies up to the source NUL inclusive or fills `size` bytes, on
truncation writing dst[size-1] = 0, never padding, and writes nothing at all
for size 0 (bounded_string_store.py); the strings at 0x6cc8b8 and 0x6df070
read "Diablo II" and "BNETIP".

The oracle hooks only Load (nstack 1, its answer unused) and the profile read
(nstack 5: app, key, default, buffer, size - the handler writes the scripted
override into the buffer and answers its length, or 0 for none); Nth, both
strncpy3 calls and the cookie check run as game.exe's own code. Each case
re-plants the global object at 0x881838 after zeroing it: a flag dword (the
bytes an invalid Nth copies from the object base), numGateways +8,
currentIndex +0xc - the same word as [0x881844] - buffer pointer +0x10 and
bufferSize +0x14. The observables are the event log (the Load word and the
profile app/key pair) and a window of the output buffer: `size` bytes plus 8
canary bytes past them, so truncation, the pre-NUL at size 0 and leftover bytes
past an overwritten shorter string are all visible. The final EAX is the last
call's leftover (the profile length or the copy helper's return), a value
neither caller reads, so it stays out of the observables. Fixed cases walk the
boundaries (an override present, none, one shorter than the DNS name leaving its
tail in the buffer, both copies truncated by a small size, an invalid index
falling back to the object base whose bytes come from the flag dword, and size 0
where only the pre-NUL is written); random cases draw gateways, indices, sizes
and overrides. Every mutant is caught by a fixed case, so `--count 1` proves the
same as the full run. The mutants: load_skipped, idx_field_wrong,
index_off_by_one, override_ignored, pre_nul_missing, size_not_passed,
first_copy_skipped, invalid_idx_fallback, copy_nul_missing, copy_order_swapped.

Re-check: Ghidra headless `Disasm 0x51c190 0x51c210`, `XrefsTo 0x51c190`,
`Disasm 0x517fd0 0x518040`, `Disasm 0x4135d0 0x413640`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x51C190                  # server_dns_override_get
LOAD = 0x5186D0                  # the gateway Load, hooked here (answer unused)
PROFILE_READ = 0x414E50          # GetPrivateProfileStringA-style, hooked here
GATEWAY_OBJ = 0x881838           # the global BNGatewayAccess object
FILL = 0xC3                      # the canary byte of the output buffer
PAD = 8                          # canary bytes watched past the size limit
CALL_LIMIT = 20000

MUTATIONS = ("load_skipped", "idx_field_wrong", "index_off_by_one",
             "override_ignored", "pre_nul_missing", "size_not_passed",
             "first_copy_skipped", "invalid_idx_fallback", "copy_nul_missing",
             "copy_order_swapped")

OBSERVABLES = ("events", "out")


def build_packed(case):
    """The packed triple buffer both sides walk: a version and count header,
    then one dns\\0gmt\\0name\\0 record per gateway, double-NUL-terminated with
    slack NULs past the end."""
    data = bytearray(b"1000\x00" + b"01\x00")
    for dns, zone, name in case["entries"]:
        data += dns + b"\x00" + str(zone).encode() + b"\x00" + name + b"\x00"
    data += b"\x00" * 9                           # the terminator pair plus slack
    return bytes(data)


def cstr_at(packed, offset):
    """The NUL-terminated run at `offset` inside the packed buffer."""
    end = packed.index(0, offset)
    return packed[offset:end]


def bounded_copy(window, source, size):
    """FUN_004135d0's effect on a bytearray: up to the NUL inclusive or `size`
    bytes, dst[size-1] = 0 on truncation, no padding, nothing at size 0."""
    if size == 0:
        return
    if len(source) + 1 <= size:
        window[:len(source) + 1] = source + b"\x00"
    else:
        window[:size] = source[:size - 1] + b"\x00"


def flag_string(flag):
    """The bytes at the object base an invalid Nth copies: the flag dword up to
    its first zero (the copy helper appends the NUL)."""
    raw = (flag & MASK).to_bytes(4, "little")
    return raw.split(b"\x00")[0]


class Rig:
    """One emulator; each case re-plants the global gateway object and calls
    once. Nth, both copies and the cookie check run as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.override = b""                  # this case's BNETIP value
        self.out_addr = 0
        self.size = 0
        self.window = 0
        self.machine.hook(LOAD, self.on_load, 1)
        self.machine.hook(PROFILE_READ, self.on_profile_read, 5)

    def on_load(self, c):
        """The gateway Load: logs its object word; the answer is unused."""
        self.events.append(("load", c.arg(0) & MASK))
        return 1

    def on_profile_read(self, c):
        """GetPrivateProfileStringA(app, key, default, buffer, size): logs the
        app and key, writes the scripted override into the buffer and answers
        its length (0 for none)."""
        app = c.cstr(c.arg(0)).encode()
        key = c.cstr(c.arg(1)).encode()
        self.events.append(("profile_read", app, key))
        if self.override:
            c.mu.mem_write(c.arg(3), self.override + b"\x00")
            return len(self.override)
        return 0

    def setup(self, case):
        self.events = []
        self.override = case.get("override", b"")
        self.size = case["size"]
        self.out_addr = self.machine.alloc(self.size + 16)
        self.window = max(self.size, 1) + PAD
        self.machine.mu.mem_write(self.out_addr, bytes([FILL]) * (self.size + 16))

        machine = self.machine
        for address in range(GATEWAY_OBJ, GATEWAY_OBJ + 0x24, 4):
            machine.w32(address, 0)
        flag = case.get("flag", 0x41424341)          # "ABCA" at the object base
        machine.w32(GATEWAY_OBJ, flag)
        machine.w32(GATEWAY_OBJ + 8, case["num"])    # numGateways
        machine.w32(GATEWAY_OBJ + 0xC, case["idx"] & MASK)   # == [0x881844]
        packed = build_packed(case)
        if case.get("buffer", b"ok") != b"none":
            buf = machine.put(packed)
            machine.w32(GATEWAY_OBJ + 0x10, buf)
            machine.w32(GATEWAY_OBJ + 0x14, case.get("capacity", len(packed)))
        else:
            machine.w32(GATEWAY_OBJ + 0x10, 0)
            machine.w32(GATEWAY_OBJ + 0x14, 0)

    def run(self):
        machine = self.machine
        answer = machine.call(FUNC, ecx=self.out_addr, edx=self.size,
                              limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        # no stack argument and a bare RET: the frame unwinds to m.call's base
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    if mutation != "load_skipped":
        events.append(("load", GATEWAY_OBJ))

    # Which index Nth receives: the object's currentIndex by default. Nth
    # compares it signed, so a negative idx stays negative here too.
    idx = case["idx"]
    if mutation == "idx_field_wrong":
        idx = case["num"]                        # numGateways instead of +0xc
    elif mutation == "index_off_by_one":
        idx += 1

    # The walk over the packed buffer, as FUN_00517fd0 performs it: past
    # 3*idx-1 strings; any offset reaching bufferSize falls back to the object.
    has_buffer = case.get("buffer", b"ok") != b"none"
    packed = build_packed(case)
    capacity = case.get("capacity", len(packed)) if has_buffer else 0
    count = idx * 3
    walks = max(count - 1, 0) if count > 1 else 0   # the JLE skip for idx < 1
    source = None
    if has_buffer and count > 1 and case.get("num", 0) >= idx:
        offset, valid = 0, True
        for _ in range(walks):
            if offset >= capacity:
                valid = False
                break
            offset += len(cstr_at(packed, offset)) + 1
        if valid and offset < capacity:
            source = cstr_at(packed, offset)
    if mutation == "invalid_idx_fallback":
        # the numGateways bound dropped: any idx >= 1 answers a record or slack
        if has_buffer and source is None and count > 1:
            pick = min(max(idx, 1), case["num"])
            offset = 0
            for _ in range(pick * 3 - 1):
                offset += len(cstr_at(packed, offset)) + 1
            if offset < capacity:
                source = cstr_at(packed, offset)
    if source is None:
        source = flag_string(case.get("flag", 0x41424341))

    # The copies: the dns run first, then the BNETIP override when its length
    # is nonzero, each capped by `size` and leaving whatever sat past them.
    size = case["size"]
    if mutation == "size_not_passed":
        size = MASK
    override = case.get("override", b"")
    copies = []
    if mutation != "first_copy_skipped":          # the dns copy always runs
        copies.append(source)
    if override and mutation != "override_ignored":
        copies.append(override)
    if mutation == "copy_order_swapped":
        copies.reverse()

    events.append(("profile_read", b"Diablo II", b"BNETIP"))
    window = bytearray([FILL]) * (max(case["size"], 1) + PAD)
    if mutation != "pre_nul_missing":
        window[0] = 0                             # the pre-NUL of the buffer
    for run_source in copies:
        if mutation == "copy_nul_missing":
            window[:len(run_source)] = run_source       # no NUL is written
        else:
            bounded_copy(window, run_source, size)

    return {"events": events, "out": bytes(window)}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    west = (b"usw.example", -8, b"US West")
    east = (b"east.example", -5, b"East")
    europe = (b"europe.example", -6, b"Europe")
    return [
        {"num": 3, "idx": 2, "entries": [west, east, europe],   # the whole walk:
         "override": b"override.example.net", "size": 64},       # BNETIP wins
        {"num": 2, "idx": 1,                                     # no override: the
         "entries": [east, west],                                 # current gateway's
         "override": b"", "size": 64},                             # dns is copied
        {"num": 2, "idx": 1,                                     # a shorter override
         "entries": [(b"west.example.com", -8, b"West"), east],   # leaves the tail of
         "override": b"ovr", "size": 64},                          # the dns in place
        {"num": 2, "idx": 1,                                     # a small size caps
         "entries": [(b"west.example.com", -8, b"West"), east],   # the copy: "west\0"
         "override": b"", "size": 6},
        {"num": 2, "idx": 0, "flag": 0x41424341,                 # an invalid index:
         "entries": [west, europe],                                # the object base's
         "override": b"", "size": 64},                             # "ABCA\0" arrives
        {"num": 2, "idx": 1,                                     # size 0: only the
         "entries": [west, europe],                                 # pre-NUL is written
         "override": b"x", "size": 0},
        {"num": 1, "idx": 1,                                     # the override itself
         "entries": [west],                                       # truncated by size
         "override": b"override.example.net", "size": 6},
        {"num": 2, "idx": 3, "flag": 0x41424341,                 # an index above
         "entries": [west, east],                                  # numGateways: the
         "override": b"", "size": 64},                             # object base again
    ]


def random_case(rng):
    """Random gateways, an index around the boundaries, a size and an override."""
    allowed = bytes(b for b in range(0x21, 0x7F))

    def word(lo, hi):
        return "".join(chr(rng.choice(allowed)) for _ in range(rng.randrange(lo, hi)))

    entries = [(word(1, 18).encode(), rng.randint(-9, -4), word(1, 8).encode())
               for _ in range(rng.randrange(0, 5))]
    case = {"num": rng.randrange(0, len(entries) + 2),
            "idx": rng.choice((rng.randrange(-2, 7), rng.getrandbits(6))),
            "entries": entries,
            "override": word(1, 40).encode() if rng.random() < 0.6 else b"",
            "size": rng.choice((0, 1, 2, 5, 6, 7, rng.randrange(1, 80))),
            "flag": rng.getrandbits(32)}
    if rng.random() < 0.15:
        case["buffer"] = b"none"
    elif entries and rng.random() < 0.15:
        case["capacity"] = rng.randrange(0, 60)          # a short-buffer walk
    return case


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
            rig.setup(case)
            rig.run()                             # the leftover EAX is not read
            got = {"events": list(rig.events),
                   "out": bytes(rig.machine.mu.mem_read(rig.out_addr, rig.window))}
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} server_dns_override_get")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()