# SOURCE: sfile handle store — game.exe 1.14d

`FUN_00415930`, the storm-file fastcall helper that stores ECX into a slot and answers 1.
Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x415930 0x415940 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00415930` | `sfile_handle_store` | eight bytes, `89 08 b8 01 00 00 00 c3`: `MOV [EAX],ECX` / `MOV EAX,1` / bare RET — a `__fastcall` that stores ECX into the dword slot EAX points at and answers 1 (storm-file.md's "Conventions read from the assembly": the handle accessors pass a stack slot or an out pointer and read the value back; their "is this handle valid" branch is unreachable because the helper returns 1 each time). XrefsTo (2026-12-22): seven sites — `sfile_close` (the d2d symbol at FUN_00419a80) at 0x419a94, `storm_verify_signature` (FUN_004172f0) at 0x417327 via the signature entry, and five in the unnamed handle accessors FUN_00417f10, FUN_00415bb0, FUN_00415f10, FUN_00415fa0 and FUN_00416030; `tools/emu/storm_signature_verify.py:15` already cites it ("stores the archive, returns 1") | no counterpart; d2d's sfile layer assigns its own record pointers |

## Reading

Disasm 0x415930..0x415940 (2026-12-22): `MOV dword ptr [EAX],ECX` at 0x415930, `MOV EAX,0x1`
at 0x415932, bare `RET` at 0x415937; the raw bytes are `89 08 b8 01 00 00 00 c3`. Its twin
`FUN_00415950` has the same body and the same convention (storm-file.md); both are cited there
as the store half of the sfile handle accessors.

## Oracle

`tools/emu/sfile_handle_store.py` runs the eight bytes through `_leaf_rig` with a model that
points EAX at a slot, puts the value in ECX and declares the one expected store; the harness
mutations ("flip result bit", "wrong stack cleanup") plus the store variants ("missing store
1/1", "wrong value 1/1") are caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python sfile_handle_store.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python sfile_handle_store.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```