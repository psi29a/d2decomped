# SOURCE: JOINGAME token get — game.exe 1.14d

`FUN_00449be0`, the getter mcp-connect.md:57 lists ("the token in `DAT_00798fb0`
(`FUN_00449be0`)"). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x449be0 0x449bf0 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00449be0` | `joingame_token_get` | six bytes, `a1 b0 8f 79 00 c3`: `MOV EAX,[0x798fb0]` then a bare RET — the dword at `0x798fb0`, where the 0x04 JOINGAME reply keeps its token (mcp-connect.md:52-60); nothing is written. XrefsTo (2026-12-21) lists `0x441918` in `bnet_poll` (`FUN_00441500`), which stores the low word into the frontend record's +0x1d, and `0x44388e` in code Ghidra leaves undefined. | counterpart of no d2d code: this getter has no ported counterpart (not compared) |

## Reading

Disasm 0x449be0..0x449bf0 (2026-12-21): `MOV EAX,[0x00798fb0]` / `RET`. The
global sits past the initialized .data image, so its contents are written at
runtime by the JOINGAME handling; mcp-connect.md:52-60 describes that reply and
the handoff into the frontend record ("state 2 accepts ... +0x1d the token" in
the bnet_poll names.tsv row).

## Oracle

`tools/emu/joingame_token_get.py` runs through `_leaf_rig`, the shared harness
for short leaves: the function executes byte-for-byte from the image with the
declared input at 0x798fb0 taking edge and random values; the model gives back
that dword. 300 cases at the default count; `--mutation-check` catches its six
mutations ("flip result bit", "wrong stack cleanup" plus the harness's direct-load
variants "zero result", "low word only", "reversed bytes", "incoming eax"), at
the default count and at `--count 1`. The harness gained one line with this
item: when a direct-load function's case value is the zero edge, the byte-order
variants cannot be told apart in a single-case run, so such a case now takes a
random nonzero value instead (leaving the other leaf oracles unchanged).

```
cd d2decomped/tools/emu && .venv/bin/python joingame_token_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python joingame_token_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```