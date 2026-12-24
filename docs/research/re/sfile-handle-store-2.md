# SOURCE: sfile handle store 2 — game.exe 1.14d

`FUN_00415950`, the second storm-file fastcall store helper, byte-identical to `FUN_00415930`
(sfile-handle-store.md). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x415950 0x415960 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00415950` | `sfile_handle_store_2` | eight bytes, `89 08 b8 01 00 00 00 c3`: `MOV [EAX],ECX` / `MOV EAX,1` / bare RET — the twin of `FUN_00415930` (same body, same convention: storm-file.md records both as `__fastcall` stores of ECX into the slot EAX points at that answer 1, with the accessors' "is this handle valid" branch unreachable). XrefsTo (2026-12-22): eighteen sites — `sfile_close_open_streams` (FUN_0041a990) at 0x41a9a4, the d2d symbol on `sfile_close` at 0x419ac9, FUN_004198d0 (the handle close sfile_close calls) at 0x4198e4, the accessors storm-file.md names (FUN_004160f0, FUN_00416160, FUN_004161c0, FUN_004162a0, FUN_00416320, FUN_00416400, FUN_004181f0, FUN_004182d0), `d2d_sfile_handle_info` (FUN_00418140), `sfile_open_plain` (FUN_0041b280) at 0x41b2d2 and unnamed FUN_00416230, FUN_00416370, FUN_0041aad0 and FUN_0041bca0 | no counterpart; d2d's sfile layer assigns its own record pointers |

## Reading

Disasm 0x415950..0x415960 (2026-12-22): `MOV dword ptr [EAX],ECX` at 0x415950, `MOV EAX,0x1`
at 0x415952, bare `RET` at 0x415957; the raw bytes are `89 08 b8 01 00 00 00 c3`, identical to
the FUN_00415930 body twenty bytes earlier. storm-file.md's conventions section names both as
the store half of the sfile handle accessors; which of the two a given accessor uses is visible
only in its own disassembly.

## Oracle

`tools/emu/sfile_handle_store_2.py` runs the eight bytes through `_leaf_rig` with the same
model as the twin's oracle: EAX points at a slot, ECX carries the value, one store declared.
The harness mutations ("flip result bit", "wrong stack cleanup") plus the store variants
("missing store 1/1", "wrong value 1/1") are caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python sfile_handle_store_2.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python sfile_handle_store_2.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```