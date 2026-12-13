# Record word picks one of two registered press callbacks `FUN_0044c4d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x44c4d0..0x44c514` with `objdump -d`, 2026-12-09. `XrefsTo 0x44c4d0` listed no direct call site
(measured 2026-12-09), so a table-installed handler reaches it. The two selected callees,
`FUN_004692b0` (`press_callback_invoker`, its own section below) and `FUN_00469330`, are the press-side
pair; the analysis below is what they do to the callback slots they read.

```sh
cd tools/emu
.venv/bin/python press_callback_dispatch.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044c4d0` | `press_callback_dispatch` | One stack argument (ret 0x4), a message record, gated on `DAT_007a061c`. The unsigned word at the record's `+0xa` selects between two no-argument invokers: 1 reaches `FUN_004692b0`, 2 reaches `FUN_00469330`, anything else reaches neither. Then `+0x18` = 1, `+0x1c` = 0 and the record goes to `FUN_00420290`. XrefsTo: 0 sites (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
0044c4d0 PUSH EBP / MOV EBP,ESP
0044c4d3 CMP DWORD PTR [0x7a061c],0x0   ; gate read first
0044c4da JE  0044c511                  ; closed -> the epilogue, past both calls
0044c4dc PUSH ESI / MOV ESI,[EBP+8]    ; the record
0044c4e0 MOVZX EAX,WORD PTR [ESI+0xa]  ; unsigned word: the selects below are unsigned
0044c4e4 CMP AX,0x1 / JNE 0x44c4f1
0044c4ea CALL FUN_004692b0             ; no arguments
0044c4ef JMP 0x44c4fc
0044c4f1 CMP AX,0x2 / JNE 0x44c4fc     ; the second select
0044c4f7 CALL FUN_00469330             ; no arguments
0044c4fc PUSH ESI / MOV DWORD PTR [ESI+0x18],0x1
0044c504 MOV DWORD PTR [ESI+0x1c],0x0
0044c50b CALL FUN_00420290             ; the record, as handled
0044c510 POP ESI / POP EBP / RET 0x4
```

## The two invokers and where their pointers come from

Both callees have one shape and no arguments: read a global callback pointer, return when it is null,
check it with `IsBadCodePtr`, report through `d2d_assert_caller_address` plus `FUN_00681e09(-1)` when
that check fails, and otherwise tail-jump into the pointer.

| Invoker | Pointer read | Constant pushed before reporting |
|---|---|---|
| `FUN_004692b0` (word 1) | `DAT_007a7414` | `0x350` |
| `FUN_00469330` (word 2) | `DAT_007a7410` | `0x369` |

The pushed constant is not read by the reporter: names.tsv describes `FUN_00408090`
(`assert_caller_address`) as returning its own return address, with the argument at the call left
unread, so these two numbers are what each site carries rather than a line it consults.

`FUN_004694a0` installs both slots. It walks the 114-record table at `0x7a6f90` that
[controls.md](controls.md) describes as `{i32 function, u16 key, i32 slot}`, and for a record whose
key is one of `0x100..0x104` — the mouse's buttons and wheel directions in that doc — it stores a
pointer taken from the 12-byte handler table at `0x712698`, which that doc names
`{press, release, flag}`:

- key `0x101`: `DAT_007a7414 = 0x712698[idx*3]` (the press field), `DAT_007a6b14 = 0x71269c[idx*3]`
  (the release field);
- key `0x102`: `DAT_007a7410 = 0x712698[idx*3]`, `DAT_007a6f8c = 0x71269c[idx*3]`.

`0x71269c` is four bytes past the table base, i.e. the release field of the same triple, which is what
the sibling `FUN_0044c520` reaches — see [release-callback-dispatch.md](release-callback-dispatch.md).

So this function dispatches into the press-side handler of one of two control codes that controls.md
lists as mouse buttons. What the record word at `+0xa` means beyond selecting between them is not
established by this trace: structs.tsv names no field there, and it sits in the upper half of the
dword at `+0x8`, which that file names `wParam`.

### `FUN_004692b0` (`press_callback_invoker`) invokes `DAT_007a7414`

No arguments, verified from the disassembly of `0x4692b0..0x4692e9`: it reads `DAT_007a7414`; a null
pointer returns at once. A stored pointer goes to `IsBadCodePtr` (the import at `0x6cc34c`, resolved
with pefile); the report on line 0x350 plus `FUN_00681e09(-1)` follows a failed check, and a good one is
tail-jumped into.

`tools/emu/press_callback_invoker.py` writes both globals per case (the press one holds a marker
address, the other 0 or a second marker), scripts `IsBadCodePtr` through its import slot, and gives each
marker address a recording stub-slot handler — jumping into the STUB region lands in emu's own RET
machinery. The observations are the event log: the `IsBadCodePtr` argument, the report's line and text,
exit's code, and which marker address got jumped into; three fixed cases walk null, bad code and a good
pointer, and five planted defects diverge on one fixed case each.

Run: `cd tools/emu && .venv/bin/python press_callback_invoker.py --exe ../../../deps/bin/game.exe --mutation-check`

## Oracle

`tools/emu/press_callback_dispatch.py` runs the function with its three callees replaced by recording
stand-ins, so nothing depends on a callback slot being populated: the observations are which invoker
ran, its order relative to the notify, both record fields and the pointer handed to `FUN_00420290`.
The record is filled with a sentinel first so a skipped write shows up, and the gate is written per
case.

Fixed cases hold the closed gate plus words 0, 1, 2, 3, `0x7FFF`, `0x8000` and `0xFFFF`; random cases
draw the gate and any 16-bit word. Four mutants are planted — an inverted gate, the two invokers' codes
swapped, the notify call dropped, and the handled flag left at its sentinel — and each is caught on its
own fixed case at `--count 1` as well as on the default run.

One limit is stated rather than probed away: words with the high bit set fail both compares whether
the load is `movzx` or `movswl`, so this function's signedness of the word cannot be distinguished by
execution and is taken from the disassembly instead.