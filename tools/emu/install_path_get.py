# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00406ba0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python install_path_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00406ba0

`FUN_00406ba0` (0x406ba0..0x406c3a, bare `RET`, two saved registers), the
install path resolver (`install_path_get`, unnamed-frontier.md):

    PUSH ESI ; PUSH EDI ; MOV EDI,EDX (the size) ; PUSH EDI ; MOV ESI,ECX (the buffer)
    PUSH ESI ; PUSH 0x0 ; PUSH "InstallPath" (0x6ccaa0) ; PUSH "Diablo II" (0x6cc8b8)
    CALL 0x414e50                    ; registry read
    TEST EAX,EAX ; JNZ keep
    MOV byte ptr [ESI],AL            ; miss: the buffer's first byte is zeroed
    keep:
    PUSH ESI ; CALL [GetFileAttributesA]   ; 0x6cc1b0
    CMP EAX,-1 ; JNZ checked
    MOV byte ptr [ESI],0x0 ; JMP module   ; the registry path does not exist
    checked: CMP byte ptr [ESI],0x0 ; JNZ append   ; a non-empty path is kept
    module:                              ; the module's folder
    PUSH EDI ; PUSH ESI ; PUSH 0x0 ; CALL [GetModuleFileNameA]  ; 0x6cc1bc
    TEST EAX,EAX ; JZ zero              ; failure: 0
    CMP EAX,EDI ; JZ zero               ; the buffer filled exactly: 0
    PUSH 0x5c ; PUSH ESI ; CALL 0x4134d0        ; the last '\' (strrchr, real)
    TEST EAX,EAX ; JZ saved
    MOV byte ptr [EAX+0x1],0x0         ; the byte past the backslash is zeroed,
                                       ; so the folder keeps its backslash
    saved:
    PUSH ESI ; PUSH 0x0 ; PUSH "InstallPath" ; PUSH "Diablo II"
    CALL 0x415070                    ; registry write-back
    append:
    TEST EDI,EDI ; JZ zero           ; no size: 0
    PUSH ESI ; CALL 0x413750         ; strlen (real)
    TEST EAX,EAX ; JBE room
    CMP byte ptr [EAX+ESI-0x1],0x5c ; JZ one     ; already ends with '\'
    room:
    LEA ECX,[EAX+0x1] ; CMP ECX,EDI ; JZ zero    ; no room for '\' + NUL
    MOV byte ptr [EAX+ESI],0x5c ; MOV byte ptr [EAX+ESI+0x1],0x0
    one: POP EDI ; MOV EAX,0x1 ; POP ESI ; RET
    zero: POP EDI ; XOR EAX,EAX ; POP ESI ; RET

So ECX is the output buffer and EDX its size; the registry's
`Diablo II\InstallPath` is read first, and a path that exists
(GetFileAttributesA other than -1) and is non-empty is kept. Otherwise
GetModuleFileNameA fills the buffer (0 on failure or an exact fill), the
text up to and including its last backslash replaces it, that is written
back to the registry, and then a trailing backslash is added when there is
room. The
answer is 1 when the buffer ends up a folder path, 0 otherwise. XrefsTo
0x406ba0 on 2026-12-16 lists six calls: FUN_00406040 (0x40615e),
FUN_00408f20 (0x408f56), FUN_004fac90 (0x4faca5), FUN_00482ef0 (0x483001),
FUN_00469780 (0x469829) and d2d_keyconfig_defaults (0x4698fb).

The registry pair (0x414e50 read, 0x415070 write) is hooked: the read
handler lays the case's registry path in the buffer and answers the buffer
pointer (0 on a miss), the write handler records its words. The two import
slots are re-slotted: GetFileAttributesA answers -1 for an empty buffer and
the case's attribute otherwise, GetModuleFileNameA lays the case's module
path (or fails / fills exactly, as the case asks). `FUN_004134d0` (strrchr)
and `FUN_00413750` (strlen) run for real (checked 2026-12-16). Observables:
EAX, the buffer window (sentinel outside what the code writes) and the
registry-write record. `--mutation-check` plants one defect at a time in
the model, or in the compared answers.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x406BA0
MASK = 0xFFFFFFFF
CALL_LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
REG_READ = 0x414E50
REG_WRITE = 0x415070
IAT_ATTRS = 0x6CC1B0
IAT_MODNAME = 0x6CC1BC
SENTINEL = 0x5A
WINDOW = 0x120
KEY = b"Diablo II"
VALUE = b"InstallPath"


def model(reg_hit, reg_path, attrs, mod_mode, mod_path, out_size,
          mutation=None):
    """What the disassembly says the case answers, with one defect planted.
    Returns (eax, window bytes, registry-write records)."""
    win = bytearray([SENTINEL]) * WINDOW
    writes = []
    s = b""
    if reg_hit:
        s = reg_path
        win[0:len(s) + 1] = s + b"\0"
    else:
        win[0] = 0 if mutation != "reg_miss_no_clear" else SENTINEL
    attr = 0xFFFFFFFF if s == b"" else attrs
    keep = (attr != 0xFFFFFFFF) and (s != b"")
    if mutation == "attr_ignored":
        keep = s != b""
    if not keep:
        if mod_mode == "fail":
            return (1 if mutation == "mod_fail_one" else 0), bytes(win), writes
        if mod_mode == "exact":
            cut = mod_path[:max(out_size - 1, 0)]
            win[0:len(cut) + 1] = cut + b"\0"
            if mutation != "mod_trunc_ok":
                return 0, bytes(win), writes
            s = cut
        else:
            win[0:len(mod_path) + 1] = mod_path + b"\0"
            s = mod_path
            if len(mod_path) == out_size:
                return 0, bytes(win), writes   # the length reads as an exact fill
        idx = s.rfind(b"\\")
        if idx >= 0 and mutation != "cut_off":
            win[idx + 1] = 0
            s = s[:idx + 1]
        writes.append((KEY, VALUE, s))
        if mutation == "reg_write_missing":
            writes = []
    if out_size == 0 and mutation != "size_zero_pass":
        return 0, bytes(win), writes
    if len(s) > 0 and s[-1] == 0x5C and mutation != "trailing_dup":
        return 1, bytes(win), writes
    if len(s) + 1 == out_size and mutation != "room_check_off":
        return 0, bytes(win), writes
    win[len(s)] = 0x5C
    if mutation != "append_nul_missing":
        win[len(s) + 1] = 0
    return 1, bytes(win), writes


class Rig:
    """One emulator; the registry pair is hooked, the two import slots are
    re-slotted, and each case primes them before the call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.reg_hit = False
        self.reg_path = b""
        self.attrs = 0
        self.mod_mode = "ok"
        self.mod_path = b""
        self.writes = []
        m = self.machine
        m.hook(REG_READ, self._reg_read, 5)
        m.hook(REG_WRITE, self._reg_write, 4)
        m.slots[m.r32(IAT_ATTRS)] = ("GetFileAttributesA", self._attrs)
        m.slots[m.r32(IAT_MODNAME)] = ("GetModuleFileNameA", self._modname)

    def _reg_read(self, e):
        buf = e.arg(3)
        if self.reg_hit:
            e.mu.mem_write(buf, self.reg_path + b"\0")
            return buf
        return 0

    def _reg_write(self, e):
        self.writes.append((e.cstr(e.arg(0)).encode("latin-1"),
                            e.cstr(e.arg(1)).encode("latin-1"),
                            e.cstr(e.arg(3)).encode("latin-1")))
        return 1

    def _attrs(self, e):
        buf = e.arg(0)
        if self.machine.read(buf, 1)[0] == 0:
            return 0xFFFFFFFF, 1
        return self.attrs, 1

    def _modname(self, e):
        buf, size = e.arg(1), e.arg(2)
        if self.mod_mode == "fail":
            return 0, 3
        if self.mod_mode == "exact":
            cut = self.mod_path[:max(size - 1, 0)]
            self.machine.mu.mem_write(buf, cut + b"\0")
            return size, 3
        self.machine.mu.mem_write(buf, self.mod_path + b"\0")
        return len(self.mod_path), 3

    def run(self, case):
        """(reg_hit, reg_path, attrs, mod_mode, mod_path, out_size): call and
        return EAX, the buffer window and the registry-write records."""
        reg_hit, reg_path, attrs, mod_mode, mod_path, out_size = case
        machine = self.machine
        out = machine.alloc(WINDOW + 0x20)
        machine.mu.mem_write(out, bytes([SENTINEL]) * (WINDOW + 0x20))
        self.reg_hit = reg_hit
        self.reg_path = reg_path
        self.attrs = attrs
        self.mod_mode = mod_mode
        self.mod_path = mod_path
        self.writes = []
        answer = machine.call(FUNC, ecx=out, edx=out_size, limit=CALL_LIMIT)
        return {"eax": answer & MASK,
                "window": bytes(machine.read(out, WINDOW)),
                "writes": list(self.writes)}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


CHECK_MUTATIONS = ("eax_off", "window_corrupt", "reg_write_missing")

MUTATIONS = (
    "attr_ignored",
    "mod_fail_one",
    "mod_trunc_ok",
    "cut_off",
    "trailing_dup",
    "room_check_off",
    "size_zero_pass",
    "reg_miss_no_clear",
    "append_nul_missing",
    "eax_off",
    "window_corrupt",
    "reg_write_missing",
)


def fixed_cases():
    """The twelve hand-picked cases: the registry path kept as is and needing
    a backslash, the attribute refusal, the module folder with and without a
    backslash, the failure and exact-fill modes, the empty registry string,
    the zero size and the no-room edge."""
    return [
        (True, b"C:\\d2", 0x10, "ok", b"irrelevant", 0x104),   # kept, appended
        (True, b"C:\\d2\\", 0x10, "ok", b"irrelevant", 0x104),  # already ends
        (False, b"", 0x0, "ok", b"C:\\game.exe", 0x104),        # module folder
        (True, b"X:\\y", 0xFFFFFFFF, "ok", b"D:\\z.exe", 0x104),  # attr refusal
        (False, b"", 0x0, "fail", b"", 0x104),                  # no module
        (False, b"", 0x0, "exact", b"C:\\VeryLongModulePath.exe", 8),  # exact fill
        (True, b"", 0x10, "ok", b"M.exe", 0x104),               # empty registry
        (True, b"Z:\\", 0x10, "ok", b"x", 4),                   # kept, ends
        (False, b"", 0x0, "ok", b"AB\\CD\\ef", 6),              # cut keeps "AB\CD\"
        (False, b"", 0x0, "ok", b"noBS", 0x104),                # folder, no backslash
        (True, b"Q", 0x20000000, "ok", b"y", 0),                # zero size
        (True, b"C:\\d2", 0x10, "ok", b"x", 6),                 # no room for the backslash
    ]


def random_case(rng):
    reg_hit = rng.random() < 0.5
    reg_path = rng.choice([b"", b"C:\\d2", b"C:\\d2\\", b"X:\\y", b"Q",
                           b"deep\\folder\\path"])
    attrs = rng.choice([0x10, 0x40, 0x20000000])
    mod_mode = rng.choice(["ok", "ok", "ok", "fail", "exact"])
    mod_path = rng.choice([b"C:\\game.exe", b"M.exe", b"noBS", b"P\\",
                           b"AB\\CD\\ef", b"trail\\", b"a\\b\\c\\d.exe"])
    out_size = rng.choice([0x104, 8, 6, 4, 3, 0])
    if mod_mode == "exact":
        out_size = rng.choice([2, 3, 4])
        while len(mod_path) <= out_size:
            mod_path = mod_path + b"x"
    return (reg_hit, reg_path, attrs, mod_mode, mod_path, out_size)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        reg_hit, reg_path, attrs, mod_mode, mod_path, out_size = case
        bent = None if mutation in CHECK_MUTATIONS else mutation
        eax, window, writes = model(reg_hit, reg_path, attrs, mod_mode,
                                    mod_path, out_size, bent)
        want = {"eax": eax, "window": window, "writes": writes}
        if mutation == "eax_off":
            want["eax"] ^= 1
        elif mutation == "window_corrupt":
            bad = bytearray(want["window"])
            bad[0] ^= 0xFF
            want["window"] = bytes(bad)
        elif mutation == "reg_write_missing":
            want["writes"] = []
        for key in ("eax", "window", "writes"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} install_path_get")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()