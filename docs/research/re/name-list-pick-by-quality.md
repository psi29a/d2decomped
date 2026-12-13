# name_list_pick_by_quality — FUN_005c1bc0 (game.exe 1.14d)

`FUN_005c1bc0` (37 bytes, RET at 0x5c1be4 and 0x5c1bdd) takes ECX an item
pointer and EDX a name-list selector:

```asm
005c1bc0  PUSH ESI / PUSH EDI / MOV ESI,ECX / PUSH ESI / MOV EDI,EDX
005c1bc7  CALL d2d_item_data_30        ; the item pointer on the stack
005c1bcc  CMP AX,0x1
005c1bd0  PUSH ESI                     ; the item pointer again
005c1bd1  MOV ECX,EDI                  ; the selector from EDX into ECX
005c1bd3  JC 0x005c1bdd                ; unsigned AX < 1, i.e. AX == 0
  zero:   CALL FUN_005c19a0            ; the zero-quality name-list selector
  else:   CALL FUN_005c1ab0            ; the other one
```

It reads the item's quality through `d2d_item_data_30` (item data word +0x30,
the getter names.tsv labels it; a zero there is low quality, per the row at
005c2fb0), then picks between the two name-list selectors: `FUN_005c19a0` when
the word is 0, `FUN_005c1ab0` otherwise. The selector arrives in EDX and both
calls get the item on the stack; each callee takes one stack argument and ends
`RET 4`, as does the getter. `FUN_005c1ab0`/`FUN_005c19a0` share one body shape
(a 0x1008 frame, then FUN_00634250 with the selector) and drops.md reads ab0
with ECX 1 then 0 over the RarePrefix and RareSuffix rows, so the pair takes the
same selector values this function receives. The picked row comes back in EAX;
the function writes nothing of its own.

XrefsTo shows two callers, each naming one item twice with EDX 1 then 0 and
testing each returned row for zero: FUN_00565ab0 at 0x565ec7/0x565ed3, behind a
`[item+6] == 9` type gate; and FUN_00557450 at 0x55782e/0x55783a, the item
factory drops.md documents. cube.md mentions this pick for `tmp`-quality items
remade by the cubing copy path (FUN_0055a2a0 keeps the input's sockets but gives
`tmp` quality new names).

## Oracle

`tools/emu/name_list_pick_by_quality.py` runs game.exe's own code. The three
callees are intercepted at their first instruction with UC_HOOK_CODE: each
callback logs the call kind, the pointer or selector it received, writes a
per-case answer into EAX, and hands control back to its caller with ESP advanced
by eight — the shape `RET 4` gives against the item pointer the function pushed
for the callee. Patching bodies instead leaves stale translated code behind on
later runs of one emulator (see run_start_state_reset.py). Each case varies the
quality answer, the selector and both selectors' answers; the observables are
the ordered events — the pointer `d2d_item_data_30` saw, then each callee with
the selector it got — and the returned EAX. Four fixed cases rotate through the
quality/selector pairs; the first fires each of the six planted mutants on its
own, so `--count 1` covers the set:

- `data30_call_dropped` — the getter's call is missing from the model;
- `quality_branch_swapped` — the zero test lands on the wrong side;
- `selector_value_inverted` — the selector arrives flipped;
- `item_arg_forwarded_wrong` — the getter sees the selector where it should see the item pointer;
- `result_answer_hardcoded` — EAX leaves as 1 whatever the selectors answered;
- `data30_called_twice` — the getter runs a second time.

Trace date: 2026-12-13.