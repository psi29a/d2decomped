# Record word picks one of two registered release callbacks `FUN_0044c520`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x44c520..0x44c564` with `objdump -d`, 2026-12-09. `XrefsTo 0x44c520` listed no direct call site
(measured 2026-12-09), so a table-installed handler reaches it. The two selected callees,
`FUN_004692f0` (`release_callback_invoker`, its own section below) and `FUN_00469370`, are the
release-side pair; the analysis below is what they do to the callback slots they read, mirroring the
pair described in [press-callback-dispatch.md](press-callback-dispatch.md).

```sh
cd tools/emu
.venv/bin/python release_callback_dispatch.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044c520` | `release_callback_dispatch` | One stack argument (ret 0x4), a message record, gated on `DAT_007a061c`. The unsigned word at the record's `+0xa` selects between two no-argument invokers: 1 reaches `FUN_004692f0`, 2 reaches `FUN_00469370`, anything else reaches neither. Then `+0x18` = 1, `+0x1c` = 0 and the record goes to `FUN_00420290`. XrefsTo: 0 sites (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
0044c520 PUSH EBP / MOV EBP,ESP
0044c523 CMP DWORD PTR [0x7a061c],0x0   ; gate read first
0044c52a JE  0044c561                  ; closed -> the epilogue, past both calls
0044c52c PUSH ESI / MOV ESI,[EBP+8]    ; the record
0044c530 MOVZX EAX,WORD PTR [ESI+0xa]  ; unsigned word: the selects below are unsigned
0044c534 CMP AX,0x1 / JNE 0x44c541
0044c53a CALL FUN_004692f0             ; no arguments
0044c53f JMP 0x44c54c
0044c541 CMP AX,0x2 / JNE 0x44c54c     ; the second select
0044c547 CALL FUN_00469370             ; no arguments
0044c54c PUSH ESI / MOV DWORD PTR [ESI+0x18],0x1
0044c554 MOV DWORD PTR [ESI+0x1c],0x0
0044c55b CALL FUN_00420290             ; the record, as handled
0044c560 POP ESI / POP EBP / RET 0x4
```

## The release side of the same two slots

Each callee reads one global callback pointer, returns when it is null, checks it with
`IsBadCodePtr`, reports through `FUN_00408a60` plus `FUN_00681e09(-1)` when that check fails, and
otherwise tail-jumps into the pointer.

| Invoker | Pointer read | Constant pushed before reporting |
|---|---|---|
| `FUN_004692f0` (`release_callback_invoker`, word 1) | `DAT_007a6b14` | `0x35d` |
| `FUN_00469370` (word 2) | `DAT_007a6f8c` | `0x375` |

Those two globals are the second half of the pair that [controls.md](controls.md)'s key table feeds:
`FUN_004694a0`, walking the 114 records at `0x7a6f90`, stores into `DAT_007a6b14` for control code
`0x101` and into `DAT_007a6f8c` for `0x102` — the same codes whose press fields go to `DAT_007a7414`
and `DAT_007a7410`. Both come from `0x71269c`, four bytes past the handler table base `0x712698`,
which controls.md names `{press, release, flag}`; that offset is therefore the release field of the
function's triple.

So this function dispatches into the release-side handler of one of those two control codes. As with
the press side, what the record word at `+0xa` means beyond selecting between the invokers is not
established here: structs.tsv names no field there and places it in the upper half of the dword at
`+0x8`, which that file names `wParam`.

### `FUN_004692f0` (`release_callback_invoker`) invokes `DAT_007a6b14`

No arguments, read from the disassembly of `0x4692f0..0x469329`: it reads `DAT_007a6b14`; a null
pointer returns at once. A stored pointer goes to `IsBadCodePtr` (the import at `0x6cc34c`); a failed
check reports through `FUN_00408090` (the line constant `0x35d` in, a site dword out) and
`FUN_00408a60` (text and site), then exits through `FUN_00681e09(-1)`. A good pointer is tail-jumped
into. The three pushes are cleaned by one `ADD ESP,0xc`, so both helpers leave their arguments in place.

`tools/emu/release_callback_invoker.py` writes the two globals per case (this one holds a marker
address, the sibling `DAT_007a6f8c` either 0 or a second marker), scripts `IsBadCodePtr` through its
import slot, and gives each marker address a recording stub-slot handler — jumping into the STUB region
lands in emu's own RET machinery. The observations are the event log: the `IsBadCodePtr` argument, the
report's line and text, exit's code, and which marker address got jumped into. Four fixed cases walk
null, bad code, a good pointer and a null release pointer beside a filled sibling; the
`release_callback_invoker.py --exe /path/to/game.exe --mutation-check` run (2026-12-15) prints one
`caught` line for each of the six planted defects, which diverge on one fixed case each.

Run: `cd tools/emu && .venv/bin/python release_callback_invoker.py --exe /path/to/game.exe --mutation-check`

## Oracle

`tools/emu/release_callback_dispatch.py` runs the function with its three callees replaced by
recording stand-ins, so no callback slot needs to be populated: the observations are which invoker ran,
its order relative to the notify, both record fields and the pointer handed to `FUN_00420290`. The
record is filled with a sentinel first so a skipped write shows up, and the gate is written per case.

Fixed cases hold the closed gate plus words 0, 1, 2, 3, `0x7FFF`, `0x8000` and `0xFFFF`; random cases
draw the gate and any 16-bit word. Four mutants are planted — an inverted gate, the two invokers' codes
swapped, the notify call dropped, and the handled flag left at its sentinel — and each is caught on its
own fixed case at `--count 1` as well as on the default run.

The unsignedness of the record word is taken from the disassembly. Words with the high bit set fail
both compares whichever load instruction runs, so execution cannot separate `movzx` from `movswl` in
this function; that limit is stated rather than left implicit.