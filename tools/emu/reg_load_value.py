# SPDX-License-Identifier: GPL-3.0-or-later
"""Storm's registry value loader FUN_00414b00 on game.exe 1.14d, against a model.

Run: uv run python reg_load_value.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_00414b00

A 362-byte custom-convention Storm helper (called by FUN_00414de0, FUN_00414e50
and FUN_00414f10):
  * Registers: ECX = type_out, EDX = data_buf, EBX = value_name, ESI = size_inout.
  * Stack (`ret 0xc`): [ebp+8] = subkey, [ebp+0xc] = flags, [ebp+0x10] = buf_size.
  * Zeroes *ESI, sets default error 0x3f3 (ERROR_CANTOPEN), builds a 0x104-byte
    key path: unless flags & 0x10, prefixes `Software\\Blizzard Entertainment\\`
    (or `Software\\Battle.net\\` when flags & 2) via FUN_00414930, then appends
    subkey via FUN_00413800.
  * Unless flags & 4, opens HKCU (0x80000001) with KEY_READ (0x20019), sets
    *ESI = buf_size, calls RegQueryValueExA, and closes the handle.
  * On open/query failure (or when flags & 4), unless flags & 1, tries the same
    sequence under HKLM (0x80000002).
  * Returns 1 on query success; otherwise calls SetLastError(err) and returns 0.

FUN_00414930 and FUN_00413800 run natively inside game.exe; only the four Win32
IAT imports (RegOpenKeyExA, RegQueryValueExA, RegCloseKey, SetLastError) are
backed by an in-memory registry stub. `--mutation-check` plants defects in the
model and requires each to be caught. Checks game.exe only: d2d keeps settings
in d2d.cfg.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
REG_LOAD_VALUE = 0x414b00
HKCU = 0x80000001
HKLM = 0x80000002
KEY_READ = 0x20019
ERROR_FILE_NOT_FOUND = 2
ERROR_MORE_DATA = 234
ERROR_CANTOPEN = 0x3f3
MAX_KEY = 0x104
PREFIX_BLIZZ = "Software\\Blizzard Entertainment\\"
PREFIX_BNET = "Software\\Battle.net\\"


class FakeRegistry:
    """In-memory two-hive registry backing the Win32 IAT stubs."""

    def __init__(self, entries, open_errors=None, query_errors=None):
        # entries: {(hive, key, value_name): (reg_type, bytes)}
        self.entries = entries
        self.open_errors = open_errors or {}
        self.query_errors = query_errors or {}
        self.handles = {}
        self.next_handle = 0x1000
        self.opened = []
        self.closed = []
        self.last_error = None


def build_key(subkey, flags, mutation=None):
    prefix = ""
    raw = bool(flags & 0x10)
    if mutation == "ignore_raw_flag":
        raw = False
    if not raw:
        use_bnet = bool(flags & 2)
        if mutation == "ignore_bnet_flag":
            use_bnet = False
        prefix = PREFIX_BNET if use_bnet else PREFIX_BLIZZ
    full = prefix + subkey
    return full[: MAX_KEY - 1]


def model_run(entries, open_errors, query_errors, subkey, value_name, flags, buf_size, mutation=None):
    key = build_key(subkey, flags, mutation)
    err = ERROR_CANTOPEN
    if mutation == "wrong_default_error":
        err = ERROR_FILE_NOT_FOUND
    out_size = 0
    out_type = None
    out_data = None
    opened_hives = []

    def try_hive(hive):
        nonlocal err, out_size, out_type, out_data
        opened_hives.append((hive, key))
        open_err = open_errors.get((hive, key))
        if open_err is not None:
            err = open_err
            return False
        has_key = any(h == hive and k == key for (h, k, _) in entries) or any(
            h == hive and k == key for (h, k, _) in query_errors
        )
        if not has_key:
            err = ERROR_FILE_NOT_FOUND
            return False
        out_size = buf_size
        q_err = query_errors.get((hive, key, value_name))
        if q_err is not None:
            err = q_err
            return False
        entry = entries.get((hive, key, value_name))
        if entry is None:
            err = ERROR_FILE_NOT_FOUND
            return False
        reg_type, payload = entry
        if len(payload) > buf_size:
            out_size = len(payload)
            err = ERROR_MORE_DATA
            return False
        out_type = reg_type
        out_size = len(payload)
        out_data = payload
        err = 0
        return True

    skip_hkcu = bool(flags & 4)
    skip_hklm = bool(flags & 1)
    if mutation == "ignore_skip_hkcu":
        skip_hkcu = False
    if mutation == "ignore_skip_hklm":
        skip_hklm = False
    if mutation == "swap_hives":
        first, second = (HKLM, skip_hklm), (HKCU, skip_hkcu)
    else:
        first, second = (HKCU, skip_hkcu), (HKLM, skip_hklm)

    succeeded = False
    if not first[1]:
        succeeded = try_hive(first[0])
    if not succeeded and not second[1]:
        if mutation != "no_hklm_fallback":
            succeeded = try_hive(second[0])

    if succeeded:
        return (1, out_type, out_size, out_data, None, opened_hives)
    return (0, None, out_size, None, err, opened_hives)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.reg = FakeRegistry({})
        self.subkey_buf = self.machine.alloc(0x200)
        self.valname_buf = self.machine.alloc(0x200)
        self.type_out = self.machine.alloc(4)
        self.size_inout = self.machine.alloc(4)
        self.data_buf = self.machine.alloc(0x200)
        self._install_stubs()

    def _install_stubs(self):
        overrides = {
            "RegOpenKeyExA": self._open_key,
            "RegQueryValueExA": self._query_value,
            "RegCloseKey": self._close_key,
            "SetLastError": self._set_last_error,
        }
        found = set()
        for addr, (name, _) in list(self.machine.slots.items()):
            if name in overrides:
                self.machine.slots[addr] = (name, overrides[name])
                found.add(name)
        missing = set(overrides) - found
        if missing:
            raise SystemExit(f"missing IAT imports: {sorted(missing)}")

    def _open_key(self, e):
        hive = e.arg(0)
        subkey = e.cstr(e.arg(1))
        options = e.arg(2)
        sam = e.arg(3)
        phk = e.arg(4)
        if options != 0 or sam != KEY_READ:
            raise SystemExit(f"unexpected RegOpenKeyExA options={options:#x} sam={sam:#x}")
        self.reg.opened.append((hive, subkey))
        open_err = self.reg.open_errors.get((hive, subkey))
        if open_err is not None:
            return open_err, 5
        has_key = any(h == hive and k == subkey for (h, k, _) in self.reg.entries) or any(
            h == hive and k == subkey for (h, k, _) in self.reg.query_errors
        )
        if not has_key:
            return ERROR_FILE_NOT_FOUND, 5
        handle = self.reg.next_handle
        self.reg.next_handle += 4
        self.reg.handles[handle] = (hive, subkey)
        e.w32(phk, handle)
        return 0, 5

    def _query_value(self, e):
        handle = e.arg(0)
        val_name = e.cstr(e.arg(1))
        reserved = e.arg(2)
        ptype = e.arg(3)
        pdata = e.arg(4)
        psize = e.arg(5)
        if reserved != 0:
            raise SystemExit(f"unexpected RegQueryValueExA reserved={reserved:#x}")
        hive, subkey = self.reg.handles[handle]
        q_err = self.reg.query_errors.get((hive, subkey, val_name))
        if q_err is not None:
            return q_err, 6
        entry = self.reg.entries.get((hive, subkey, val_name))
        if entry is None:
            return ERROR_FILE_NOT_FOUND, 6
        reg_type, payload = entry
        cap = e.r32(psize)
        if len(payload) > cap:
            e.w32(psize, len(payload))
            return ERROR_MORE_DATA, 6
        if ptype:
            e.w32(ptype, reg_type)
        if pdata and payload:
            e.mu.mem_write(pdata, payload)
        e.w32(psize, len(payload))
        return 0, 6

    def _close_key(self, e):
        handle = e.arg(0)
        if handle not in self.reg.handles:
            raise SystemExit(f"RegCloseKey on unknown handle {handle:#x}")
        del self.reg.handles[handle]
        self.reg.closed.append(handle)
        return 0, 1

    def _set_last_error(self, e):
        self.reg.last_error = e.arg(0)
        return 0, 1

    def run(self, entries, open_errors, query_errors, subkey, value_name, flags, buf_size):
        m = self.machine
        self.reg = FakeRegistry(entries, open_errors, query_errors)
        m.mu.mem_write(self.subkey_buf, subkey.encode("latin-1") + b"\0")
        m.mu.mem_write(self.valname_buf, value_name.encode("latin-1") + b"\0")
        m.w32(self.type_out, 0xDEADBEEF)
        m.w32(self.size_inout, 0xCAFEBABE)
        m.mu.mem_write(self.data_buf, b"\xAA" * max(buf_size, 16))
        ret = m.call(
            REG_LOAD_VALUE,
            self.subkey_buf,
            flags,
            buf_size,
            ecx=self.type_out,
            edx=self.data_buf,
            regs={"ebx": self.valname_buf, "esi": self.size_inout},
            limit=100_000,
        )
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_00414b00 did not return within budget")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(f"FUN_00414b00 left stack dirty: {esp:08x} (want {self.base:08x})")
        if self.reg.handles:
            raise SystemExit(f"FUN_00414b00 leaked handles: {self.reg.handles}")
        out_size = m.r32(self.size_inout)
        if ret == 1:
            out_type = m.r32(self.type_out)
            out_data = m.read(self.data_buf, out_size)
        else:
            out_type = None
            out_data = None
        return (ret, out_type, out_size, out_data, self.reg.last_error, self.reg.opened)


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    subkeys = [
        "Diablo II",
        "Configuration",
        "Software\\Custom\\D2",
        "Diablo II\\Video",
        "Long\\" + "x" * 280,
    ]
    values = ["InstallPath", "Resolution", "Battle.net gateways", "Sound"]
    # Explicit edge cases covering every flag bit and fallback path before random fuzzing.
    fixed_flags = [0, 1, 2, 3, 4, 5, 6, 7, 0x10, 0x11, 0x14, 0x15]
    for case in range(count):
        subkey = subkeys[case % len(subkeys)] if case < len(fixed_flags) else rng.choice(subkeys)
        val = values[case % len(values)] if case < len(fixed_flags) else rng.choice(values)
        flags = fixed_flags[case] if case < len(fixed_flags) else rng.choice(fixed_flags) | (rng.getrandbits(8) & ~0x17)
        key = build_key(subkey, flags)
        entries = {}
        open_errors = {}
        query_errors = {}
        for hive in (HKCU, HKLM):
            mode = rng.randrange(5)
            if mode == 0:
                payload = bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 32)))
                entries[(hive, key, val)] = (rng.choice((1, 3, 4)), payload)
            elif mode == 1:
                # Key exists but requested value is absent.
                entries[(hive, key, "OtherValue")] = (4, b"\x01\x00\x00\x00")
            elif mode == 2:
                open_errors[(hive, key)] = rng.choice((2, 5))
            elif mode == 3:
                query_errors[(hive, key, val)] = rng.choice((2, 5, ERROR_MORE_DATA))
            # mode == 4: key absent
        buf_size = rng.choice((0, 4, 8, 16, 64))
        got = rig.run(entries, open_errors, query_errors, subkey, val, flags, buf_size)
        want = model_run(entries, open_errors, query_errors, subkey, val, flags, buf_size, mutation)
        if got != want:
            return (
                f"case {case} flags={flags:#x} subkey={subkey!r} buf={buf_size}: "
                f"got {got} != want {want}"
            )
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of FUN_00414b00 (reg_load_value)")
    if args.mutation_check:
        mutations = (
            "ignore_raw_flag",
            "ignore_bnet_flag",
            "ignore_skip_hkcu",
            "ignore_skip_hklm",
            "swap_hives",
            "no_hklm_fallback",
            "wrong_default_error",
        )
        for mutation in mutations:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
