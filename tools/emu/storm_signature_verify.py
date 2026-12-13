# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004172f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_signature_verify.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004172f0

`FUN_004172f0` is the storm archive signature check of SOURCE/SFILE.CPP (its
own file string `.\\SOURCE\\SFILE.CPP` at 0x6cf084 and the lines 0xa74, 0xaca
and 0xacf). It takes two stack words (`ret 8`): the archive and the `*out`
code slot.

    FUN_00415bb0(archive, out, 0, 0, 0, 0)      ; the patched-header check
    FUN_00415930(archive, &inner)               ; stores the archive, returns 1
    FUN_004155d0(archive, "(signature)", 0, 0)  ; the slot, asked twice
    FUN_004155b0(slot)                          ; the block entry

The first call decides the whole thing: a non-zero answer returns 1 at once. On
zero `*out` is set to 0, the archive is stored into the frame, and the
`(signature)` slot is looked up. A missing slot sets `*out` to 1, reports error
0x4dc and returns 0 without any cleanup.

With a slot the function loads `advapi32.dll`, allocates 0x24 bytes (nine
pointers) and resolves nine `Crypt*` entry points into it; a null module or a
null entry point goes to the cleanup. It then opens the container
`Blizzard_Storm` of the provider `Microsoft Base Cryptographic Provider v1.0`
(type 1) with flags 0 and, on failure, flags 8.

The archive's file is mapped read-only (`PAGE_READONLY` 0x8000002,
`FILE_MAP_READ` 4) and the `(signature)` slot is looked up a second time. The
block entry (the archive's +0x13c table, 0x2c bytes per entry, chosen by the
slot's +0xc) must have flags & 0x1ff00 == 0, a size above 8 and a nonzero
offset; those three set `*out` to 2, and a first dword of 1 or more at view +
offset sets it to 3.

The key is the resource `BLIZZARDKEY` of type `#256`, imported with
`CryptImportKey(hProv, pv, SizeofResource(hModule, hRes), 0, 0, &hKey)`. A hash
of algorithm 0x8003 is then fed three times: the bytes from the header offset
(archive +0x130) to the block offset, a fresh `SMemAlloc(size, file, 0xaca, 8)`
buffer, and the tail from block offset + size to header offset + file size
(skipped when that range is empty). `CryptVerifySignatureA` then checks the
hash against view + offset + 8 for size - 8 bytes with that key. Success stores
5 (the dword at 0x6cf080, indexed by that first dword, which is 0) and returns
1; failure stores 2.

Cleanup runs in one order: `CryptDestroyHash`, `CryptDestroyKey`,
`UnmapViewOfFile`, `CloseHandle`, `CryptReleaseContext(hProv, 0)`, a second
`CryptAcquireContextA` with flags 0x10, the 0x24-byte table back to
`SMemFree(file, 0xaf8, 0)`, `FreeLibrary`, and error 0x4dc when the return
value is 0.

`FUN_00415930`, `FUN_004155b0` and `FUN_0041bef0` (`GetModuleHandleA(NULL)`,
which leaves EAX at the image base) run natively inside game.exe.
`FUN_00415bb0`, `FUN_004155d0`, `FUN_0041c340`, `FUN_00413020` and
`FUN_00412650` are hooked; the twelve Win32 IAT imports and the nine `Crypt*`
entry points are backed by an in-memory stub. The buffers the function
allocates are zeroed by the emulator, so the bytes of the second
`CryptHashData` are that many NULs. Pointers the model cannot name are logged
by role (`"archive"`, `"view"`, `"key"`) or by allocation index.
`--mutation-check` plants one defect at a time in the model and requires each
to be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
IMAGE_BASE = 0x400000
ADDR = 0x4172F0
SIG_CHECK = 0x415BB0
SLOT_FIND = 0x4155D0
REPORT_ERROR = 0x41C340
SMEM_ALLOC = 0x413020
SMEM_FREE = 0x412650

ADVAPI = "advapi32.dll"
SIGNATURE_NAME = "(signature)"
CONTAINER = "Blizzard_Storm"
PROVIDER = "Microsoft Base Cryptographic Provider v1.0"
RESOURCE_NAME = "BLIZZARDKEY"
RESOURCE_TYPE = "#256"
SOURCE_FILE = ".\\SOURCE\\SFILE.CPP"
TABLE_LINE = 0xA74
HASH_LINE = 0xACA
TAIL_LINE = 0xACF
TABLE_FREE_LINE = 0xAF8
ERROR_CODE = 0x4DC

CRYPT_NAMES = (
    "CryptAcquireContextA",
    "CryptCreateHash",
    "CryptDestroyHash",
    "CryptDestroyKey",
    "CryptHashData",
    "CryptImportKey",
    "CryptReleaseContext",
    "CryptSignHashA",
    "CryptVerifySignatureA",
)
CRYPT_ARITY = {
    "CryptAcquireContextA": 5,
    "CryptCreateHash": 5,
    "CryptDestroyHash": 1,
    "CryptDestroyKey": 1,
    "CryptHashData": 4,
    "CryptImportKey": 6,
    "CryptReleaseContext": 2,
    "CryptSignHashA": 6,
    "CryptVerifySignatureA": 6,
}

TABLE_SIZE = 0x24
PROV_TYPE = 1
ACQUIRE_FLAGS = (0, 8)
DELETE_FLAGS = 0x10
PAGE_READONLY = 0x8000002
FILE_MAP_READ = 0x4
HASH_ALGORITHM = 0x8003
MIN_BLOCK_SIZE = 8
BLOCK_FLAGS_MASK = 0x1FF00
SIGNATURE_BIAS = 8
ENTRY_STRIDE = 0x2C
SLOT_STRIDE = 0x10
VIEW_SLACK = 0x40

OUT_OK = 5
OUT_BAD = 2
OUT_NO_SIGNATURE = 1
OUT_HEADER = 3

MODULE_HANDLE = 0x1100
PROV_HANDLE = 0x2200
HASH_HANDLE = 0x3300
KEY_HANDLE = 0x4400
MAP_HANDLE = 0x5500
RESOURCE_HANDLE = 0x6600
RESOURCE_DATA = 0x7700
KEY_BYTES = bytes(range(1, 17))
OUT_SEED = 0xDEADBEEF


def pattern(seed, count):
    """The bytes of the fake mapped file: distinct per seed, so a wrong pointer
    or length shows up in the data the hash sees."""
    return bytes(((i * 37 + seed * 11) & 0xFF) for i in range(count))


class Case:
    """One traced run: the archive's shape and what every stub answers."""

    def __init__(self, label, seed=1, **kw):
        self.label = label
        self.seed = seed
        self.out_null = kw.get("out_null", False)
        self.sig_pass = kw.get("sig_pass", 0)
        self.slot = kw.get("slot", 0)
        self.slot_two = kw.get("slot_two", 0)
        self.hfile = kw.get("hfile", 0x900)
        self.header_offset = kw.get("header_offset", 0x200)
        self.file_size = kw.get("file_size", 0x100)
        self.block_offset = kw.get("block_offset", 0x240)
        self.block_size = kw.get("block_size", 0x20)
        self.block_index = kw.get("block_index", 0)
        self.block_flags = kw.get("block_flags", 0)
        self.first_dword = kw.get("first_dword", 0)
        self.load_lib = kw.get("load_lib", MODULE_HANDLE)
        self.proc_null = kw.get("proc_null")
        self.acquire_first = kw.get("acquire_first", 1)
        self.acquire_retry = kw.get("acquire_retry", 1)
        self.map_result = kw.get("map_result", MAP_HANDLE)
        self.view_result = kw.get("view_result", 1)
        self.resource = kw.get("resource", RESOURCE_HANDLE)
        self.resource_data = kw.get("resource_data", RESOURCE_DATA)
        self.lock_resource = kw.get("lock_resource", 1)
        self.resource_size = kw.get("resource_size", len(KEY_BYTES))
        self.import_key = kw.get("import_key", 1)
        self.create_hash = kw.get("create_hash", 1)
        self.hash_results = kw.get("hash_results", (1, 1, 1))
        self.verify = kw.get("verify", 1)

    @property
    def view_length(self):
        reach = max(self.header_offset + self.file_size,
                    self.block_offset + self.block_size + SIGNATURE_BIAS)
        return reach + VIEW_SLACK

    @property
    def view_bytes(self):
        data = bytearray(pattern(self.seed, self.view_length))
        start = self.block_offset
        if 0 <= start <= len(data) - 4:
            data[start:start + 4] = (self.first_dword & 0xFFFFFFFF).to_bytes(4, "little")
        return bytes(data)

    @property
    def block_end(self):
        return self.block_offset + self.block_size

    @property
    def tail(self):
        """The third CryptHashData's range: the block end up to the file end."""
        end = self.header_offset + self.file_size
        if self.block_end >= end:
            return None
        return self.block_end, end - self.block_end

    def head(self):
        return self.view_bytes[self.header_offset:self.block_offset]

    def signature(self):
        return self.view_bytes[self.block_offset + SIGNATURE_BIAS:self.block_end]


def fixed_cases():
    """One case per branch of the body, in the order the body walks them."""
    return [
        Case("patched headers pass", sig_pass=1),
        Case("no signature slot", slot=-1),
        Case("no signature slot, null out", slot=-1, out_null=True),
        Case("advapi32 missing", load_lib=0),
        Case("first entry point null", proc_null="CryptAcquireContextA"),
        Case("second entry point null", proc_null="CryptCreateHash"),
        Case("fifth entry point null", proc_null="CryptHashData"),
        Case("last entry point null", proc_null="CryptVerifySignatureA"),
        Case("provider opens first time"),
        Case("provider opens on the retry", acquire_first=0),
        Case("provider never opens", acquire_first=0, acquire_retry=0),
        Case("mapping fails", map_result=0),
        Case("view fails", view_result=0),
        Case("slot gone on the second look", slot_two=-1),
        Case("entry flags set", block_flags=0x10000),
        Case("entry flags below the mask", block_flags=0x100),
        Case("entry size too small", block_size=MIN_BLOCK_SIZE),
        Case("entry size one above", block_size=MIN_BLOCK_SIZE + 1),
        Case("entry offset zero", block_offset=0),
        Case("entry header word set", first_dword=1),
        Case("resource missing", resource=0),
        Case("resource data missing", resource_data=0),
        Case("resource bytes missing", lock_resource=0),
        Case("key import fails", import_key=0),
        Case("hash not created", create_hash=0),
        Case("head hash fails", hash_results=(0, 1, 1)),
        Case("buffer hash fails", hash_results=(1, 0, 1)),
        Case("tail hash fails", hash_results=(1, 1, 0)),
        Case("block reaches the file end", block_offset=0x2E0, file_size=0x100),
        Case("signature verifies"),
        Case("signature does not verify", verify=0),
        Case("null out on the way out", out_null=True),
        Case("header offset at the block", header_offset=0x240),
        Case("small file", file_size=0x10, header_offset=0, block_offset=8, block_size=8),
        Case("block index one", block_index=1),
        Case("file handle zero", hfile=0),
    ]


def random_cases(rng, count):
    """Random cases after the fixed ones: every stub answer drawn on its own."""
    out = []
    for index in range(count):
        seed = rng.randrange(1, 1 << 20)
        header_offset = rng.choice((0, 8, 0x40, 0x200))
        file_size = rng.choice((0x10, 0x40, 0x100, 0x400))
        block_offset = rng.choice((header_offset, header_offset + 4, header_offset + 0x18,
                                   header_offset + file_size - 8, header_offset + file_size,
                                   header_offset + file_size + 0x10))
        block_size = rng.choice((4, MIN_BLOCK_SIZE, MIN_BLOCK_SIZE + 1, 0x10, 0x20, 0x40))
        out.append(Case(
            f"random {index}",
            seed=seed,
            out_null=rng.random() < 0.2,
            sig_pass=rng.choice((0, 0, 0, 1, 2, -1)),
            slot=rng.choice((0, 0, 1, 3, -1)),
            slot_two=rng.choice((0, 0, -1)),
            hfile=rng.choice((0x900, 0x1234, 0)),
            header_offset=header_offset,
            file_size=file_size,
            block_offset=block_offset,
            block_size=block_size,
            block_index=rng.choice((0, 0, 1)),
            block_flags=rng.choice((0, 0, 0, 0x10000, 0x200, 0x8000)),
            first_dword=rng.choice((0, 0, 0, 1, 2, 0xFFFFFFFF)),
            load_lib=rng.choice((MODULE_HANDLE, MODULE_HANDLE, MODULE_HANDLE, 0)),
            proc_null=rng.choice((None, None, None, None, None, rng.choice(CRYPT_NAMES))),
            acquire_first=rng.choice((1, 1, 1, 0)),
            acquire_retry=rng.choice((1, 1, 0)),
            map_result=rng.choice((MAP_HANDLE, MAP_HANDLE, MAP_HANDLE, 0)),
            view_result=rng.choice((1, 1, 1, 0)),
            resource=rng.choice((RESOURCE_HANDLE, RESOURCE_HANDLE, RESOURCE_HANDLE, 0)),
            resource_data=rng.choice((RESOURCE_DATA, RESOURCE_DATA, 0)),
            lock_resource=rng.choice((1, 1, 1, 0)),
            resource_size=rng.choice((len(KEY_BYTES), 0, 4, 0x100)),
            import_key=rng.choice((1, 1, 1, 0)),
            create_hash=rng.choice((1, 1, 1, 0)),
            hash_results=tuple(rng.choice((1, 1, 1, 0)) for _ in range(3)),
            verify=rng.choice((1, 1, 1, 0)),
        ))
    return out


class Rig:
    """The emulated FUN_004172f0 with every callee and import backed by a stub."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(exe)
        self.case = None
        self.log = []
        self.allocs = []
        self.alloc_index = {}
        self.calls = {}
        self.view_base = 0
        self.view_length = 0
        self.key_base = 0
        self.crypt = {}
        self._install()

    # ---- stub plumbing -------------------------------------------------
    def _add_slot(self, name, handler):
        address = emu.STUB + 16 * (len(self.machine.slots) + 1)
        self.machine.slots[address] = (name, handler)
        return address

    def _override(self, name, handler):
        for address, (found, _) in list(self.machine.slots.items()):
            if found == name:
                self.machine.slots[address] = (name, handler)
                return
        raise SystemExit(f"missing IAT import {name}")

    def _install(self):
        machine = self.machine
        machine.hook(SIG_CHECK, self._sig_check, 6)
        machine.hook(SLOT_FIND, self._slot_find, 2)
        machine.hook(REPORT_ERROR, self._report_error, 1)
        machine.hook(SMEM_ALLOC, self._allocate, 4)
        machine.hook(SMEM_FREE, self._free, 4)
        for name in CRYPT_NAMES:
            self.crypt[name] = self._add_slot(name, self._crypt(name))
        for name, handler in (
                ("LoadLibraryA", self._load_library),
                ("GetProcAddress", self._get_proc_address),
                ("FreeLibrary", self._free_library),
                ("CloseHandle", self._close_handle),
                ("CreateFileMappingA", self._create_file_mapping),
                ("MapViewOfFile", self._map_view_of_file),
                ("UnmapViewOfFile", self._unmap_view_of_file),
                ("FindResourceA", self._find_resource),
                ("LoadResource", self._load_resource),
                ("LockResource", self._lock_resource),
                ("SizeofResource", self._sizeof_resource),
                ("FreeResource", self._free_resource),
        ):
            self._override(name, handler)

    def again(self, name):
        self.calls[name] = self.calls.get(name, 0) + 1
        return self.calls[name]

    def where(self, pointer):
        if self.view_base and self.view_base <= pointer < self.view_base + self.view_length:
            return ("view", pointer - self.view_base)
        if self.key_base and self.key_base <= pointer < self.key_base + len(KEY_BYTES):
            return ("key", pointer - self.key_base)
        if pointer in self.alloc_index:
            return ("alloc", self.alloc_index[pointer])
        return ("raw", pointer)

    # ---- game.exe callees ----------------------------------------------
    def _sig_check(self, e):
        self.log.append(("SigCheck", "archive",
                         "out" if not self.case.out_null else e.arg(1),
                         e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        return self.case.sig_pass

    def _slot_find(self, e):
        self.log.append(("SlotFind", "archive", e.cstr(e.mu.reg_read(UC_X86_REG_EAX)),
                         e.arg(0), e.arg(1)))
        return self.case.slot if self.again("slot") == 1 else self.case.slot_two

    def _report_error(self, e):
        self.log.append(("Error", e.arg(0)))
        return 0

    def _allocate(self, e):
        index = len(self.allocs)
        pointer = self.machine.alloc(e.arg(0))
        self.allocs.append(pointer)
        self.alloc_index[pointer] = index
        self.log.append(("Alloc", e.arg(0), e.cstr(e.arg(1)), e.arg(2), e.arg(3), index))
        return pointer

    def _free(self, e):
        self.log.append(("Free", self.alloc_index.get(e.arg(0), ("raw", e.arg(0))),
                         e.cstr(e.arg(1)), e.arg(2), e.arg(3)))
        return 0

    # ---- Win32 imports --------------------------------------------------
    def _load_library(self, e):
        self.log.append(("LoadLibrary", e.cstr(e.arg(0))))
        return self.case.load_lib, 1

    def _get_proc_address(self, e):
        name = e.cstr(e.arg(1))
        self.log.append(("GetProcAddress", e.arg(0), name))
        if name == self.case.proc_null:
            return 0, 2
        return self.crypt.get(name, 0), 2

    def _free_library(self, e):
        self.log.append(("FreeLibrary", e.arg(0)))
        return 1, 1

    def _close_handle(self, e):
        self.log.append(("CloseHandle", e.arg(0)))
        return 1, 1

    def _create_file_mapping(self, e):
        self.log.append(("CreateFileMapping", e.arg(0), e.arg(1), e.arg(2),
                         e.arg(3), e.arg(4), e.arg(5)))
        return self.case.map_result, 6

    def _map_view_of_file(self, e):
        self.log.append(("MapViewOfFile", e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
        return self.view_base if self.case.view_result else 0, 5

    def _unmap_view_of_file(self, e):
        self.log.append(("UnmapViewOfFile", "view"))
        return 1, 1

    def _find_resource(self, e):
        self.log.append(("FindResource", e.arg(0), e.cstr(e.arg(1)), e.cstr(e.arg(2))))
        return self.case.resource, 3

    def _load_resource(self, e):
        self.log.append(("LoadResource", e.arg(0), e.arg(1)))
        return self.case.resource_data, 2

    def _lock_resource(self, e):
        self.log.append(("LockResource", e.arg(0)))
        return self.key_base if self.case.lock_resource else 0, 1

    def _sizeof_resource(self, e):
        self.log.append(("SizeofResource", e.arg(0), e.arg(1)))
        return self.case.resource_size, 2

    def _free_resource(self, e):
        self.log.append(("FreeResource", e.arg(0)))
        return 1, 1

    # ---- Crypt* entry points -------------------------------------------
    def _crypt(self, name):
        def handler(e):
            args = [e.arg(i) for i in range(CRYPT_ARITY[name])]
            count = self.again(name)
            if name == "CryptAcquireContextA":
                # The cleanup's own call carries DELETE_FLAGS; its answer is ignored.
                answer = 1 if e.arg(4) == DELETE_FLAGS else (
                    self.case.acquire_first if count == 1 else self.case.acquire_retry)
                self.log.append(("AcquireContext", e.cstr(args[1]), e.cstr(args[2]),
                                 args[3], args[4], PROV_HANDLE if answer else 0))
                if answer:
                    self.machine.w32(args[0], PROV_HANDLE)
                return answer, 5
            if name == "CryptCreateHash":
                answer = self.case.create_hash
                self.log.append(("CreateHash", args[0], args[1], args[2], args[3],
                                 HASH_HANDLE if answer else 0))
                if answer:
                    self.machine.w32(args[4], HASH_HANDLE)
                return answer, 5
            if name == "CryptImportKey":
                answer = self.case.import_key
                self.log.append(("ImportKey", args[0], self.where(args[1]), args[2],
                                 args[3], args[4], KEY_HANDLE if answer else 0))
                if answer:
                    self.machine.w32(args[5], KEY_HANDLE)
                return answer, 6
            if name == "CryptHashData":
                results = self.case.hash_results
                answer = results[count - 1] if count <= len(results) else 0
                self.log.append(("HashData", args[0], self.where(args[1]), args[2], args[3],
                                 self.machine.read(args[1], args[2])))
                return answer, 4
            if name == "CryptVerifySignatureA":
                self.log.append(("VerifySignature", args[0], self.where(args[1]), args[2],
                                 args[3], args[4], args[5],
                                 self.machine.read(args[1], args[2])))
                return self.case.verify, 6
            self.log.append((name, *args))
            return 1, CRYPT_ARITY[name]
        return handler

    # ---- one run ---------------------------------------------------------
    def run(self, case):
        machine = self.machine
        self.case = case
        self.log = []
        self.allocs = []
        self.alloc_index = {}
        self.calls = {}

        data = case.view_bytes
        self.view_length = len(data)
        self.view_base = machine.alloc(self.view_length + VIEW_SLACK)
        machine.mu.mem_write(self.view_base, data)
        self.key_base = machine.alloc(len(KEY_BYTES) + VIEW_SLACK)
        machine.mu.mem_write(self.key_base, KEY_BYTES)

        archive = machine.alloc(0x400)
        machine.w32(archive + 0x10C, case.hfile)
        machine.w32(archive + 0x130, case.header_offset)
        size_struct = machine.alloc(0x20)
        machine.w32(size_struct + 8, case.file_size)
        machine.w32(archive + 0x138, size_struct)
        block_table = machine.alloc(ENTRY_STRIDE * 4)
        for index in range(4):
            entry = block_table + ENTRY_STRIDE * index
            machine.w32(entry + 0x0, case.block_offset)
            machine.w32(entry + 0x8, case.block_size)
            machine.w32(entry + 0xC, case.block_flags)
        machine.w32(archive + 0x13C, block_table)
        slot_table = machine.alloc(SLOT_STRIDE * 4)
        for index in range(4):
            machine.w32(slot_table + SLOT_STRIDE * index + 0xC, case.block_index)
        machine.w32(archive + 0x140, slot_table)

        out_slot = machine.alloc(4)
        machine.w32(out_slot, OUT_SEED)
        ret = machine.call(ADDR, archive, 0 if case.out_null else out_slot, limit=200_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_004172f0 did not return within budget")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if machine.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_004172f0 left the stack dirty: "
                             f"{machine.mu.reg_read(UC_X86_REG_ESP):#x} (want {base:#x})")
        out = None if case.out_null else machine.r32(out_slot)
        return ret, out, tuple(self.log)


class Model:
    """The same walk in Python, log for log."""

    def __init__(self, case, mutation=None):
        self.case = case
        self.mutation = mutation
        self.log = []
        self.out = None if case.out_null else OUT_SEED
        self.hash_handle = False
        self.key_handle = False
        self.view = False
        self.mapping = False
        self.provider = False
        self.table = False

    def pick(self, name, default):
        return default if self.mutation != name else self.substitute(name)

    def substitute(self, name):
        return {
            "error_code_wrong": 0x4DB,
            "table_size_wrong": 0x20,
            "hash_line_wrong": 0xACB,
            "page_protect_wrong": 0x4,
            "map_access_wrong": 0x2,
            "hash_algorithm_wrong": 0x8004,
            "resource_name_wrong": "BLIZZARDKEYS",
            "resource_type_wrong": "#10",
            "delete_flags_wrong": 0,
            "table_free_line_wrong": 0xAF9,
        }[name]

    def mark(self, value):
        if not self.case.out_null:
            self.out = value

    def error(self):
        self.log.append(("Error", self.pick("error_code_wrong", ERROR_CODE)))

    def done(self, ret):
        if self.hash_handle:
            self.log.append(("CryptDestroyHash", HASH_HANDLE))
        if self.key_handle:
            self.log.append(("CryptDestroyKey", KEY_HANDLE))
        if self.view:
            self.log.append(("UnmapViewOfFile", "view"))
        if self.mapping:
            self.log.append(("CloseHandle", self.case.map_result))
        if self.provider:
            self.log.append(("CryptReleaseContext", PROV_HANDLE, 0))
            flags = self.pick("delete_flags_wrong", DELETE_FLAGS)
            self.log.append(("AcquireContext", CONTAINER, PROVIDER, PROV_TYPE, flags, PROV_HANDLE))
        if self.table:
            line = self.pick("table_free_line_wrong", TABLE_FREE_LINE)
            self.log.append(("Free", 0, SOURCE_FILE, line, 0))
        if self.case.load_lib and self.mutation != "free_library_dropped":
            self.log.append(("FreeLibrary", self.case.load_lib))
        if not ret and self.mutation != "error_final_dropped":
            self.error()
        return ret, self.out, tuple(self.log)

    def run(self):
        case = self.case
        self.log.append(("SigCheck", "archive", 0 if case.out_null else "out", 0, 0, 0, 0))
        if case.sig_pass and self.mutation != "sig_pass_ignored":
            return 1, self.out, tuple(self.log)
        if not case.out_null:
            self.out = 0

        self.log.append(("SlotFind", "archive", SIGNATURE_NAME, 0, 0))
        if case.slot == -1:
            if case.slot == -1 and self.mutation != "slot_minus_one_kept":
                self.mark(OUT_NO_SIGNATURE)
                self.error()
                return 0, self.out, tuple(self.log)

        self.log.append(("LoadLibrary", ADVAPI))
        if case.load_lib == 0:
            return self.done(0)
        self.table = True
        self.log.append(("Alloc", self.pick("table_size_wrong", TABLE_SIZE), SOURCE_FILE,
                         TABLE_LINE, 0, 0))
        for name in CRYPT_NAMES:
            self.log.append(("GetProcAddress", case.load_lib, name))
            if name == case.proc_null and self.mutation != "proc_null_ignored":
                return self.done(0)

        opened = False
        for flags in ACQUIRE_FLAGS:
            answer = case.acquire_first if flags == ACQUIRE_FLAGS[0] else case.acquire_retry
            if flags == ACQUIRE_FLAGS[1] and self.mutation == "acquire_retry_dropped":
                answer = 0
            self.log.append(("AcquireContext", CONTAINER, PROVIDER, PROV_TYPE, flags,
                             PROV_HANDLE if answer else 0))
            if answer:
                opened = True
                break
        if not opened:
            return self.done(0)
        self.provider = True

        self.log.append(("CreateFileMapping", case.hfile, 0,
                         self.pick("page_protect_wrong", PAGE_READONLY), 0, 0, 0))
        if case.map_result == 0:
            return self.done(0)
        self.mapping = True
        self.log.append(("MapViewOfFile", case.map_result,
                         self.pick("map_access_wrong", FILE_MAP_READ), 0, 0, 0))
        if case.view_result == 0:
            return self.done(0)
        self.view = True

        self.log.append(("SlotFind", "archive", SIGNATURE_NAME, 0, 0))
        if case.slot_two == -1 and self.mutation != "second_slot_ignored":
            return self.done(0)

        flags = case.block_flags
        if self.mutation == "flags_mask_wrong":
            flags &= 0xFF00
        if flags & BLOCK_FLAGS_MASK:
            self.mark(OUT_BAD)
            return self.done(0)
        too_small = (case.block_size <= MIN_BLOCK_SIZE if self.mutation != "min_size_wrong"
                     else case.block_size < MIN_BLOCK_SIZE)
        if too_small:
            self.mark(OUT_BAD)
            return self.done(0)
        if case.block_offset == 0 and self.mutation != "offset_zero_kept":
            self.mark(OUT_BAD)
            return self.done(0)
        head = 0 if self.mutation == "first_dword_test_inverted" else case.first_dword
        if head >= 1:
            self.mark(OUT_HEADER)
            return self.done(0)

        self.log.append(("FindResource", IMAGE_BASE, self.pick("resource_name_wrong", RESOURCE_NAME),
                         self.pick("resource_type_wrong", RESOURCE_TYPE)))
        self.log.append(("LoadResource", IMAGE_BASE, case.resource))
        self.log.append(("LockResource", case.resource_data))
        if case.lock_resource:
            self.log.append(("SizeofResource", IMAGE_BASE, case.resource))
            self.log.append(("ImportKey", PROV_HANDLE, ("key", 0), case.resource_size, 0, 0,
                             KEY_HANDLE if case.import_key else 0))
        self.log.append(("FreeResource", case.resource_data))
        if not case.lock_resource or not case.import_key:
            return self.done(0)
        self.key_handle = True

        self.log.append(("CreateHash", PROV_HANDLE,
                         self.pick("hash_algorithm_wrong", HASH_ALGORITHM), 0, 0,
                         HASH_HANDLE if case.create_hash else 0))
        if not case.create_hash:
            return self.done(0)
        self.hash_handle = True

        results = list(case.hash_results)
        head_bytes = case.head()
        if self.mutation == "first_hash_range_wrong":
            head_bytes = head_bytes + case.view_bytes[len(head_bytes):len(head_bytes) + 4]
        self.log.append(("HashData", HASH_HANDLE, ("view", case.header_offset),
                         len(head_bytes), 0, head_bytes))
        if not results[0]:
            return self.done(0)

        size = case.block_size
        if self.mutation == "alloc_size_wrong":
            size -= SIGNATURE_BIAS
        self.log.append(("Alloc", size, SOURCE_FILE,
                         self.pick("hash_line_wrong", HASH_LINE), 8, 1))
        self.log.append(("HashData", HASH_HANDLE, ("alloc", 1), size, 0, b"\0" * size))
        self.log.append(("Free", 1, SOURCE_FILE, TAIL_LINE, 0))
        if not results[1]:
            return self.done(0)

        tail = case.tail
        if self.mutation == "tail_condition_inverted":
            tail = None if tail else (case.block_end, SIGNATURE_BIAS)
        if tail:
            start, length = tail
            if self.mutation == "tail_length_wrong":
                length = case.file_size - case.block_offset
            self.log.append(("HashData", HASH_HANDLE, ("view", start), length, 0,
                             case.view_bytes[start:start + length]))
            if not results[2]:
                return self.done(0)

        if self.mutation == "signature_offset_wrong":
            signature = case.view_bytes[case.block_offset:case.block_offset + case.block_size]
        elif self.mutation == "signature_length_wrong":
            signature = case.view_bytes[case.block_offset + SIGNATURE_BIAS:
                                        case.block_offset + case.block_size + SIGNATURE_BIAS]
        else:
            signature = case.signature()
        self.log.append(("VerifySignature", HASH_HANDLE, ("view", case.block_offset + SIGNATURE_BIAS),
                         case.block_size - SIGNATURE_BIAS, KEY_HANDLE, 0, 0, signature))
        if not case.verify and self.mutation != "verify_result_ignored":
            self.mark(OUT_BAD)
            return self.done(0)
        self.mark(OUT_BAD if self.mutation == "out_five_wrong" else OUT_OK)
        return self.done(1)


def model_run(case, mutation=None):
    return Model(case, mutation).run()


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    fixed = fixed_cases()
    total = max(count, len(fixed))
    for index, case in enumerate(fixed + random_cases(rng, total - len(fixed))):
        got = rig.run(case)
        want = model_run(case, mutation)
        if got != want:
            return f"case {case.label} seed={case.seed}: got {got!r} != want {want!r}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    fixed = len(fixed_cases())
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases of FUN_004172f0 (storm_signature_verify)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


MUTATIONS = (
    "sig_pass_ignored",
    "slot_minus_one_kept",
    "error_code_wrong",
    "table_size_wrong",
    "proc_null_ignored",
    "acquire_retry_dropped",
    "page_protect_wrong",
    "map_access_wrong",
    "second_slot_ignored",
    "flags_mask_wrong",
    "min_size_wrong",
    "offset_zero_kept",
    "first_dword_test_inverted",
    "resource_name_wrong",
    "resource_type_wrong",
    "hash_algorithm_wrong",
    "first_hash_range_wrong",
    "alloc_size_wrong",
    "hash_line_wrong",
    "tail_length_wrong",
    "tail_condition_inverted",
    "signature_offset_wrong",
    "signature_length_wrong",
    "verify_result_ignored",
    "out_five_wrong",
    "delete_flags_wrong",
    "table_free_line_wrong",
    "free_library_dropped",
    "error_final_dropped",
)

if __name__ == "__main__":
    main()