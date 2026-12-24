# SOURCE: JOINGAME hash get — game.exe 1.14d

`FUN_00449de0`, the getter mcp-connect.md:57 lists ("the game hash in
`DAT_00798f88` (`FUN_00449de0`)"). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x449de0 0x449df0 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00449de0` | `joingame_hash_get` | six bytes, an `A1`-form read of the dword at 0x798f88 then a bare RET — the game hash the 0x04 JOINGAME reply keeps when its request id is `DAT_00798f8c` (mcp-connect.md:52-60); nothing is written. XrefsTo (2026-12-21) shows one call site, `0x441927` in `bnet_poll` (`FUN_00441500`), which stores the answer into the frontend record's +0x229 word. | counterpart of no d2d code: this getter has no ported counterpart (not compared) |

## Reading

Disasm 0x449de0..0x449df0 (2026-12-21): `MOV EAX,[0x00798f88]` / `RET`. The
global sits past the initialized .data image, so its contents are written at
runtime by the JOINGAME handling described in mcp-connect.md.

## Oracle

`tools/emu/joingame_hash_get.py` runs through `_leaf_rig`, the shared harness
for short leaves: the function executes byte-for-byte from the image with the
declared input at 0x798f88 taking edge and random values; the model gives back
that dword. 300 cases at the default count; `--mutation-check` catches its six
mutations ("flip result bit", "wrong stack cleanup" plus the harness's
direct-load variants "zero result", "low word only", "reversed bytes",
"incoming eax"), at the default count and at `--count 1`. The commit carries a
one-line `_leaf_rig` fix shared with the token getter's item: when a direct-load
function's case value is the zero edge, the byte-order variants cannot be told
apart in a single-case run, so such a case now takes a random nonzero value
instead (the other leaf oracles are unaffected).

```
cd d2decomped/tools/emu && .venv/bin/python joingame_hash_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python joingame_hash_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```