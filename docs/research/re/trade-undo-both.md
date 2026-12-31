# The trade undo resets both players `FUN_00567b00`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x567b00..0x567c64`, 2026-12-18. player-frontier.md lists this routine as `trade_undo_both` and
`trade_accept_check.py` hooks it as the undo of a failed accept; this page re-reads the body and ties
it to its own oracle.

```text
00567b00  PUSH EBP / MOV EBP,ESP                    ; stack: pd1 at [EBP+8], pd2 at [EBP+0xc]
00567b07  CALL FUN_0055fa40                         ; item_rebuild_scroll_skill_counts(game ESI, A EDI)
00567b10  CALL FUN_0055fa40                         ; the same for unit B (EBX)
00567b15  PUSH 1 / PUSH EDI / CALL FUN_00621000     ; unit_update(A, 1), RET 8
00567b1d  PUSH 1 / PUSH EBX / CALL FUN_00621000     ; unit_update(B, 1)
00567b25  XOR EAX,EAX / CMP EDI,EAX / JZ            ; null-guarded:
00567b30  OR [EDI+0xc8],0x800000                    ; the trade flag on unit A
00567b36  CMP EBX,EAX / JZ / OR [EBX+0xc8],0x800000 ; the trade flag on unit B
00567b40  [ [pd1+0x5c] + 0xc ] = 0                  ; the backup record's offer field
00567b4c  [ [pd2+0x5c] + 0xc ] = 0
00567b52  PUSH 1 / CALL FUN_005678f0                ; trade_restore(game, A, 1), RET 4
00567b5d  PUSH 1 / CALL FUN_005678f0                ; trade_restore(game, B, 1)
00567b68  PUSH 0 / PUSH 0x991 / CALL FUN_005531c0   ; client_get(A, ".\PLAYER\PlrTrade.cpp", 0x991)
00567b7f  CALL FUN_0053cbe0                         ; scmd_0x79(client, payload 0, word 0)
00567b84  PUSH 1 / PUSH 0x992 / ...                 ; scmd_0x79(client, 0, 1) to A
00567ba0  PUSH 0 / PUSH 0x993 / ...                 ; scmd_0x79(client, 0, 0) to B (line 0x993)
00567bbc  PUSH 1 / PUSH 0x994 / ...                 ; scmd_0x79(client, 0, 1) to B
00567bd8  PUSH 0x995 / CALL FUN_005531c0 / MOV DL,6 ; client_get(A) then scmd_0x77(client, 6)
00567bf2  PUSH 0x996 / ... / MOV DL,6               ; client_get(B) then scmd_0x77(client, 6)
00567c0c  [pd1+0x50] = 5 / [pd2+0x50] = 5           ; the player data state
00567c21  CALL FUN_0055fa40 / CALL FUN_0055fa40     ; the scroll rebuild pass again
00567c2f  EAX = [ESI+0xa8] + 1                      ; the event seed
00567c43  PUSH 0,0,EAX,0xd / CALL FUN_005417d0      ; event(game, A, 0xd, seed), RET 0x10
00567c5c  PUSH 0,0,ECX,0xd / CALL FUN_005417d0      ; event(game, B, 0xd, seed)
00567c61  POP EBP / RET 8
```

Registers carry the arguments: ESI the game, EDI unit A, EBX unit B, and the two player data records
arrive on the stack (pd1 pairs with A, pd2 with B; the caller `trade_accept_check` pushes them at each
of its eight undo sites). A null unit skips only the flag OR at +0xc8; it still flows into the hooked
callees. EAX at return is the last event send's answer.

```sh
cd tools/emu
.venv/bin/python trade_undo_both.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00567b00` | `trade_undo_both` | ESI game, EDI unit A, EBX unit B, stack pd1/pd2 (the two player data), RET 8. Rebuilds both units' scroll skill counts (`item_rebuild_scroll_skill_counts`), flags both units for update (`FUN_00621000(unit, 1)`), ORs 0x800000 into each non-null unit's +0xc8, zeroes each player data's backup offer field (`[pd+0x5c]+0xc`), restores both through `trade_restore` with 1, sends `scmd_0x79` 0 and 1 to each client (lines 0x991..0x994) and `scmd_0x77` type 6 (lines 0x995..0x996), sets both player data +0x50 to 5, rebuilds the scroll counts again and queues event 0xd for each with `[game+0xa8]+1`. XrefsTo: eight call sites, in `FUN_00567c70` (`trade_accept_check`), at 0x567ca3, 0x567cdb, 0x567d4c, 0x567d81, 0x567e3c, 0x567e81, 0x567f2d and 0x56804b (measured 2026-12-18) | `World::trade_complete`, its refusal (player-trade.md) |

## What belongs to it

The eight call sites are the undo exits of `trade_accept_check` (`FUN_00567c70`), documented in
player-frontier.md: a failed gold check, an over-cap offer, a trade that does not fit, a failed
takeable check, a failed item move and the two move-failure paths land here, each with ESI the
game, EBX unit B, EDI unit A and the two player data on the stack (measured at 0x567c98..0x567ca3,
2026-12-18, where pd1's record is the one whose offer field was just checked).

The callees carry names in names.tsv: `item_rebuild_scroll_skill_counts` (FUN_0055fa40, items-mode-
late.md), `trade_restore` (FUN_005678f0, player-frontier.md), `scmd_0x79` (FUN_0053cbe0: a 6-byte
packet 0x79, the stack word at +1, the EDX payload at +2; net-packets.md) and `scmd_0x77`
(FUN_0053cab0, 2 bytes). `FUN_00621000` is the small Units.cpp flagger (75 bytes, UNITS/Units.cpp in
functions.tsv, measured 2026-12-18): with a nonzero second argument it notifies through
`FUN_0064c040` and ORs 0x1 into the unit's +0xc8 for a non-null unit, and ORs 0x2 when the unit's
first dword reads 0 — the "marks a unit for update" role the collision.md NPC section assigns it. `FUN_005531c0` is the client getter (the player's pcdata at +0x9c; act1-end.md), and
`FUN_005417d0` is the queued event helper collision.md cites for mode events.

`trade_accept_check.py` hooks FUN_00567b00 itself as `UNDO_BOTH` with a sentinel return, so its log
numbers for the undo are oracle returns; this oracle runs the real body.

## Oracle

`tools/emu/trade_undo_both.py` maps the PE image, hooks the seven callees with logging stubs (the
client getter answers per-unit sentinels, 0x71000000 for a null unit) and calls the real function with
ESI/EDI/EBX and the two player data blocks carved from one allocation. The model predicts the ordered
hook log, the result, the flag dwords at each unit's +0xc8, the cleared offer fields, the state 5 at
each player data's +0x50, EAX and ESP. 17 fixed cases cover the null-unit guards, the frame edges
(the seed wraps at 0xFFFFFFFF), the shared backup record and equal client answers; 19 planted model
defects (swapped units, grouped client sends, wrong packet words, dropped clears or passes) are each
caught by a fixed case at the default count and at `--count 1` (run 2026-12-18).