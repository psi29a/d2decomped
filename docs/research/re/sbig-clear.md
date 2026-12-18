# FUN_00421d80 — `sbig_clear`

Traced 2026-12-17 with tools/emu/sbig_clear.py. 129 bytes (`0x421d80..0x421e01`).
XrefsTo found two callers, both deleters of composite records: `FUN_00424e40`
(`sbig_delete`, names.tsv) at 0x424e4d and `FUN_00423820` (`sbig_delete_flagged`)
at 0x423826. `FUN_00423820` calls it unconditionally with its pointer in ECX, even when
that pointer is 0; `FUN_00424e40` returns at 0x424e61 without calling it (or
freeing) when its `[EBP+8]` pointer is zero, and otherwise calls it at 0x424e4d
("delete", chat-ignorelist.md:176).

## Disassembly (0x421d80..0x421e01)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00421d80..9e | `PUSH EBP` .. canary, `LEA EAX,[EBP-0xc]` / `MOV FS:[0],EAX` | SEH frame: pushes `-1` and the immediate `0x6c9f58` (a small thunk; the record's handler field), saves the old `FS:[0]` chain at `[EBP-0xc]`, registers the record above it, saves ECX, ESI and the cookie XOR EBP |
| 00421da4..a6 | `MOV ESI,ECX` / `MOV [EBP-0x10],ESI` | the record goes to ESI (and stays saved on the frame) |
| 00421db1 | `MOV dword ptr [EBP-4],0x0` | overwrites the `-1` pushed at 00421d83; no later instruction reads the slot |
| 00421da9..dc4 | `MOV EAX,[ESI+0x160]` / `TEST` / four pushes / `CALL 0x412650` | when non-null, `SMemFree(buf, ".E" (0x708880), -2, 0)` frees the record's byte buffer at +0x160 |
| 00421dc9..dd6 | `PUSH 0x421810` / `PUSH 0x10` / `PUSH 0x14` / `LEA EAX,[ESI+0x14]` / `CALL 0x686ad1` | `eh_vector_destructor_iterator(base +0x14, stride 0x14, count 0x10, dtor sbig_free_digits)` — the iterator calls the destructor back to front over the sixteen 0x14-byte sub-numbers and ends on `RET 0x10` (0x686b19) |
| 00421ddb..dec | `MOV ESI,[ESI+0x8]` / `TEST` / four pushes / `CALL 0x412650` | when the number's own dword buffer at +8 is non-null, `SMemFree(buf, ".I" (0x708874), -2, 0)` frees it; ESI is reloaded with that pointer meanwhile |
| 00421df1..e00 | `MOV ECX,[EBP-0xc]` / `MOV FS:[0],ECX` / `POP ECX` / `POP ESI` / `MOV ESP,EBP` / `POP EBP` / `RET` | the SEH chain is restored; the first POP takes the cookie slot, so ECX comes back as `cookie XOR EBP` and not as the record; the saved ESI pop restores the caller's value over the reload; no stack arguments |

The `.E`/`.I` tags are the byte- and dword-buffer tags of source-sbig-arrays.md:9.
The record layout is the one `sbig_temps_ctor` builds (source-frontier.md:57): five
header dwords at +0..+0x13 (the number's own data buffer at +8), sixteen 0x14-byte
sub-numbers at +0x14..+0x154, then the byte-array header whose used count sits at
+0x15c and its buffer pointer at +0x160 — `sbig_bytes_copy_to` reads that same
pair through a record address (source-frontier.md). Nothing in this function
zeroes the two pointers it frees: they stay dangling for the caller's own free.

## Reading

`sbig_clear` is the shared first step of both composite-record deleters: free
the byte buffer, destroy the sixteen sub-numbers from last to first, free the
number's own dword buffer. EAX at the return is whatever the last executed
callee left — measured per case by the oracle (the `.I` free's answer when +8
is non-null, otherwise the iterator's) — and ECX comes back as the stack cookie
XOR the frame base rather than the record. The function takes no stack arguments
and is a plain RET. `FUN_00423820` ignores EAX, frees the record only when its
stack flag byte has bit 0 set and the pointer is nonzero, and returns the
pointer in EAX; `FUN_00424e40` skips the call and free on a zero pointer and
otherwise returns the record free's EAX.

## Oracle

    cd tools/emu && .venv/bin/python sbig_clear.py --exe /path/to/game.exe --mutation-check

SMemFree and the iterator are hooks: SMemFree answers a planted random value
keyed by its tag argument (which also proves which site fired), the iterator
answers one of its own. The model computes the event order, the arguments and
the tag identity from the record's fields before the call runs; it also checks
EAX (last callee's answer), ECX (cookie XOR frame base), ESI (the caller's value
despite the body's reload), ESP at the plain RET, the SEH chain pointer planted
at the TEB coming back, and the record's +8/+0x160 pointers surviving dangling.
Fixed cases cover both buffers set, each buffer null alone and both null; random
cases re-roll those choices. Thirteen planted defects — `tag_wrong_e`,
`iter_first`, `null_e_still_freed`, `null_i_still_freed`, `stride_wrong`,
`count_wrong`, `dtor_wrong`, `base_wrong`, `eax_first_free`, `esi_body_value`,
`ecx_is_object`, `chain_not_restored` and `fields_zeroed` — diverge on a fixed
case, so each is caught at the default count and at `--count 1`. The harness
also verifies the tag bytes at 0x708880/0x708874 against ".E"/".I" from
game.exe's own image.