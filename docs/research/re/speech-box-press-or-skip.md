# A press over the speech box is consumed on its own unit, and any other goes to the skip handler

`FUN_004a17d0` (0x4a17d0..0x4a1864, 151 bytes) takes one stack argument, a D2Win message record, and returns with
`ret 4`. It is rows 1 and 2 of the table the speech box installs on the window — codes 0x204 and 0x201, the two buttons'
down messages — and those same rows' neighbours (Esc and Space) point at `FUN_004a1770`, which this function tail-jumps
to when it does not consume the message.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a17d0` | `speech_box_press_or_skip` | One stack argument (`ret 4`). Sets `DAT_0x7bf23f` = 1, then reads the unit under the cursor with `FUN_00467a10`. With a latched unit and `DAT_0x7bf20a` set it looks `DAT_0x7bf202` up with type 1 and returns doing nothing when that equals the second `FUN_00467a10()` result; any other outcome jumps into `FUN_004a1770`. With none latched it needs `DAT_0x7bf23a`, then `DAT_0x7bf23b` looked up with type 1, to match `DAT_0x7bf202`'s; only then does it write `+0x18` = 1, `+0x1c` = 0 and call `FUN_00420290(record)`. XrefsTo: rows 1 and 2 of that table (one absolute pointer at `.rdata` VA 0x722614), no direct call site | no counterpart located; d2d handles its speech box from session input (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a17d4  mov    [ds:0x7bf23f],0x1               ; set on the way in, cleared again by FUN_004a1770's fast branch
004a17de  call   FUN_00467a10                    ; the unit latched under the cursor (cursor-units.md:3-4)
004a17e5  je     0x4a1812                        ; none latched: the other half below
004a17e7  cmp    [ds:0x7bf20a],0x0 / je tail     ; that pair names nothing, so hand it on
004a17f0  mov    ecx,[ds:0x7bf202] / edx 1 / call FUN_00463990
004a1802  call   FUN_00467a10                    ; a second read of the same latch
004a1807  cmp    esi,eax / je 0x4a1862           ; same unit: return, doing nothing
004a180b  pop esi / pop ebp / jmp FUN_004a1770   ; tail into the skip handler
004a1812  call   FUN_00467a10                    ; only reached when the first read was null
004a1819  jne    tail
004a181b  cmp    BYTE [ds:0x7bf23a],al           ; al is 0 here, so this tests the hover flag
004a1821  je     tail
004a1823  mov    ecx,[ds:0x7bf23b] / edx [eax+1]=1 / call FUN_00463990   ; the hovered unit's id (frontier-ring.md:98)
004a1835  je     0x4a1862                        ; not found: return
004a1837  mov    ecx,[ds:0x7bf202] / edx 1 / call FUN_00463990
004a1849  jne    0x4a1862                        ; a different unit: return
004a184b  mov    eax,[ebp+0x8] / push eax / mov [eax+0x18],0x1 / mov [eax+0x1c],0x0
004a185d  call   FUN_00420290                    ; this press belongs to that unit
```

## What belongs to it

- `FUN_00463990` is the unit lookup frontier-ring.md:100 names `d2d_client_unit_find(ECX an id, EDX a type)`: it takes
  the base `DAT_0x7a5e70 + (type << 9)` and indexes `[base + (id & 0x7f)]` through `FUN_00463940`. Type 1 is what all
  three lookups here use.
- The pairs it reads come from the hover bookkeeping already in names.tsv: `DAT_0x7bf23b` / `DAT_0x7bf23a` are the id and
  flag `hover_unit_set` writes (`frontier-ring.md:98`), and `DAT_0x7bf202` / `DAT_0x7bf20a` is the other pair
  `text_hover_unit` reads first (`frontier-ring.md:100`, `npc-talk.md:147`).
- The tail target `FUN_004a1770` takes the record with it, since the jump sits after `pop esi; pop ebp` and it reads its
  own `[ebp+0x8]`. It zeroes `DAT_0x7bf1fa`, then compares `tick - DAT_0x7bf22c` against 0x64: inside that window it
  marks the record handled, hands it back and clears `DAT_0x7bf23f`; outside it, ui-small-frontier.md:11 describes
  `FUN_004a08c0` as the close dispatcher and this path notifies only when that returns non-zero.

## How it is reached

The one absolute pointer to this address sits at `.rdata` VA 0x722614, row 1 of the seven-row table installed by the
block at 0x49daad; row 2 (code 0x201) carries the same handler. npc-talk.md:125 documents that table on the speech side.
No `call` or jump targets it directly, so its rows are the only route in.

## Oracle notes

`tools/emu/speech_box_press_or_skip.py` runs `FUN_004a1770` for real with the tick import and the dispatcher hooked, so
the debounce window and the dispatcher's answer are observed instead of assumed; `DAT_0x7bf22c` is set per case so the
subtraction has a known result. The sweep covers four latched-unit shapes against both hover-flag states, both states of
the other unit pair and tick distances either side of 0x64, with the dispatcher answering both ways.

```sh
cd tools/emu
.venv/bin/python speech_box_press_or_skip.py --exe /path/to/game.exe --mutation-check
```