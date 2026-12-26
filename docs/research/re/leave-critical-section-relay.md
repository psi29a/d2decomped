# The critical-section leave relay, `FUN_0040dde0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x40dde0 0x40ddeb`, `XrefsTo 0x40dde0` (one reference) plus a local disassembly of
the call site, and a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/leave_critical_section_relay.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python leave_critical_section_relay.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040dde0` | `leave_critical_section_relay` | Twelve bytes: `add ecx,0xc`, `push ecx`, `call dword ptr [0x6cc214]` — the import slot pefile names `KERNEL32.dll!LeaveCriticalSection` (imported by name) — then `ret`. ECX + 0xc becomes the one argument word under the import, which answers as a stdcall callee and cleans that word itself | no counterpart: d2d has no thread-locking layer, so nothing to compare (not compared) |

## The seven bytes and the slot behind them

```
0040dde0  add ecx,0xc                 ; 83 c1 0c — the record's +0xc becomes its section pointer
0040dde3  push ecx                    ; 51 — one stack word under the import
0040dde4  call dword ptr [0x6cc214]   ; ff 15 14 c2 6c 00 — through the import table
0040ddea  ret                         ; c3 — after the import cleaned its argument word
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is
`LeaveCriticalSection`, which has a working handler; the oracle replaces that handler with one of
its own to see what the import would have received. A call reaching an unstubbed slot makes the
harness report `emu: unstubbed import LeaveCriticalSection`.

The site reads ECX as it arrives — after `add ecx,0xc` runs, so both the register seen at the
import and the register handed back carry the incremented pointer — which the model reproduces.

## The call site

`XrefsTo` lists one reference, 0x6bc0ce inside `FUN_006bc0b0` (`record_send_count_check`). That
site takes a record pointer from its stack, loads the sub-object at its +0x110 field into ECX,
checks both pointers and the sub-object's first dword for nonzero, then calls this relay; a preceding
optional send through `FUN_0040dd80` ran under the paired enter at 0x6bc0ce:

```
006bc0bb  MOV ECX,dword ptr [EBX + 0x110] ; the record's sub-object pointer ...
006bc0c5  CMP dword ptr [ECX],0x0         ; ... checked with its first dword before the call
006bc0ce  CALL 0x0040ddd0                 ; the paired enter: EnterCriticalSection
006bc0fa  CALL 0x0040dde0                 ; LeaveCriticalSection(section at ECX + 0xc)
006bc0f4  MOV ECX,dword ptr [EBX + 0x110] ; the same pointer again, loaded just before the call
```

The site depends on the twelve bytes adding 0xc, pushing the result as one argument word, reaching
the import and giving its answer back in EAX with ESP where the wrapper's own `ret` left it.

## The oracle

`tools/emu/leave_critical_section_relay.py` checks that the stock bytes of the wrapper are what
the item claims and that its indirect call names the 0x6cc214 slot, that the slot resolves to
`LeaveCriticalSection`, then calls the wrapper with a value preset in each of EAX through EDI plus
EBP — three fixed presets, one keeping a nonzero EBP because `emu.call` clears it, the rest drawn
from `--seed`. Half of the cases also hand over a caller buffer: a heap address whose twelve dwords
are filled with a pattern, passed both as ECX and as an extra stack word. A handler standing in for
the DLL function reports what it saw — the ESP offset against the entry ESP, the wrapper's return
address at that top of stack and the seven registers, ECX carrying its +0xc — then answers with a
value of its own and cleans the one argument word, as the stdcall callee does.

Each case compares that event, EAX, the six registers handed back (ECX among them at its +0xc),
sixteen dwords of scratch under the entry ESP (whose two lowest dwords hold the wrapper's return
address and the pushed section pointer), the words above the entry ESP, the buffer contents, the
entry word and the final ESP against a model written from the twelve bytes alone. The buffer cases
are what show the wrapper writing nothing of its own beyond the push and the add — whatever the
caller left in its registers arrives for the import and leaves by the same path except ECX's
increment, which at this site is what keeps the paired leave testing the same object.

The `--mutation-check` run plants 15 defects in the model, each of them caught: the call not made,
the import reached twice, a word popped before it, EAX cleared first, the entry word replaced by the
harness's word instead (`thunk_not_taken`, `import_called_twice`, `a_word_popped_first`,
`eax_cleared_before_the_jump`, `return_word_not_magic`), the answer lost or replaced by the
caller's EAX, the registers dropped on the way out and EBP reset (`answer_lost`,
`answer_is_the_callers_eax`, `registers_dropped`, `ebp_reset`), a store under the entry ESP or over
the caller's words, the buffer filled in, the entry word replaced and ESP left four words out
either way (`frame_written`, `words_above_zeroed`, `buffer_written`, `entry_word_replaced`,
`esp_off_by_four`, `esp_not_restored`). On 2026-12-22 that run caught 15 of 15 at the default count
of 300 and again at `--count 1`.

Re-check with:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x40dde0 0x40ddeb /tmp/d.txt
```
