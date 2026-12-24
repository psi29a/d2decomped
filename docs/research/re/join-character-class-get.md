# SOURCE: join character class get — game.exe 1.14d

`FUN_0047aa20`, the getter over `DAT_00712f00` that feeds the character class byte of both
join packets. Re-check with:

```
cd d2decomped && "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts -postScript Disasm 0x47aa20 0x47aa30 /tmp/t.txt
```

| Address | Name | What it does | d2d |
|---|---|---|---|
| `FUN_0047aa20` | `join_character_class_get` | six bytes, `a1 00 2f 71 00 c3`: `MOV EAX,[0x00712f00]` / bare RET — hands back the dword at `DAT_00712f00`, whose byte is the character class of the join packets: offset 7 "character class (`FUN_0047aa20`, or byte 2 of `DAT_007a0520`)" in the C->S 0x68 table of net-join.md, and the create-game C->S 0x67 builder takes its class/flag byte from this getter under `game_flags_bit8` (net-join.md's logon_tcpip_packet paragraph). XrefsTo (2026-12-22): two call sites — `d2d_c2s_join_request` (`FUN_00477f70`, the 0x68 builder) at 0x477fbc and `logon_tcpip_packet` (`FUN_00477ca0`, names.tsv, the 0x67 builder) at 0x477cec; logon_tcpip_packet.py already runs that builder's own code | no counterpart for the getter; d2d builds the join packets from its session fields |

## Reading

Disasm 0x47aa20..0x47aa30 (2026-12-22): `MOV EAX,[0x00712f00]` then a bare `RET`; the raw
bytes are `a1 00 2f 71 00 c3`. The two neighbours in the same page are the mechanical getters
of the S->C flags block (`read_dword_712efc`, set_dword_712efc in names.tsv; `game_flags_bit8`
reads bit 8 of that flag dword). net-join.md:783 places this getter's byte at offset 7 of the
TCP join packet, and its create-game paragraph records the class/flag byte coming from this
getter under `game_flags_bit8` or from `DAT_007a0522`. Nothing in the docs writes `DAT_00712f00`
yet.

## Oracle

`tools/emu/join_character_class_get.py` runs the six bytes through `_leaf_rig` — a direct-load
dword getter, so the rig exercises the byte-order variants; the zero-edge carry keeps a
single-case run honest. The harness mutations ("flip result bit", "wrong stack cleanup") plus
the direct-load variants ("incoming eax", "low word only", "reversed bytes", "zero result") are
caught at the default count and at `--count 1`.

```
cd d2decomped/tools/emu && .venv/bin/python join_character_class_get.py --exe ../../../deps/bin/game.exe --mutation-check
cd d2decomped/tools/emu && .venv/bin/python join_character_class_get.py --exe ../../../deps/bin/game.exe --count 1 --mutation-check
```