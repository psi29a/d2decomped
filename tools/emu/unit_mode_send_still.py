# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_mode_send_still against game.exe (FUN_00548350).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u unit_mode_send_still.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00548350

FUN_00548350 (unit_mode_send_still, player-frontier.md "player mode sends":
rows 4, 9 and 17 of the table at 0x7319e8 and FUN_0054da10's call at 0x54da1f)
takes fastcall (ECX the client word, EDX the unit) plus two stack words
(client and a row index) and `RET 8` - one exit, no branch skips the send.
Flow from the disassembly (0x548350..0x5483ef):

- The row at 0x7319e8 + 12*index gives EBX = the word at its +4 (measured in
  the loaded image, 2026-12-24: index 4 -> 6, index 9 -> 0x12), and the unit's
  byte [unit+0xb0] goes through life percentage FUN_00621f20 (nstack 1; its AL
  replaces the low byte of the index word in the frame) - so both later words
  keep the high bytes of whatever occupied their slot: EDX carries
  (ECX_in & 0xFFFFFF00) | that byte, and the client word comes back with the
  life percentage as its low byte.
- Unit type [unit] splits the coordinates: types 2, 4 and 5 read them directly
  from [[unit+0x2c]+0xc] (x) and [[unit+0x2c]+0x10] (y); every other type goes
  through path_get_y FUN_00648900 then path_get_x FUN_006488c0 (each nstack 1,
  collision.md "Building a path") on [unit+0x2c], or leaves both at 0 when it
  is null.
- scmd_unit_stop FUN_0053b4b0 (7 stack words, message 0xD, scmd_senders.py)
  then runs with ECX the client word and its answer becomes the final EAX:
  a zero pushed, [unit+0xc], the row's +4 word, x, y, the mixed byte word and
  the mixed life word.

Game.exe reads the unit itself (the type branch dereferences it), so every case
builds one in fresh memory. The observables are the call trace with each
site's registers and stack words, the final EAX/ESP/EIP, the kept EBX/ESI/EDI
sentinels, the client word left in ECX and the built blocks untouched. Ten
mutants - `table_word_is_handler`, `life_not_stored`, `life_byte_zeroed`,
`unit_byte_stripped`, `type_branch_inverted`, `coords_swapped`,
`null_path_calls_getters`, `stop_args_swapped`, `unit_c_word_wrong` and
`final_answer_zeroed` - each diverge on a fixed case (the self-check proves it)
and are caught at the default count and at `--count 1`. Checks game.exe only:
player-frontier.md lists it as having no counterpart.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP, UC_X86_REG_EDX, UC_X86_REG_ECX)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x548350                 # unit_mode_send_still: ECX, EDX + two stack words, RET 8
ROW_BASE = 0x7319E8             # the table's first row; +4 is this function's EBX word
LIFE_PCT = 0x621F20             # life percentage, one stack word (the unit)
PATH_GET_X = 0x6488C0           # path_get_x: the subtile-x word at path+2, ret 4
PATH_GET_Y = 0x648900           # path_get_y: the subtile-y word at path+6, ret 4
UNIT_STOP = 0x53B4B0            # scmd_unit_stop: message 0xD, 7 stack words

DIRECT_TYPES = (2, 4, 5)        # unit types whose coordinates are read directly
MASK = 0xFFFFFFFF
SENTINEL = 0x5A5A5A5A           # kept-register sentinels (the function restores them)
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED

CALL_LIMIT = 2000               # the function itself has no loops; slack for hook stubs

# call() leaves the return word below the two stack words, so RET 8 must end
# with ESP twelve bytes above it: the answer popped and both arguments gone.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 - 8


class CaseFailure(Exception):
    pass


def build(machine, case):
    """The unit struct in fresh memory (and its path struct), so game.exe's own
    reads see the case; returns the addresses for the untouched-after check."""
    unit = machine.alloc(0xC0)
    machine.w32(unit, case["u_type"] & MASK)
    machine.w32(unit + 0xC, case["u_c"] & MASK)
    machine.mu.mem_write(unit + 0xB0, bytes([case["u_byte"] & 0xFF]))
    path = machine.alloc(0x20) if case["has_path"] else None
    if path is not None:
        machine.w32(unit + 0x2C, path)
        machine.w32(path + 0xC, case["p_x"] & MASK)
        machine.w32(path + 0x10, case["p_y"] & MASK)
    else:
        machine.w32(unit + 0x2C, 0)
    return {"unit": unit, "path": path}


class Rig:
    """Hooks every callee; each hook records its registers and stack words."""

    def __init__(self, machine):
        self.events = []
        self.life_ret = 0       # the answers of the case in flight
        self.x_ret = 0
        self.y_ret = 0
        self.stop_ret = 0
        machine.hook(LIFE_PCT, self.life, 1)
        machine.hook(PATH_GET_X, self.get_x, 1)
        machine.hook(PATH_GET_Y, self.get_y, 1)
        machine.hook(UNIT_STOP, self.unit_stop, 7)

    def life(self, machine):
        self.events.append(("life", machine.mu.reg_read(UC_X86_REG_EAX),
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.life_ret

    def get_x(self, machine):
        self.events.append(("coord_x", machine.arg(0)))
        return self.x_ret

    def get_y(self, machine):
        self.events.append(("coord_y", machine.arg(0)))
        return self.y_ret

    def unit_stop(self, machine):
        self.events.append((
            "unit_stop", machine.mu.reg_read(UC_X86_REG_ECX),
            machine.mu.reg_read(UC_X86_REG_EDX),
            machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3),
            machine.arg(4), machine.arg(5), machine.arg(6)))
        return self.stop_ret


def parse(case, mutation=None):
    """The events and the final EAX; every case runs the full sequence. The
    table words come from the loaded image (verify reads them into the case)."""
    client = case["client"] & MASK
    index = case["index"] & MASK
    unit_ptr = case["unit_ptr"]
    path_ptr = case["path_ptr"]
    u_byte = case["u_byte"] & 0xFF
    direct = (case["u_type"] & MASK) in DIRECT_TYPES
    if mutation == "type_branch_inverted":
        direct = not direct

    ecx_in = case["ecx_in"] & MASK
    byte_word = u_byte if mutation != "unit_byte_stripped" else 0
    life_low = case["life_ret"] & 0xFF
    if mutation == "life_byte_zeroed":
        life_low = 0
    # MOV CL,[unit+0xb0] ran before the call, so ECX already carries that byte
    events = [("life", (index * 3) & MASK,
               (ecx_in & 0xFFFFFF00) | byte_word, unit_ptr, unit_ptr)]

    table_word = case["table"]
    if mutation == "table_word_is_handler":
        table_word = case["handler"]
    x_coord, y_coord = 0, 0                      # a null path leaves both at 0
    if direct:
        x_coord, y_coord = case["p_x"], case["p_y"]
        if mutation == "coords_swapped":
            x_coord, y_coord = y_coord, x_coord
    elif case["has_path"]:
        events.append(("coord_y", path_ptr))
        events.append(("coord_x", path_ptr))
        x_coord, y_coord = case["x_ret"], case["y_ret"]
        if mutation == "coords_swapped":
            x_coord, y_coord = y_coord, x_coord
    elif mutation == "null_path_calls_getters":
        # the plant: the getters run even though [unit+0x2c] is null
        events.append(("coord_y", 0))
        events.append(("coord_x", 0))
        x_coord, y_coord = case["y_ret"], case["x_ret"]

    unit_c_word = case["u_c"] & MASK
    if mutation == "unit_c_word_wrong":
        unit_c_word = 0
    # the stored byte replaces only the low byte of the index word; with the
    # store unmodelled the whole index word goes through instead
    life_word = index & MASK if mutation == "life_not_stored" \
        else (index & 0xFFFFFF00) | life_low
    x_word, y_word = x_coord, y_coord
    if mutation == "stop_args_swapped":
        x_word, y_word = y_word, x_word

    events.append((
        "unit_stop", client, (ecx_in & 0xFFFFFF00) | 0xD,
        0, unit_c_word, table_word & MASK, x_word & MASK, y_word & MASK,
        (ecx_in & 0xFFFFFF00) | byte_word, life_word))
    eax = case["stop_ret"] & MASK
    if mutation == "final_answer_zeroed":
        eax = 0
    return events, eax


def fixed_cases():
    """Both coordinate paths, the null path and every slot mix: distinct
    coordinates, low bytes that differ from the index's, and answers no zero
    mutant can imitate."""
    base = {
        "client": 0x12345678, "ecx_in": 0xCE0CE0CE, "u_c": 0x42424242,
        "has_path": True, "p_x": 0xAAAA, "p_y": 0xBBBB,
        "x_ret": 0x11, "y_ret": 0x99,
    }
    return [
        dict(base, index=4, u_type=2, u_byte=3, life_ret=0x37, stop_ret=0xC0FFEE),
        dict(base, index=9, u_type=0, has_path=False, u_byte=0xFF,
             life_ret=2, u_c=9, stop_ret=7),
        dict(base, index=17, u_type=1, u_byte=0x80, p_x=0, p_y=0,
             life_ret=0x1A0, stop_ret=0),
        dict(base, index=0, u_type=5, u_c=MASK, u_byte=0x7F, life_ret=1,
             x_ret=MASK, y_ret=1, stop_ret=MASK, p_x=0xDEAD, p_y=0xBEEF),
    ]


def random_case(rng):
    type_pool = [0, 1, 2, 3, 4, 5, 7, rng.getrandbits(32)]
    small = [0, 1, 2, 0x7F, 0x80, 0xFF]
    u_type = rng.choice(type_pool)
    return {
        "client": rng.choice([rng.getrandbits(24) | 0xE0000000, rng.getrandbits(32)]),
        "ecx_in": rng.choice([rng.getrandbits(24) | 0xACE00000, rng.getrandbits(32)]),
        "index": rng.randrange(0, 24),
        "u_type": u_type,
        # a direct-read type always dereferences [unit+0x2c], so it needs the path
        "has_path": True if u_type in DIRECT_TYPES else rng.random() < 0.75,
        "p_x": rng.choice(small + [rng.getrandbits(32)]),
        "p_y": rng.choice(small + [rng.getrandbits(32)]),
        "x_ret": rng.choice(small + [rng.getrandbits(16) | 0x10000]),
        "y_ret": rng.choice(small + [rng.getrandbits(16)]),
        "u_c": rng.choice([0, 1, MASK, rng.getrandbits(32)]),
        "u_byte": rng.choice(small),
        "life_ret": rng.choice([0, 1, 0xFF, 0x1A0, rng.getrandbits(32)]),
        "stop_ret": rng.choice([rng.getrandbits(32), 1, MASK ^ 1]),
    }


def describe(case):
    return (f"client={case['client'] & MASK:#x} idx={case['index'] & MASK}"
            f" type={case['u_type'] & MASK:#x} path={bool(case['has_path'])}")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    blocks = build(machine, case)
    index = case["index"] & MASK
    # the row's words ride along on an enriched copy: game.exe reads them from
    # the image, so the model gets what the loaded table holds
    enriched = dict(
        case,
        unit_ptr=blocks["unit"], path_ptr=blocks["path"],
        table=machine.r32((ROW_BASE + 4 + 12 * index) & MASK),
        handler=machine.r32((ROW_BASE + 12 * index) & MASK),
    )
    rig.events = []
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax = parse(enriched, mutation)
    rig.life_ret = case["life_ret"] & MASK
    rig.x_ret = case["x_ret"] & MASK
    rig.y_ret = case["y_ret"] & MASK
    rig.stop_ret = case["stop_ret"] & MASK
    eax = machine.call(FUNC, case["client"], case["index"],
                       ecx=case["ecx_in"], edx=blocks["unit"],
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP},
                       limit=CALL_LIMIT)
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    # the client word survives in ECX (the fastcall input is long gone)
    ecx_after = machine.mu.reg_read(UC_X86_REG_ECX)
    if ecx_after != case["client"] & MASK:
        raise CaseFailure(f"{label}: ECX {ecx_after:#x}, want the client word")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != ENTRY_SP + 4 + 8:
        raise CaseFailure(f"{label}: ESP {sp:#x}, RET 8 wants {ENTRY_SP + 12:#x}")
    # game.exe reads the unit and its path but writes neither
    unit = blocks["unit"]
    if machine.r32(unit) != case["u_type"] & MASK or \
            machine.r32(unit + 0xC) != case["u_c"] & MASK:
        raise CaseFailure(f"{label}: the unit struct changed")
    if blocks["path"] is not None and (
            machine.r32(blocks["path"] + 0xC) != case["p_x"] & MASK or
            machine.r32(blocks["path"] + 0x10) != case["p_y"] & MASK):
        raise CaseFailure(f"{label}: the path struct changed")


CLAIMS = (
    "table_word_is_handler",
    "life_not_stored",
    "life_byte_zeroed",
    "unit_byte_stripped",
    "type_branch_inverted",
    "coords_swapped",
    "null_path_calls_getters",
    "stop_args_swapped",
    "unit_c_word_wrong",
    "final_answer_zeroed",
)


def main():
    parser = argparse.ArgumentParser(description="the unit still-mode sender")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_mode_send_still")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()