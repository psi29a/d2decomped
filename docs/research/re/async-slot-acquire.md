# Async slot acquire `FUN_0040a550`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x40a550..0x40a612` with Ghidra headless (Disasm, 2026-12-18).
The AsyncData.cpp family around it is already named in names.tsv:
`async_handles_close` `FUN_0040a440`, `async_data_finish` `FUN_0040a4c0`,
`d2d_async_data_create` `FUN_0040a620`. `XrefsTo 0x40a550` found one caller
(measured 2026-12-18): d2d_async_data_create at `0x40a729`, which stores the
answer into the record it is building (`+0x38`) and takes the slot's handle for
its overlapped read; a zero answer falls back to the inline path with the debug
free. The gate word `DAT_0075af94` is also read or written by `FUN_0040a390` and
by async_handles_close (XrefsTo on the data address, same date). The import
thunks resolve to KERNEL32 `WaitForSingleObject` (`0x6cc230`) and
`CreateEventA` (`0x6cc228`, pefile over game.exe). The name below is the one the
tracing agent chose.

```sh
cd tools/emu
.venv/bin/python async_slot_acquire.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040a550` | `async_slot_acquire` | No argument, plain RET. Gate `DAT_0075af94` zero answers 0 with the table untouched; otherwise count `DAT_0075af98` and base `DAT_0075af9c` describe 12-byte entries {handle `+0`, state `+4`, owner record `+8`}. First entry whose state is non-zero: its state zeroes and the entry comes back. Else each handle gets `WaitForSingleObject(handle, 0)`; the first signalled one has async_data_finish run on its owner, its state re-zeroes, the entry comes back. Nothing ready under a 0x400 cap grows the table by one: the count stores before `CreateEventA(0, manual, non-signaled, nameless)`, the new entry gets that handle and zero (its `+8` keeps what it held). At the cap the answer is 0 through the same tail as the null gate. Caller d2d_async_data_create (src-frontier.md) | not compared: d2d has no AsyncData queue of its own |

## The disassembly

```text
0040a550 PUSH EBX / 0040a551 PUSH ESI / 0040a552 PUSH EDI   ; three registers kept
0040a553 XOR EDI,EDI
0040a555 CMP [0x75af94],EDI / 0040a55b JZ 0040a60d         ; null gate -> the 0 tail
0040a561 MOV ECX,[0x75af98]    ; the count
0040a56d MOV EAX,[0x75af9c]    ; LOOP A: entries by 0xc while [+4] reads zero
0040a572 CMP [EAX+0x4],EDI / 0040a575 JNZ 0040a5f1         ; a returned slot: state clears, EAX comes back
0040a583 MOV ECX,[0x75af98]    ; count again; LOOP B over the same entries while zero count skips it
0040a590 MOV EAX,[0x75af9c] / MOV ECX,[EDI+EAX]  ; the entry handle (EDI runs +0xc per entry)
0040a59b PUSH 0 / 0040a59d PUSH ECX / 0040a59e CALL [0x6cc230]   ; WaitForSingleObject(handle, 0)
0040a5a6 JZ 0040a5f8           ; signalled: LEA ESI,&entry was held, ECX = [+8] the owner
0040a5f8 MOV ECX,[ESI+0x8] / 0040a5fb CALL 0040a4c0       ; async_data_finish(owner)
0040a601 MOV [ESI+0x4],0 / 0040a608 MOV EAX,ESI           ; the slot comes back with EAX = &entry
0040a5b8 CMP ECX,0x400 / 0040a5be JNC 0040a60d            ; at the cap -> the 0 tail
0040a5c0 MOV EAX,[0x75af9c]    ; GROWTH: EDX = count*3, new entry ESI = base + count*12
0040a5cc PUSH 1 / 0040a5ce ADD ECX,1 / 0040a5d6 MOV [0x75af98],ECX   ; the new count stores first
0040a5dc CALL [0x6cc228]       ; CreateEventA(0, manual reset, non-signaled, nameless)
0040a5e2 MOV [ESI],EAX / 0040a5e5 MOV [ESI+0x4],0         ; the new entry; its +8 keeps what it held
0040a60d POP EDI / 0040a60e POP ESI / 0040a60f XOR EAX,EAX / 0040a611 POP EBX / RET   ; the shared 0 tail
```

## What it does

The table is a pool of overlapped-I/O events: async_handles_close (its names.tsv
row) frees it, d2d_async_data_create draws a slot per queued record and hangs its
record on `+8`. A slot whose state word reads non-zero was given back by its
owner (async_data_finish sets exactly that word when it resets and releases the
request event), so this function hands such a slot out again with the state
cleared. Slots still pending get polled one by one at zero timeout; the first
whose event is signalled - its record had not come to collect it - is finished in
place through async_data_finish, and that slot comes back instead. Only when
nothing is ready does the table grow, and then the count moves before the event
is created: a caller that re-enters during CreateEventA already sees the new
count. The cap of 0x400 entries and the null gate share one tail returning 0;
d2d_async_data_create turns that into its inline-read fallback.

## Oracle

`tools/emu/async_slot_acquire.py` replaces the two import thunks in the image the
way mcp-connect-wait does - `WaitForSingleObject` answers per entry from the case
(0 signals, 0x102 times out), `CreateEventA` records its four words plus the count
as it stands at call time and answers a scripted handle - and hooks
async_data_finish as a recorder on its owner word. The model replays the
disassembly over the same addresses and values and predicts each watched word's
final value (table entries, gate, count) before the call; after the call it
compares the recorded events, each watched word against its prediction, the EAX
answer and ESP after the plain return.

Seven fixed cases cover the null gate, a returned slot with pending handles around
it, a pending-then-signalled pair, a first entry already signalled, growth over a
pending table, a 0x400-entry table at the cap and growth over an empty one; random
cases re-roll gate, size, states and answers. Nine planted defects are checked -
`gate_ignored`, `state_scan_after_poll`, `state_check_inverted`,
`completed_state_kept`, `signal_means_not_ready`, `finish_gets_wrong_word`,
`count_stored_after_create`, `new_entry_state_not_cleared` and `cap_never_full` -
each diverging on a fixed case (the self-check proves it) and caught at the
default count and at `--count 1`.