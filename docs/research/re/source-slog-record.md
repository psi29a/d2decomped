# SOURCE SLog record — the record initialiser, its forwarder and a clearer

Trace date: 2026-11-25, the `FUN_0041f950` row added 2026-12-05. Two small
`SOURCE` functions (`build/gaps/functions.tsv`, module `SOURCE/?`) read from
the local Ghidra disassembly and checked against instruction bytes in
game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`.
The persistent oracles are `tools/emu/slog_record_forward.py` and
`tools/emu/slog_record_ctor_clear.py`:

```sh
tools/emu/.venv/bin/python tools/emu/slog_record_forward.py --exe /path/to/Game.exe --mutation-check
tools/emu/.venv/bin/python tools/emu/slog_record_ctor_clear.py --exe /path/to/Game.exe --mutation-check
```

The oracle validates the executable hash, requires EIP at the return sentinel
and a clean stack after the call, and exercises the entry directly with a
random 32-bit ECX argument. It hooks the record initialiser `FUN_0041f4a0` as
a no-op so only the forwarding is checked (the initialiser itself is a
separate concern: it builds the record's list fields and calls the CRT
constructor at 0x6869fc). It runs game.exe's own code; no MPQs or files are
used.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041f4a0` | `slog_record_init` | Fastcall, ECX a record object, plain RET. Calls the CRT vector constructor at `0x6869fc` with ECX = the object and the stack dwords `[obj+0x8], 0x18, 0x203, 0x41ee80, 0x41ee90` (return unused), then lays two eight-byte sentinels at `+0x3054` and `+0x3060` — each first dword points at itself, the second holds its inverse (`NOT`) — overwriting a zeroed word written just before at `+0x3058`/`+0x3064`. Zeroes `+0x3050`, `+0x305c` and `+0x3068`, sets the dword at `+0x4` to 1, and returns the object in EAX. Its three callers (`XrefsTo`, 2026-12-14) sit in this file: `slog_record_forward`, `slog_record_ctor_clear` and `FUN_0041f980` (which initialises a stack record at `[EBP-0xcb78]` around the packer `FUN_0041d920`/`FUN_0041f850`). Run: `cd tools/emu && .venv/bin/python slog_record_init.py --exe <game.exe> --mutation-check`. | no counterpart |
| `FUN_0041f920` | `slog_record_forward` | One-argument fastcall forwarder to the SLog record initialiser `FUN_0041f4a0`: saves the ECX argument (a record pointer) in ESI, calls the initialiser, and returns the saved argument unchanged in EAX (`PUSH ESI / MOV ESI,ECX / CALL 0x0041f4a0 / MOV EAX,ESI / POP ESI / RET`, 12 bytes). No callers found in the image (XrefsTo: 0). | no counterpart |
| `FUN_0041f950` | `slog_record_ctor_clear` | `ECX` object, `RET` with no cleanup: `PUSH ESI / MOV ESI,ECX / CALL 0x0041f4a0` (the initialiser `slog_record_forward` forwards to, and its answer is dropped), then 0x80 stores of a 0 dword at `+0x3474 + k * 0xc` for k = 0..0x7f (`LEA EAX,[ESI + 0x3474]` 0x41f958, `MOV ECX,0x80` 0x41f95e, the loop 0x41f963..0x41f96f), so the last entry sits at `+0x3a68` and the dword at `+0x3a74` keeps its content; `MOV EAX,ESI / POP ESI` hands the object back. One caller, `FUN_0041f9e0` (XrefsTo, 2026-12-05), which takes the object from `MOV EAX,0x3a80; CALL 0x6831b0` (0x41f9e3) and calls this at 0x41fa05 on `[EBP - 0x3a80]`. | no counterpart |

`FUN_0041f920` is a 12-byte forwarder. It does not store its argument; it
only calls the record initialiser `FUN_0041f4a0` (which builds the record's
list fields and calls the CRT constructor at 0x6869fc) and hands the argument
back to the caller. The observable state is the returned value in EAX and a
clean stack, since the single fastcall argument is pushed and popped around the
call. The oracle hooks `FUN_0041f4a0` so the test covers the forwarding on its
own; the initialiser's own behaviour is a separate concern.

## The clearer of the `+0x3474` table

`FUN_0041f950` (37 bytes, 14 instructions) is the forwarder's shape plus the
table clearing: `PUSH ESI`, `MOV ESI,ECX`, the initialiser call, then the loop
at 0x41f963 that stores a 0 dword, adds 0xc to the address and decrements the
counter loaded with 0x80, then `MOV EAX,ESI / POP ESI / RET`. The stores run
over 0x80 entries of 0xc bytes, `+0x3474` up to `+0x3a74`, inside the 0x3a80
bytes `FUN_0041f9e0` allocates for the object. The initialiser's answer does
not reach the return: `MOV EAX,ESI` at 0x41f971 reloads EAX from the object.

`tools/emu/slog_record_ctor_clear.py` runs game.exe's own code with the
initialiser `FUN_0041f4a0` hooked (a plain `RET`, so it pops nothing) and a
fresh random answer per case; the model expects that answer to be dropped. The
observables of a case are the hook events (the ECX and the EAX the initialiser
receives), the EAX of the return, the ESP the `RET` leaves, the ESI the
`POP ESI` restores, the 0x80 table dwords, the whole object block and a guard
block behind it. Eight fixed cases put the entry-register extremes (0, 1,
0x7fffffff, 0x80000000, 0xffffffff) on each of four object blocks, then random
cases up to `--count`. The loop carries no input-driven arm, so its boundaries
are the table's own: entry 0, entry 0x7f and the dword at `+0x3a74` past the
last entry, which the block comparison holds at its pattern on each case.
`--mutation-check` plants defects, one per hook fact, per returned value,
per register and per store shape (a kept first or last entry, a count one short
or one long, a 4 or an 8 step, a neighbouring table offset, one store past the
table, the hooked initialiser's own fields at `+0x3050`..`+0x3068`), and
requires each of them to be caught.
