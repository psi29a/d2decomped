# The Storm handle check wrapper, `FUN_0041d1e0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x41d1e0 0x41d210`, `Disasm 0x41d010 0x41d080` and `XrefsTo
0x41d1e0` on 2026-12-22, with the two tag strings read through pefile. The
oracle is `tools/emu/storm_handle_check.py`; it runs game.exe's own code with
the callee hooked:

```sh
cd tools/emu && .venv/bin/python storm_handle_check.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d1e0` | `storm_handle_check` | Eighteen bytes: pushes EBP, reads its tag argument off the stack, forwards it to FUN_0041d010 with a second word of zero, passes the callee's EAX through and RET 4s its own word; plain frame teardown otherwise, then `cc` padding up to 0x41d200 | no counterpart found in d2d (not compared) |

## The eighteen bytes

```
PUSH EBP                       ; 55
MOV EBP,ESP                    ; 8b ec
MOV EAX,dword ptr [EBP + 0x8]  ; 8b 45 08   the tag argument
PUSH 0x0                       ; 6a 00
PUSH EAX                       ; 50
CALL 0x0041d010                ; e8 22 fe ff ff
POP EBP                        ; 5d
RET 0x4                        ; c2 04 00
```

The callee pops its two words itself — the wrapper has no cleanup after the
call. source-frontier.md:53 describes FUN_0041d010 as the Storm handle check
that reports a handle left unreleased, only with the `Internal`/`Debug Memory`
option; Disasm 0x41d010..0x41d080 on 2026-12-22 shows its frame gating on
DAT_0x779204/DAT_0x779200 and formatting through FUN_00413a40 with the tag as
its string. The wrapper lets the answer pass through untested, restores the
incoming EBP with POP and RET 4 pops its own tag word, so a caller cleans one
word and leaves the check's EAX standing.

## The tags and the callers

`XrefsTo 0x41d1e0` on 2026-12-22 lists two sites: `0x420251` in slog_destroy
(FUN_00420220, names.tsv), which pushes `0x6cff44` at `0x42024c` — the string
"HSLOG" there, matching source-frontier.md:53's "reported to Storm's handle
check `FUN_0041d1e0("HSLOG")`" for each log it closes — and `0x4122aa` in
FUN_00412240, which pushes `0x6cecfc`, the string "HSHEAP", when a record's
`+0x10` is nonzero and its `+4` compares unsigned at or above 0x80000000 (the
CMP/JC pair at 0x41229c..0x4122a3 on 2026-12-22). FUN_00412240 has no names.tsv
row, so it stays described by address.

## The oracle

The rig hooks FUN_0041d010 (the check pops its two word args), records the
event there — the entry-ESP offset (-16: the two pushes plus the call's own
return word), that return word (0x41d1ee) and the two argument words (the tag,
then zero) — and checks EAX on the way out together with a scratch buffer
nothing may touch, the caller's return word at the entry `ESP`, and the
registers, ESP and EIP. Three fixed cases give each tag with an answer that
differs from the incoming EAX and from zero; random cases add colliding values.

`--mutation-check` plants 15 defects in the model: `target_not_called`,
`esp_off_by_four_at_target`, `ret_word_clobbered`, `argument_order_swapped`,
`second_arg_is_one`, `final_eax_is_zero`, `ebx_is_zero`, `ecx_not_kept`,
`edx_is_zero`, `esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`,
`entry_word_missing`, `esp_off_by_four_after` and `heap_written`; the run
catches each of them at the default count and at `--count 1` (both runs on
2026-12-22).