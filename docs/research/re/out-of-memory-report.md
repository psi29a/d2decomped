# Out-of-memory report `FUN_00409020`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x409020..0x4091a1` with Ghidra headless (Disasm, 2026-12-21).
`XrefsTo 0x409020` the same day found seven call sites, and six of them sit in the
pool family names.tsv already carries: `d2d_pool_block_add` at `0x4093c6`,
`d2d_pool_big_alloc` at `0x409797`, `d2d_pool_block_remove` at `0x409592` and
pool_system_create (`FUN_00409dd0`) at `0x409e55`; two more are inside the unnamed
block take path `FUN_004095e0` (at `0x40962c` and `0x4096ea`), and one is in
`FUN_004098b0` at `0x409954`, the resize path pool_grow_block names. The name below
is the one the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python out_of_memory_report.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00409020` | `out_of_memory_report` | Cdecl: a format word at `[EBP+8]` and the arguments above it; no stack cleanup, plain RET. Reserves 0x1044 bytes through the stack probe, formats the message with the wrapper at `0x682da1`, then logs lines through log_printf_to and six comma-grouped memory-status fields | not compared (the callers are covered by runtime-support.md and frontier-ring.md) |

## The disassembly

```text
00409020 PUSH EBP / 00409021 MOV EBP,ESP
00409023 MOV EAX,0x1044 / 00409028 CALL 6831b0          ; __alloca_probe reserves 0x1044
0040902d MOV EAX,[749de0] / XOR EAX,EBP / MOV [EBP-0x4],EAX  ; the stack cookie at [EBP-4]
00409037 MOV ECX,[EBP+8] / LEA EAX,[EBP+0xc]            ; the va_list is the args above [EBP+8]
0040903d PUSH EAX / PUSH ECX / LEA EDX,[EBP-0x1024] / PUSH EDX
00409046 CALL 682da1                                   ; the formatted-write wrapper: buffer, fmt, va_list
0040904b PUSH 6cd454 (56 dashes) / PUSH 6cc837 ("") / CALL 410660     ; log_printf_to("", "-----...")
0040905a PUSH 6cd43c ("ERROR: Out of memory!") / PUSH 6cc837 / CALL 410660
00409069 LEA EAX,[EBP-0x1024] / PUSH EAX / PUSH 6ffc58 ("%s") / PUSH 6cc837 / CALL 410660
0040907f ADD ESP,0x28                                 ; the wrapper and the three log lines clean up here
00409082 LEA ECX,[EBP-0x1044] / PUSH ECX / CALL [6cc1f4]              ; stdcall GlobalMemoryStatus(&status)
0040908f MOV EDX,[EBP-0x103c]                         ; status+8 dwTotalPhys; each field +4 further down
00409095 PUSH 0 / PUSH EDX / MOV EDX,0x20 / LEA ECX,[EBP-0x24] / CALL 411540   ; the comma formatter
004090a5 PUSH EAX (dst) / PUSH 6cd424 ("total physical:     %s") / PUSH 6cc837 / CALL 410660
       ; five more blocks read status+12, +16, +20, +24 and +28 through the same
       ; destination at [EBP-0x24] with labels at 6cd40c, 6cd3f4, 6cd3dc, 6cd3c4
       ; and 6cd3ac ("available/total page/virtual")
00409182 PUSH 6cc837 / PUSH 6cc837 / CALL 410660      ; a trailing empty message line
00409191 MOV ECX,[EBP-4] / XOR ECX,EBP / ADD ESP,0x14 / CALL 681a48   ; __security_check_cookie
0040919e MOV ESP,EBP / POP EBP / RET
```

## What it does

The function is the shared out-of-memory reporter of the pool family. Each caller
pushes a message format and its own words on the stack (the two in `FUN_004095e0`
report the tag and code that failed, as one example), then hands control here;
the va_list it passes to the wrapper is simply `[EBP+0xc]`, so the caller's words
stay above the frame until after the formatted write at `FRAME-0x1024`.

The body logs five lines through log_printf_to with the empty-string log id: a run
of 56 dashes, `ERROR: Out of memory!`, and the caller's message under `%s`. It
then runs one stdcall `GlobalMemoryStatus` (the IAT word at `0x6cc1f4`) into the
block at `FRAME-0x1044` that sits directly under the message buffer, and logs six
labelled lines whose values pass through `FUN_00411540`, a comma-grouping unsigned
formatter with a fixed destination word at `FRAME-0x24` (width 0x20, the zero field
and the value on the stack, RET 8). Each converted string is logged under its own
label - total and available physical, page and virtual, in that order - and one
final empty-message line ends the report before the usual cookie exchange with
`__security_check_cookie`.

Two frame details are easy to lose: `__alloca_probe` saves the incoming ECX at
`[FRAME-8]`, which lands inside the last four bytes of the formatter's destination
slot, and the six conversions write over one shared 32-byte destination, so each
converted string's trailing NUL leaves residue under the next one.

## The oracle

`tools/emu/out_of_memory_report.py` runs the function on scripted callers with the
three helpers hooked (the formatted-write wrapper, log_printf_to and `FUN_00411540`)
and `GlobalMemoryStatus` scripted through the IAT, then diffs the real frame's
window `[FRAME-0x1044, FRAME)` against a model: the planted pattern, the message at
`FRAME-0x1024`, each formatted field replayed over the shared destination, the
probe-saved ECX word and the canary slot. The register state (EBX/ECX/ESI/EDI, the
final ESP) is compared too. Nine fixed cases cover the label order, the empty and
oversized messages and the formatter's zero and star paths; random cases draw
formats with `s`/`d`/`u`/`%` conversions at random widths over random status fields.

```text
ok: 60 cases for FUN_00409020 out_of_memory_report (9 of them fixed)
mutation-check: 16 of 16 mutations caught   (--count 1 repeats it on the 9 fixed cases)
```

`--mutation-check` plants defects one at a time in the model - dropping the probe's
saved-ECX word, leaving the raw cookie in the final ECX register or the canary slot,
reversing the label order, mis-grouping the comma formatter - and requires each to be
caught. Run 2026-12-21, seed 20261221.