# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004698d0's CMD\\<lang>\\default.key load against game.exe 1.14d
(docs/research/re/controls.md "The table": "1.14d's is version 0x24 /
size 0x466 and the header check (WS, 0x25, 0x47a) refuses it").

    .venv/bin/python controls_default_key.py [--exe /path/to/Game.exe]

Native FUN_004698d0 runs for real: its MPQ-copy length gate (exactly
0x47a bytes read), its header gate on whatever that reads (`WS`,
version 0x25, size 0x47a) and the save-dir fallback's own header gate,
and the static key table at `0x712220` it overwrites on success only.

Hooked (file I/O and logging, not this claim): FUN_00525260,
FUN_00406ba0 (the MPQ path's own format), FUN_00406960/FUN_004069b0/
FUN_004069a0 (MPQ open/read/close), FUN_006823fd (the save-dir path's
own format), FUN_004fac80/FUN_00517079 (save-dir open/read),
FUN_0040b430/FUN_0040b3c0 (an allocate-and-log and two log calls).

The real shipped `data\\local\\CMD\\ENG\\default.key` (read from the
repo's reference install's MPQs, not committed: LEGAL.md) is used
directly as one case, so this checks against the actual 1.14d file, not
a hand-typed guess at its header.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUN_LOAD = 0x4698D0
TABLE, TABLE_SIZE = 0x712220, 0x474       # the static key defaults FUN_004698d0 may overwrite
WANT_LEN = 0x47A                          # the exact byte count the MPQ-copy gate requires
GOOD_HEADER = b"WS" + (0x25).to_bytes(2, "little") + WANT_LEN.to_bytes(2, "little")


def real_shipped_file():
    """data\\local\\CMD\\ENG\\default.key from the reference install's MPQs."""
    data = emu.mpq_cache().read(r"data\local\CMD\ENG\default.key")
    if data is None:
        raise SystemExit("mpq-cat: data\\local\\CMD\\ENG\\default.key not found (check D2_MPQ_DIR)")
    return data


class Harness:
    def __init__(self, exe=None):
        e = self.e = emu.Emu(exe)
        self.log = []
        self.mpq_open_ok = False
        self.mpq_content = b""
        self.savedir_open_ok = False
        self.savedir_content = None
        self._install_hooks()

    def _install_hooks(self):
        e, log = self.e, self.log

        def edx():
            return e.mu.reg_read(emu.UC_X86_REG_EDX)

        e.hook(0x525260, lambda h: 0, 2)
        e.hook(0x406BA0, lambda h: (e.mu.mem_write(e.mu.reg_read(emu.UC_X86_REG_ECX), b"X\0"), 0)[1], 0)
        e.hook(0x406960, lambda h: log.append(("mpq_open",)) or (1 if self.mpq_open_ok else -1), 5)

        def mpq_read(h):
            requested, out_ptr = h.arg(0), h.arg(1)
            content = self.mpq_content
            n = min(len(content), requested)
            e.mu.mem_write(edx(), content[:n])
            e.w32(out_ptr, n)
            log.append(("mpq_read", requested, n))
            return 1

        e.hook(0x4069B0, mpq_read, 3)
        e.hook(0x4069A0, lambda h: log.append(("mpq_close",)) or 0, 0)
        e.hook(0x6823FD, lambda h: 0, 0)
        e.hook(0x4FAC80, lambda h: log.append(("savedir_open",)) or (1 if self.savedir_open_ok else 0), 3)

        def savedir_read(h):
            log.append(("savedir_read",))
            if self.savedir_content is None:
                return 0
            buf = e.put(self.savedir_content)
            return buf

        e.hook(0x517079, savedir_read, 0)
        e.hook(0x40B430, lambda h: e.alloc(0x47A), 0)
        e.hook(0x40B3C0, lambda h: log.append(("rejected" if h.arg(0) in (0x531,) else "accepted",)) or 0, 0)

    def table_bytes(self):
        return self.e.read(TABLE, TABLE_SIZE)

    def run(self, *, mpq_open_ok=False, mpq_content=b"", savedir_open_ok=False, savedir_content=None):
        self.log.clear()
        self.mpq_open_ok, self.mpq_content = mpq_open_ok, mpq_content
        self.savedir_open_ok, self.savedir_content = savedir_open_ok, savedir_content
        before = self.table_bytes()
        self.e.call(FUN_LOAD, 1, limit=400000)
        after = self.table_bytes()
        return self.log, before, after


def check(exe):
    """FUN_004698d0's gates: no file, the real shipped file, a size-correct wrong
    header, and a genuinely correct file; returns the case count."""
    real = real_shipped_file()
    if len(real) != 0x466 or real[:6] != bytes([0x57, 0x53]) + (0x24).to_bytes(2, "little") + (0x466).to_bytes(2, "little"):
        raise AssertionError(f"the reference install's default.key changed shape: "
                              f"len {len(real):#x}, header {real[:6].hex()}")

    h = Harness(exe)

    log, before, after = h.run(mpq_open_ok=False, savedir_open_ok=False)
    if before != after:
        raise AssertionError("no file anywhere: the static key defaults must stay untouched")
    if not any(e[0] == "savedir_read" for e in log):
        raise AssertionError(f"a failed MPQ open must still try the save dir: {log}")

    log, before, after = h.run(mpq_open_ok=True, mpq_content=real, savedir_open_ok=False)
    if before != after:
        raise AssertionError("the real shipped file: the static key defaults must stay untouched")
    read = [e for e in log if e[0] == "mpq_read"]
    if len(read) != 1 or read[0][2] != len(real) or read[0][2] == WANT_LEN:
        raise AssertionError(f"the real file must read its own {len(real):#x} bytes, "
                              f"short of the {WANT_LEN:#x} the length gate wants: {log}")
    if not any(e[0] == "savedir_open" for e in log):
        raise AssertionError(f"a short MPQ read must fall back to the save dir: {log}")

    padded = real[:6] + bytes(WANT_LEN - 6)   # the real file's own header, padded out to the exact length
    log, before, after = h.run(mpq_open_ok=True, mpq_content=padded, savedir_open_ok=False)
    if before != after:
        raise AssertionError("the real header at the exact length: the defaults must stay untouched")
    if any(e[0] == "savedir_open" for e in log):
        raise AssertionError(f"an exact-length MPQ read must not also try the save dir: {log}")
    if not any(e[0] == "rejected" for e in log):
        raise AssertionError(f"the real file's version (0x24, not 0x25) must be refused: {log}")

    body = bytes(i % 256 for i in range(WANT_LEN - 6))   # a distinctive, checkable body
    good = GOOD_HEADER + body
    log, before, after = h.run(mpq_open_ok=True, mpq_content=good)
    if before == after:
        raise AssertionError(f"a correct header and length must replace the defaults: {log}")
    if after != good[6:]:
        raise AssertionError("a correct file's body must land in the table verbatim")
    if not any(e[0] == "accepted" for e in log):
        raise AssertionError(f"a correct file must log its acceptance: {log}")

    other_body = bytes((i * 7 + 3) % 256 for i in range(WANT_LEN - 6))
    other_good = GOOD_HEADER + other_body
    h2 = Harness(exe)
    log, before, after = h2.run(mpq_open_ok=False, savedir_open_ok=True, savedir_content=other_good)
    if before == after or after != other_good[6:]:
        raise AssertionError(f"a correct save-dir file must replace the defaults too: {log}")
    return 5


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "Game.exe")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires the repo's reference game.exe 1.14d")
    print(f"ok: {check(str(args.exe))} default.key load cases (FUN_004698d0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
