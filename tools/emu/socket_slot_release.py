# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6bc310 socket slot release of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python socket_slot_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc310

`FUN_006bc310` (91 bytes, 0x6bc310..0x6bc36a) takes its object in `ESI` and no
stack word, sets up no frame and ends on a bare `RET`.

    006bc310  TEST ESI,ESI
    006bc312  JZ 0x006bc36a
    006bc314  MOV EAX,dword ptr [ESI + 0x110]  ; the slot
    006bc31a  TEST EAX,EAX
    006bc31c  JZ 0x006bc36a
    006bc31e  CMP dword ptr [EAX],0x0          ; the handle
    006bc321  JZ 0x006bc36a
    006bc323  CMP dword ptr [EAX + 0x8],0x0    ; the peer
    006bc327  JZ 0x006bc36a
    006bc329  ADD EAX,0xc                      ; the section
    006bc32c  PUSH EAX
    006bc32d  CALL dword ptr [0x006cc218]      ; EnterCriticalSection
    006bc333  MOV EAX,dword ptr [ESI + 0x110]
    006bc339  MOV ECX,dword ptr [EAX + 0x8]
    006bc33c  CALL 0x0040d880                  ; the closer, ECX the peer
    006bc341  MOV ECX,dword ptr [ESI + 0x110]
    006bc347  MOV dword ptr [ECX + 0x8],0xffffffff
    006bc34e  MOV EDX,dword ptr [ESI + 0x110]
    006bc354  MOV dword ptr [EDX],0x0
    006bc35a  MOV EAX,dword ptr [ESI + 0x110]
    006bc360  ADD EAX,0xc
    006bc363  PUSH EAX
    006bc364  CALL dword ptr [0x006cc214]      ; LeaveCriticalSection
    006bc36a  RET

`FUN_0040d880` is the seven-byte closer safesock.md:33 names for `ECX` a
socket. The two imports are the `EnterCriticalSection` and
`LeaveCriticalSection` pointer slots at `0x6cc218` and `0x6cc214`, which
bnftp-store-patch-name.md and client-id-table.md record; each takes its one
stack word and the callee cleans it. `XrefsTo 0x6bc310` on 2026-12-10 lists
one call, `006bc4e8 -> 006bc310 [UNCONDITIONAL_CALL] in FUN_006bc3a0`.

The rig replaces both import slots and hooks the closer, so the oracle records
the section each import ran on and the peer the closer took. The emu stub
writes `EAX` from the handler and leaves `ECX`, `EDX`, `ESI`, `EDI`, `EBX` and
`EBP` alone, so `EAX` at the return is the 0 both handlers answer while
`ECX` and `EDX` keep the slot the entry loaded. The observables are the
ordered calls, the seven registers, `ESP`, the object at `ESI`, the slot block
and the 0x10 bytes below the entry `ESP`. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x6BC310
NAME = "socket_slot_release"
ENTER_IAT = 0x006CC218                     # the EnterCriticalSection slot
LEAVE_IAT = 0x006CC214                     # the LeaveCriticalSection slot
CLOSER = 0x40D880                          # FUN_0040d880, ECX the peer
SLOT_OFFSET = 0x110                        # the object's slot pointer
HANDLE = 0x0                               # the slot's handle word
PEER = 0x8                                 # the slot's peer word
SECTION = 0xC                              # the slot's critical section
OBJECT_SIZE = 0x140                        # the object, its slot at +0x110
SLOT_SIZE = 0x20                           # the slot block
STACK_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # machine.call reserves the return word
ESP_AFTER_RET = ENTRY_ESP + 4              # the bare RET pops it
LEAVE_RETURN = 0x6BC36A                    # the address the last CALL left
ENTER_RETURN = 0x6BC333                    # the address the first CALL left
LEAVE_RETURN_WORD = 0x8                    # ENTRY_ESP - 0x8, in the window
SECTION_WORD = 0xC                         # ENTRY_ESP - 0x4, in the window
CALL_LIMIT = 20000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("85f6"               # TEST ESI,ESI
                      "7456"               # JZ 0x6bc36a
                      "8b8610010000"       # MOV EAX,[ESI+0x110]
                      "85c0"               # TEST EAX,EAX
                      "744c"               # JZ 0x6bc36a
                      "833800"             # CMP dword ptr [EAX],0x0
                      "7447"               # JZ 0x6bc36a
                      "83780800"           # CMP dword ptr [EAX+0x8],0x0
                      "7441"               # JZ 0x6bc36a
                      "83c00c"             # ADD EAX,0xc
                      "50"                 # PUSH EAX
                      "ff1518c26c00"       # CALL dword ptr [0x6cc218]
                      "8b8610010000"       # MOV EAX,[ESI+0x110]
                      "8b4808"             # MOV ECX,[EAX+0x8]
                      "e83f15d5ff"         # CALL 0x40d880
                      "8b8e10010000"       # MOV ECX,[ESI+0x110]
                      "c74108ffffffff"     # MOV dword ptr [ECX+0x8],-1
                      "8b9610010000"       # MOV EDX,[ESI+0x110]
                      "c70200000000"       # MOV dword ptr [EDX],0x0
                      "8b8610010000"       # MOV EAX,[ESI+0x110]
                      "83c00c"             # ADD EAX,0xc
                      "50"                 # PUSH EAX
                      "ff1514c26c00"       # CALL dword ptr [0x6cc214]
                      "c3")                # RET
assert len(STOCK) == 0x6BC36B - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def put(block, offset, value):
    out = bytearray(block)
    out[offset:offset + 4] = dword(value)
    return bytes(out)


def incoming_of(case):
    """The registers the entry sees: the object in `ESI`, the rest varied."""
    (seed, _, _, _, _) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0D0D0000 + low, "edx": 0x3C000000 + low,
            "esi": case[1], "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def route_of(case, mutation):
    """Which of the five routes the entry takes: no_esi, no_slot, no_handle,
    no_peer or release."""
    (_, obj, slot, handle, peer) = case
    if not obj:
        return "no_esi"
    if mutation == "slot_check_missing":
        return "release"
    if not slot:
        return "no_slot"
    if not handle:
        return "no_handle" if mutation != "handle_check_missing" else "release"
    if not peer:
        return "no_peer" if mutation != "peer_check_missing" else "release"
    return "release"


def initial_object_of(case):
    """The object block as the rig seeds it: a pattern with the slot pointer at
    +0x110."""
    (seed, obj, slot, _, _) = case
    block = bytearray(pattern(OBJECT_SIZE, seed))
    block[SLOT_OFFSET:SLOT_OFFSET + 4] = dword(slot)
    return bytes(block)


def initial_slot_of(case):
    """The slot block as the rig seeds it: the handle and the peer the case
    carries, a pattern around them."""
    (seed, _, _, handle, peer) = case
    block = bytearray(pattern(SLOT_SIZE, seed))
    block[HANDLE:HANDLE + 4] = dword(handle)
    block[PEER:PEER + 4] = dword(peer)
    return bytes(block)


def object_of(case, mutation):
    """The object block the entry should leave."""
    out = initial_object_of(case)
    if mutation == "slot_pointer_cleared":
        out = put(out, SLOT_OFFSET, 0)
    return out


def slot_of(case, mutation):
    """The slot block the entry should leave: the two words a release writes
    on top of the seed."""
    (seed, _, _, handle, _) = case
    out = initial_slot_of(case)
    if route_of(case, mutation) == "release":
        if mutation != "handle_cleared":
            out = put(out, HANDLE, 0)
        if mutation != "peer_set_to_minus_one":
            out = put(out, PEER, 0xFFFFFFFF)
        if mutation == "handle_kept":
            out = put(out, HANDLE, handle)
    return out


def below_of(case, mutation):
    """The 0x10 bytes below the entry ESP. The callee cleans each `PUSH EAX`
    word, but the memory keeps what the pair wrote: the last `CALL` left its
    return address at -0x8 and the section it was given at -0x4."""
    (seed, _, slot, _, _) = case
    below = bytearray(pattern(STACK_WINDOW, seed))
    if route_of(case, mutation) == "release":
        if mutation != "leave_return_missing":
            below[LEAVE_RETURN_WORD:LEAVE_RETURN_WORD + 4] = dword(LEAVE_RETURN)
        if mutation == "enter_return_left":
            below[LEAVE_RETURN_WORD:LEAVE_RETURN_WORD + 4] = dword(ENTER_RETURN)
        if mutation != "section_word_missing":
            below[SECTION_WORD:SECTION_WORD + 4] = dword(slot + SECTION)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers and `ESP`."""
    (seed, obj, slot, handle, peer) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    route = route_of(case, mutation)
    calls = []
    section = slot + SECTION if slot else 0
    if route == "release":
        if mutation != "enter_call_missing":
            calls.append(("enter", (section,)))
        if mutation != "closer_call_missing":
            calls.append(("closer", (peer,)))
        if mutation != "leave_call_missing":
            calls.append(("leave", (section,)))
        if mutation == "calls_reversed":
            calls = list(reversed(calls))
        registers["eax"] = 0               # the leave stub answers 0
        registers["ecx"] = slot
        registers["edx"] = slot
        if mutation == "eax_is_not_zero":
            registers["eax"] = section
        if mutation == "ecx_is_not_the_slot":
            registers["ecx"] = 0
        if mutation == "edx_is_not_the_slot":
            registers["edx"] = 0
        if mutation == "esi_clobbered":
            registers["esi"] = 0
    elif route in ("no_slot", "no_handle", "no_peer"):
        registers["eax"] = slot
    else:
        registers["eax"] = incoming["eax"]
    if mutation == "eax_clobbered":
        registers["eax"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
    return {"calls": tuple(calls), "ended": "return", "registers": registers,
            "esp": esp,
            "object": object_of(case, mutation) if obj else b"",
            "slot": slot_of(case, mutation) if slot else b"",
            "below": below_of(case, mutation)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with both section imports replaced and the closer hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        for iat, name in ((ENTER_IAT, "enter"), (LEAVE_IAT, "leave")):
            stub = machine.r32(iat)
            machine.slots[stub] = (name, lambda current, kind=name: self.on_call(kind))
        machine.hook(CLOSER, self.on_closer, 0)

    def on_call(self, kind):
        """Record the section the import ran on and answer 0, as the emu's own
        `EnterCriticalSection` stub does."""
        self.calls.append((kind, (self.machine.arg(0),)))
        return 0, 1

    def on_closer(self, current):
        """Record the peer the closer took."""
        self.calls.append(("closer", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def run(self, case):
        """(the seed, the object, the slot, the handle, the peer)."""
        machine = self.machine
        mu = machine.mu
        (seed, obj, slot, _, _) = case
        if obj:
            mu.mem_write(obj, initial_object_of(case))
        if slot:
            mu.mem_write(slot, initial_slot_of(case))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        self.calls = []
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "object": bytes(mu.mem_read(obj, OBJECT_SIZE)) if obj else b"",
                "slot": bytes(mu.mem_read(slot, SLOT_SIZE)) if slot else b"",
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("slot_check_missing", "handle_check_missing",
             "peer_check_missing", "enter_call_missing",
             "closer_call_missing", "leave_call_missing", "calls_reversed",
             "handle_cleared", "peer_set_to_minus_one", "handle_kept",
             "slot_pointer_cleared", "eax_is_not_zero", "ecx_is_not_the_slot",
             "edx_is_not_the_slot", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "esp_is_not_after_ret",
             "leave_return_missing", "section_word_missing",
             "enter_return_left")


def fixed_cases():
    """Five shapes: a release, a zero peer, a zero handle, a null slot and a
    null object."""
    return [(11, emu.HEAP + 0x10000, emu.HEAP + 0x20000, 0x1234, 0x5678),
            (12, emu.HEAP + 0x10000, emu.HEAP + 0x20000, 0x1234, 0),
            (13, emu.HEAP + 0x10000, emu.HEAP + 0x20000, 0, 0x5678),
            (14, emu.HEAP + 0x10000, 0, 0x1234, 0x5678),
            (15, 0, emu.HEAP + 0x20000, 0x1234, 0x5678)]


def random_case(rng):
    """The seed, the object, the slot, the handle and the peer."""
    obj = rng.choice((emu.HEAP + 0x10000, emu.HEAP + 0x10000, 0))
    slot = rng.choice((emu.HEAP + 0x20000, emu.HEAP + 0x22000, 0))
    handle = rng.choice((0x1234, 0x9ABC, 0))
    peer = rng.choice((0x5678, 0xDEF0, 0))
    return (rng.getrandbits(24), obj, slot, handle, peer)


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} slot=0x{case[2]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    raise SystemExit(main())