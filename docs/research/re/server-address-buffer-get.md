# SOURCE: server address buffer get — game.exe 1.14d

`FUN_00449bc0`, the getter mcp-connect.md:129 lists ("returns `0x7992cc`, the
game server's address as text"). Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x449bc0 0x449bd0 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_00449bc0` | `server_address_buffer_get` | six bytes, `b8 cc 92 79 00 c3`: `MOV EAX,0x7992cc` then a bare RET — the fixed address of the buffer where the 0x04 JOINGAME reply keeps the server's address as text (mcp-connect.md:53); nothing is read or written. XrefsTo (2026-12-21) shows one call site, `0x441938` in `bnet_poll` (`FUN_00441500`), which copies the text into the frontend record's +0x37 word by word. | counterpart of no d2d code: this getter has no ported counterpart and the caller `bnet_poll` is traced rather than ported, so there is nothing to compare (not compared) |

## Reading

Disasm 0x449bc0..0x449bd0 (2026-12-21): `MOV EAX,0x7992cc` / `RET`. The
call site (0x441938..0x441952) takes the answer in EAX and copies bytes from it
into `[record+0x37]` until the stop byte matches, which is how battlenet.md's
"Handoff to D2GS" section describes the address reaching the frontend record.

## Oracle

`tools/emu/server_address_buffer_get.py` runs through `_leaf_rig`, the shared
harness for short leaves: the function executes byte-for-byte from the image
with seeded registers and a stop address; the model returns the fixed 0x7992cc.
300 cases at the default count; `--mutation-check` catches both of the harness
mutations ("flip result bit", "wrong stack cleanup"), at the default count and
at `--count 1`:

```
cd d2decomped/tools/emu && .venv/bin/python server_address_buffer_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python server_address_buffer_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```