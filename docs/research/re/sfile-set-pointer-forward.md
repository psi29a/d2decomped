# The pointer-setting forwarder, `FUN_00406940`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x406940 0x406956`, `XrefsTo 0x406940` and two local disassemblies of
the call sites (0x40a670, 0x516f14) on 2026-12-22. The oracle is
`tools/emu/sfile_set_pointer_forward.py`; it runs game.exe's own code with the storm
call hooked:

```sh
cd tools/emu && .venv/bin/python sfile_set_pointer_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406940` | `sfile_set_pointer_forward` | No fastcall arguments of its own beyond ECX and EDX: two stack words are pushed onto them, in the order ECX, EDX, first word, second word, and handed to `SFileSetFilePointer`; whatever it returns stays in EAX and the two words are cleaned by `RET 8` | no counterpart found in d2d (not compared) |

## The twenty-two bytes

```
PUSH EBP                 ; 55            frame
MOV EBP,ESP              ; 8b ec
MOV EAX,[EBP+0xc]        ; 8b 45 0c      the second stack argument
PUSH EAX                 ; 50            -> the fourth call word
MOV EAX,[EBP+0x8]        ; 8b 45 08      the first stack argument
PUSH EAX                 ; 50            -> the third call word
PUSH EDX                 ; 52            -> the second call word
PUSH ECX                 ; 51            -> the first call word
CALL 0x004165a0          ; e8 4e fc 00   SFileSetFilePointer (storm-file.md:102)
POP EBP                  ; 5d
RET 8                    ; c2 08 00      it cleans its two stack words itself
```

The push order fixes the argument order, since the last push lands lowest: at the call
`[ESP+4]` holds ECX's value, `[ESP+8]` EDX's, `[ESP+0xc]` the first stack word and
`[ESP+0x10]` the second. storm-file.md:102 documents `SFileSetFilePointer(handle,
offset, high, method)` and returns -1 with error 0x57 when a non-null `high` points at
a non-zero value, so those are handle, offset, pointer pair and method. Unlike
`FUN_00497250`-style setters this frame does more than forward: it restores EBP and
takes its two words back itself, which is what separates it from a bare tail jump.

## The two callers

| Site | Function | How it calls |
|---|---|---|
| 0x40a69c | `d2d_async_data_create` (`FUN_0040a620`, names.tsv) | `mov ecx,[ebx]` takes a handle out of a record, then two `push 0`; the result is compared against -1 and an error of 0x142 follows (cof-draw-order.md:158) |
| 0x516f56 | `file_seek_checked` (`FUN_00516f14`, names.tsv) | ECX holds the storm handle it was handed in EDX, EDX takes one of its own stack words and two more are pushed; a -1 result leads to its own error path at 0x516f6f |

## The oracle

`tools/emu/sfile_set_pointer_forward.py` hooks `SFileSetFilePointer` with four stack
words, records the four it receives and answers with the case's result. Each case
passes one handle, one offset and two stack words plus that answer: three fixed cases
(the zero-handle shape both callers can produce, a zero-word shape and a -1 answer)
followed by random ones from `--seed`. The run compares the recorded words, EAX, the
two argument slots it left in place and ESP against the model. Nine mutations are
caught at the default count and at `--count 1`: the two stack words swapped, the
handle and offset swapped, the handle taken from EDX, two zero words instead of the
stack ones, the storm call not called or called twice, the result replaced by zero,
the argument slots cleared, and the frame ending on a bare `RET` that leaves the two
words behind.
