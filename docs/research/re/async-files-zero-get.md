# SOURCE: async files zero get — game.exe 1.14d

`FUN_0040abe0`, the constant-zero counter behind the "Async Files->%i" debug-overlay line.
Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x40abe0 0x40abf0 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0040abe0` | `async_files_zero_get` | three bytes, `33 c0 c3`: `XOR EAX,EAX` / bare RET — hands back 0 whatever the registers hold. XrefsTo (2026-12-22): one call site, `0x477b72`, inside `debug_overlay_frameCounts` (`FUN_00477980`, names.tsv); the overlay pushes EAX as the displayed word of `renderer_debug_textslot` under the label `0x6d7158` "Async Files->%i" (the line table of debug-overlay-frame.md, row 0x477b84), so that line reads 0 — the async-file count is not wired to anything else | no counterpart for the stub itself; runtime-support.md already cites it as "returns 0" |

## Reading

Disasm 0x40abe0..0x40abf0 (2026-12-22): `XOR EAX,EAX` at 0x40abe0, bare `RET` at
0x40abe2, then padding. The raw bytes are `33 c0 c3`. At the call site (disasm
0x477b5e..0x477b89): after the sprite-cache line the reporter calls this stub, pushes its
EAX, and passes it with the label "Async Files->%i", 0x9c and 0xa to
`FUN_004f6890` (`renderer_debug_textslot`, names.tsv), the same shape as the neighbouring
lines that push real counters.

## Oracle

`tools/emu/async_files_zero_get.py` runs the three bytes through `_leaf_rig` with a one-line
model that hands back 0; the harness mutations ("flip result bit", "wrong stack cleanup") are
caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python async_files_zero_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python async_files_zero_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```