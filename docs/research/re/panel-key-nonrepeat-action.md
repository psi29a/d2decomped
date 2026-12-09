# Panel-mode key action gated on the repeat bit, result 1 `FUN_00488ec0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x488ec0..0x488f0a` with `objdump -d`, 2026-12-09.

```text
00488ec3 MOV EAX,[0x7bcbf0] ; then compares against 1, 2, 3, 4 and 9
00488ee5 TEST DWORD PTR [ESI+0xc],0x40000000   ; bit 30 of the record's +0xc dword
00488eec JNE 0x488ef3                          ; repeat set -> skip the call
00488eee CALL FUN_00468f00                     ; no arguments
00488ef3 PUSH ESI / MOV [ESI+0x18],1           ; handled
00488efb MOV [ESI+0x1c],1                      ; a result of 1, where others store 0
00488f02 CALL FUN_00420290                     ; the record, as handled
00488f07 POP ESI / POP EBP / RET 0x4
```

```sh
cd tools/emu
.venv/bin/python panel_key_nonrepeat_action.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00488ec0` | `panel_key_nonrepeat_action` | One stack argument (ret 0x4), a message record. Calls the argumentless `FUN_00468f00` when `DAT_007bcbf0` is one of 1, 2, 3, 4 or 9 and bit 30 of the record's `+0xc` dword is clear; then sets `+0x18` = 1 and `+0x1c` = **1** and calls `FUN_00420290(record)`. XrefsTo: 0 direct sites (measured 2026-12-09) | no counterpart found in the tree |

## The two tests

`DAT_007bcbf0` is the panel-mode global item-names.md reads as an NPC's store panel being open over modes
1..9; this handler accepts a subset of it, 1, 2, 3, 4 and 9 — the same set `panel_mode_state_reset`
(`FUN_00488910`) uses.

Bit 30 of the dword at `+0xc` is the repeat bit for held keys: controls.md line 196 says game.exe skips a
held key's repeats through it, and net-join.md's row for `FUN_0044d0d0` calls it "the key's repeat bit" on
message `+0xc`. Here the test runs after the panel-mode compares, so an accepted mode with the bit set still
reaches the tail writes but skips the call, while a refused mode skips both.

## The result field is the distinguishing observable

Most handlers in this family store 0 at `+0x1c`: `mark_record_handled` (`FUN_00488df0`) and
syscmd_handled_gate (`FUN_0044c570`) both do. This one stores 1, so the oracle reports that field on its own
rather than folding it into a flag check — a misreading of `mov [esi+0x1c],1` as a zero store would otherwise
slip through cases that only look at `+0x18`.

## The callee

`FUN_00468f00` is unnamed. It asks `client_player` (`FUN_00463dd0`) for the pointer stored at `[player + 0x60]`,
passes that with index 8 to `FUN_0063bde0` — which char-panel.md refers to as "the item there" for a slot — and
on a non-null answer hands it with 19 to `FUN_00629bb0` before reaching `FUN_00455f20` with ECX 31. The oracle
hooks the callee instead of running that chain, so this function's own behaviour is checked without needing an
inventory behind it; the pointer at `[player + 0x60]` is the same one `panel_mode_state_reset` reads.

## Oracle

`tools/emu/panel_key_nonrepeat_action.py` hooks the callee and `FUN_00420290`, and observes the trace, both
record fields, and whether the bytes past the record still hold their sentinel. The record sits 16 bytes into a
larger allocation so a handler forwarding a derived pointer would show up as a different notify offset.

Fixed cases pair each accepted panel mode with the repeat bit set and clear, plus refused modes at both bit
values and lparams that differ only in bits near 30; random cases draw the mode and an arbitrary dword. Four mutants
are planted — mode 5 let through the gate, the repeat test's sense reversed, the result stored as 0 instead of
1, and the notify call dropped — each caught at `--count 1` as well as on the default run.