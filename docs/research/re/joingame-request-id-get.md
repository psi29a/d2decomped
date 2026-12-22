# SOURCE: JOINGAME request-id get — game.exe 1.14d

`FUN_00449bd0`, the getter mcp-connect.md:132 lists ("returns the word
`DAT_00798f80`, the last 0x04 reply's request id"). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x449bd0 0x449be0 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00449bd0` | `joingame_request_id_get` | seven bytes, `66 a1 80 8f 79 00 c3`: `MOV AX,[0x798f80]` then a bare RET — the word at `0x798f80`, where the 0x04 JOINGAME reply keeps the request id it answers (mcp-connect.md:51-52); the operand-size prefix leaves the incoming `EAX` upper half in place, so only the low word changes; nothing is written. XrefsTo (2026-12-22): two call sites, `0x44166b` and `0x44177c`, both in `bnet_poll` (`FUN_00441500`); the first runs `FUN_00449b30` (the realm peer check, names.tsv) and gates on a nonzero answer before comparing the zero-extended word against `[0x77bbdc]` (disasm 0x441650..0x441690). | counterpart of no d2d code: this getter has no ported counterpart (not compared) |

## Reading

Disasm 0x449bd0..0x449be0 (2026-12-22): `MOV AX,[0x00798f80]` / `RET`. mcp-connect.md:51
describes the word as the request id of the 0x04 reply, kept when the reply's id matches
`DAT_00798f8c`; the same page lists this getter among the join fields bnet_poll copies into
the frontend record.

## Oracle

`tools/emu/joingame_request_id_get.py` runs through `_leaf_rig`, the shared harness for
short leaves: the function executes byte-for-byte from the image with the declared word at
0x798f80 taking edge and random values, and the model gives back that word OR-ed with the
incoming `EAX` upper half, which is what `MOV AX` leaves. 300 cases at the default count
and at seed 37; `--mutation-check` catches its two mutations ("flip result bit", "wrong
stack cleanup" — a word getter does not trigger the harness's byte-order variants, and
this branch carries no `_leaf_rig` change).

```
cd d2decomped/tools/emu && .venv/bin/python joingame_request_id_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python joingame_request_id_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```