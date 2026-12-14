# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00415a80 (sfile_resolve_path) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_resolve_path.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00415a80

FUN_00415a80 (`0x415a80..0x415af9`, ECX the name, EDI the output buffer and one
stack strip flag, `RET 0x4`) turns a filename into a path: when the folder
global `0x778f28` starts with a zero byte FUN_004158e0 fills it with the exe's
folder first; with the flag set and a cut available (FUN_004134d0 returns a
pointer to the name's last `\`, else 0) the name keeps the part after that
backslash. wsprintfA then writes "%s%s" (the string at `0x6ce200`) of folder and
final name into a stack buffer, and `_fullpath` canonicalizes that buffer into
EDI's 0x104-byte output; a security cookie is checked on the way out.

The callee ABIs come straight from the disassembly: FUN_004134d0 self-cleans
(`ret 8`), so its hook pops two words; wsprintfA and `_fullpath` are cdecl here
and the caller's single `ADD ESP, 0x1c` after both calls cleans all seven of
their dwords, so neither hook pops any.

## The oracle

Hooks replace every callee with a recorder: FUN_004158e0 (writes a marker into
the folder global), FUN_004134d0 (returns a scripted pointer or 0), the
wsprintfA import slot (formats folder+name into its buffer, so the formatted
bytes are observed) and `_fullpath` / `__security_check_cookie`. The output
buffer starts junk-filled so the fullpath write is visible.

Fixed cases: preset folder with a landing cut; empty folder without strip;
preset folder where the cut misses; flag off with a cut that must not run;
empty folder with a landing cut. Random cases vary the folder, the name, the
flag and the scripted cut pointer.

`--mutation-check` flips one expectation per defect; case 0 catches each alone:
`folder_gate_inverted`, `strip_helper_ignored`, `fmt_args_swapped`,
`name_off_by_one`, `fullpath_max_wrong`, `out_buffer_unmarked`,
`cookie_count_zero`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x415A80
FOLDER_HELPER = 0x4158E0         # fills the folder global; plain ret, no args
CUT_HELPER = 0x4134D0            # last-separator finder; self-cleans (ret 8)
FOLDER_GLOBAL = 0x778F28         # the exe-folder cache the function checks first
FORMAT_STRING = 0x6CE200         # "%s%s"
FULLPATH = 0x6867F7              # _fullpath(out, path, max); cdecl, caller cleans
SECURITY_CHECK = 0x681A48        # __security_check_cookie; a no-op recorder
SEP_CHAR = 0x5C
OUT_SIZE = 0x104
CALL_LIMIT = 2000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00415a80 on game.exe with every callee replaced by a recorder."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.wsprintf_addr = next(a for a, (n, _) in self.machine.slots.items() if n == "wsprintfA")
        self.cut_result = 0
        self.calls = []               # one record per case; see Rig.run_case

    def install(self):
        m = self.machine

        def fill(e):                  # the FUN_004158e0 stand-in: writes the marker folder
            self.calls.append("fill")
            payload = b"FILL\\"
            m.mu.mem_write(FOLDER_GLOBAL, payload + b"\x00" * (OUT_SIZE - len(payload)))
            return 0

        def cut(e):                   # the FUN_004134d0 stand-in: ret 8 pops both words
            self.calls.append(("cut", m.cstr(_u32(e.arg(0))), _u32(e.arg(1))))
            return self.cut_result

        def wprintf(e):               # wsprintfA(buf, fmt, folder, name); caller cleans it
            buf, fmt, folder, name = (_u32(e.arg(i)) for i in range(4))
            a, b = m.cstr(folder), m.cstr(name)
            text = (a or "") + (b or "")
            self.calls.append(("wprintf", buf, _u32(fmt), folder, name, text))
            m.mu.mem_write(buf, text.encode("latin-1") + b"\x00")
            return len(text)

        def fullpath(e):              # _fullpath(out, path, max); caller cleans all seven
            out, path, want = (_u32(e.arg(i)) for i in range(3))
            self.calls.append(("fullpath", out, path, want))
            m.mu.mem_write(out, b"CANON")
            return 1

        def cookie(e):                # __security_check_cookie; a no-op recorder
            self.calls.append("cookie")
            return 0

        m.hook(FOLDER_HELPER, fill, 0)
        m.hook(CUT_HELPER, cut, 2)    # ret 8: the stub pops string + separator itself
        m.slots[self.wsprintf_addr] = ("wsprintfA", lambda e: (wprintf(e), 0))
        m.hook(FULLPATH, fullpath, 0) # cdecl: the caller's ADD ESP, 0x1c cleans them
        m.hook(SECURITY_CHECK, cookie, 0)

    def run_case(self, case):
        """Set up one case, call the function and hand back its recorded calls."""
        m = self.machine
        self.calls.clear()
        name_ptr = m.put(case["name"] + b"\x00")
        if case["folder"] is None:
            m.mu.mem_write(FOLDER_GLOBAL, b"\x00" * OUT_SIZE)
        else:
            payload = case["folder"] + b"\x00" * (OUT_SIZE - len(case["folder"]))
            m.mu.mem_write(FOLDER_GLOBAL, payload[:OUT_SIZE])
        scratch_ptr, cut_ptr = 0, 0
        if case["scratch"] is not None:
            scratch_ptr = m.put(b"Z0" + case["scratch"] + b"\x00")
            cut_ptr = scratch_ptr + 2          # the backslash sits two bytes in
        self.cut_result = cut_ptr
        out = m.alloc(OUT_SIZE + 16, zero=False)
        m.mu.mem_write(out, b"\xCC" * (OUT_SIZE + 16))
        ret = m.call(FUNC, case["strip"], ecx=name_ptr, regs={"ecx": name_ptr, "edi": out}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.calls), name_ptr, scratch_ptr, cut_ptr, out, ret


def expectation(case):
    """The game's contract for one case; mutated copies feed --mutation-check."""
    empty_folder = case["folder"] is None
    folder_now = b"FILL\\" if empty_folder else case["folder"]
    strip_flag = int(bool(case["strip"]))          # the helper runs whenever the flag is set
    applied = bool(strip_flag) and case["scratch"] is not None   # the scripted cut returns a pointer
    final_name = case["scratch"].split(b"\\")[-1] if applied else case["name"]
    return {
        "fills_wanted": empty_folder,
        "cut_calls": strip_flag,
        "applied": applied,
        "folder_now": folder_now,
        "text": (folder_now + final_name).decode("latin-1", "replace"),
        "max_size": OUT_SIZE,
        "out_written": True,
        "cookies_wanted": 1,
    }


MUTATIONS = {   # one flipped expectation each; case 0 catches every one alone
    "folder_gate_inverted": lambda exp: {**exp, "fills_wanted": not exp["fills_wanted"]},
    "strip_helper_ignored": lambda exp: {**exp, "cut_calls": 0},
    "fmt_args_swapped": lambda exp: {**exp, "swap_pointers": True},
    "name_off_by_one": lambda exp: ({**exp, "text": exp["text"][1:], "shifted_name_ptr": True} if exp["applied"] else exp),
    "fullpath_max_wrong": lambda exp: {**exp, "max_size": 0x100},
    "out_buffer_unmarked": lambda exp: {**exp, "out_written": False},
    "cookie_count_zero": lambda exp: {**exp, "cookies_wanted": 0},
}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number], rng) if number < len(FIXED_CASES) else case_from(None, rng)
        exp = MUTATIONS[mutation](expectation(case)) if mutation else expectation(case)

        calls, name_ptr, _scratch_ptr, cut_ptr, out, _ = rig.run_case(case)
        problems = []

        fills = [c for c in calls if isinstance(c, str) and c == "fill"]
        if len(fills) != int(exp["fills_wanted"]):
            problems.append(f"{len(fills)} folder fills != expected {int(exp['fills_wanted'])}")

        cuts = [c for c in calls if isinstance(c, tuple) and c[0] == "cut"]
        if len(cuts) != exp["cut_calls"]:
            problems.append(f"{len(cuts)} cut calls != expected {exp['cut_calls']}")
        elif cuts:
            _, text, sep = cuts[0]
            if text != case["name"].decode("latin-1", "replace"):
                problems.append(f"cut input {text!r} != the name passed in")
            if sep != SEP_CHAR:
                problems.append(f"separator {sep:#x} != 0x{SEP_CHAR:x}")

        wps = [c for c in calls if isinstance(c, tuple) and c[0] == "wprintf"]
        if len(wps) != 1:
            problems.append(f"{len(wps)} wsprintfA calls != 1")
        else:
            _, _buf, fmt, folder_arg, name_arg, text = wps[0]
            if _u32(fmt) != FORMAT_STRING:
                problems.append(f"format {fmt:#x} != the string at {FORMAT_STRING:#x}")
            want_folder, want_name = FOLDER_GLOBAL, (cut_ptr + 1 if exp["applied"] else name_ptr)
            if exp.get("swap_pointers"):
                want_folder, want_name = want_name, want_folder
            if _u32(folder_arg) != want_folder:
                problems.append(f"folder argument {folder_arg:#x} != expected {want_folder:#x}")
            if _u32(name_arg) != want_name:
                problems.append(f"name argument {name_arg:#x} != expected {want_name:#x}")
            if text != exp["text"]:
                problems.append(f"wsprintfA formatted {text!r} != expected {exp['text']!r}")

        fps = [c for c in calls if isinstance(c, tuple) and c[0] == "fullpath"]
        if len(fps) != 1:
            problems.append(f"{len(fps)} _fullpath calls != 1")
        else:
            _, out_arg, path_arg, max_arg = fps[0]
            if _u32(out_arg) != _u32(out):
                problems.append(f"_fullpath out {out_arg:#x} != the EDI buffer")
            if _u32(max_arg) != exp["max_size"]:
                problems.append(f"_fullpath max {max_arg:#x} != expected {exp['max_size']:#x}")
            if not (0x400000 <= path_arg < 0x80000000) or rig.machine.cstr(path_arg) != exp["text"]:
                problems.append("_fullpath path does not hold the formatted string")

        written = rig.machine.read(out, len(b"CANON"))
        if (written == b"CANON") != exp["out_written"]:
            problems.append("the output buffer shows the fullpath write" if exp["out_written"] else "the output buffer was overwritten though the model says it is not")

        cookies = [c for c in calls if isinstance(c, str) and c == "cookie"]
        if len(cookies) != exp["cookies_wanted"]:
            problems.append(f"{len(cookies)} cookie checks != expected {exp['cookies_wanted']}")

        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


FIXED_CASES = [   # (folder seed, name, strip flag, scratch that gets a "Z0\\" prefix)
    (b"C:\\GAMES\\", b"mod\\data", 1, b"\\tail"),    # preset folder, cut lands: case 0's rich path
    (None, b"mod\\data", 0, None),                   # empty folder -> fill; no cut
    (b"C:\\GAMES\\", b"anything", 1, None),          # preset folder, cut misses (scripted 0)
    (b"C:\\GAMES\\", b"anything", 0, b"\\tail"),     # flag off: the cut must not run
    (None, b"x", 1, b"\\tail"),                      # empty folder and a landing cut together
]


def case_from(fixed, rng):
    if fixed is not None:
        return {"folder": fixed[0], "name": fixed[1], "strip": fixed[2], "scratch": fixed[3]}
    names = [b"mod\\data", b"unit_9.cfg", b"level", b"x"]
    folder = rng.choice((None, b"C:\\GAMES\\", b"RND%d\\" % rng.randrange(100)))
    return {
        "folder": folder,
        "name": names[rng.randrange(len(names))] + bytes(rng.randrange(256) for _ in range(rng.randrange(4))),
        "strip": rng.random() < 0.5,
        "scratch": None if rng.random() < 0.3 else b"\\tail%d" % rng.randrange(10),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()