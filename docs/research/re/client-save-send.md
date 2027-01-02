# FUN_0052e110 — `client_save_send`

The net-family save sender: it flushes the buffered game-state save of one client in
opcode-0xb3 chunks over the connection. The function takes ESI as a live-in client
pointer and one stack argument that only its drop path consumes; `RET 4` ends the
range 0x52e110..0x52e256, which holds 327 bytes (the final `RET 4` starts at 0x52e254). net-join.md's Send section describes its cadence as
one chunk per six calls, sent "from each flush when FUN_00538fc0 finds flag 0x10
set and a buffer". XrefsTo on 2026-12-15 found four callers: `FUN_0052e9c0` (0x52ea54),
`FUN_0052e320` (0x52e386), `FUN_0052e2a0` (0x52e301) and `FUN_005303d0` (0x530481).
Three of the four drain in a loop while `client_save_ready` answers nonzero — after
the call they re-run it and jump back while it holds — and each pushes the save-holder's
owner (`[outer+0x6a]` gates on 1 or 2 at three of the sites) as that stack argument.

## Gate, counter, buffer

The entry runs `client_save_ready(ESI)` — bit 0x10 of +0x3d4 plus a buffer at +0x17c,
verified by clients_small.py — and exits when it answers zero. The counter at
`[client+0x184]` then picks the path:

    0052e125  MOV EAX,[ESI + 0x184]
    0052e12d  JE send_path          ; zero: reload to 5 and send below
    0052e12f  ADD EAX,-1            ; otherwise step the counter down...
    0052e132  MOV [ESI + 0x184],EAX ; ...and return with no chunk

The send path reloads the counter to 5 before anything else, so a null buffer exits
having moved that counter — state the oracle checks. `FUN_00538f10`
(`client_save_free`) clears +0x17c/+0x180/+0x184/+0x188 and bit 4 of +0x3d4, which is
why a completed flush stops future sends rather than this function's own fields.

## The chunk header

The allocation comes from `FUN_0040b430` (alloc_checked in names.tsv) with file id
0x6d5d1c, line 0x904 and the context word `[client+0x1a8]+0x1c` in ECX; EDX carries
code 0x107. The header is seven bytes and its length field is a signed clamp:

    0052e167  CMP EBX,0xff          ; remaining = size at +0x180 minus sent at +0x188
    0052e173  MOV EBX,0xff          ; anything not below it, and the whole payload is capped
    0052e199  MOV [EDI],0xb3        ; the opcode
    0052e1a9  SETE CL               ; one when nothing was sent yet...
    0052e1ae  MOV [EDI+2],CL        ; ...the first-chunk flag
    0052e1b7  MOV [EDI+3],EDX       ; the total size, read before the accumulator moves

A count of zero skips the byte copy entirely (`TEST EBX/EBX` then `JLE` at 0x52e1ba),
so a buffer with nothing left to send still produces a header-only chunk — no payload bytes,
length field zero — when the counter happens to be at zero.

## Send, bookkeeping, drop

`CALL FUN_0052b330` at 0x52e1e0 with the stack layout `0, socket,
chunk pointer, 7+length`; EDX holds a stale word there and is not part of the call. A
zero answer is a failure:

    success   sent += length; once sent equals +0x180, the drained buffer runs client_save_free;
              the error counter at +0x1c4 clears either way
    failure   the error counter steps up instead

Both paths meet at the tail: `FUN_0040b480` logs the chunk free under line 0x92a with
the context word reloaded, then a signed comparison of the error counter against three
(`CMP DWORD[ESI+0x1c4],3; JGE`) runs the drop when three sends in a row have failed —
`client_save_free` followed by `FUN_0052caf0`, which net-join.md documents as saving
and removing the client. The stack argument arrives in ECX for that call, so what the
caller pushed (the session pointer at three sites, `FUN_0052e320`'s first parameter at
the fourth) reaches the drop unchanged.

## Oracle

`tools/emu/client_save_send.py` calls it once per case with hooked `client_save_ready`,
`client_save_free`, the allocation, the log free, `FUN_0052b330` and the drop, and diffs
the event list, the counter/sent/error fields and the exact chunk bytes against a Python
model. The nine mutants — wrong opcode, a 254 cap, an inverted first flag, the sent value
in place of the size word, payload copied from the buffer head, the error counter left as-is on success,
a drop threshold of four, a reload to six, and a send length without the header — each of them caught on seed 1 at 300 cases. Measured 2026-12-15 on game.exe sha256 631066c1…adaaf with `cd tools/emu && .venv/bin/python client_save_send.py --exe <game.exe> --mutation-check`;
gaps status: oracle.

## Save-buffer CRC wrapper (`FUN_00531e30`)

`FUN_00531e30` (114 bytes, fastcall: `ECX` save buffer, `EDX` byte length,
`RET 0`; callers `FUN_00531eb0` and `FUN_00538ce0`) computes the save
checksum used to test whether a client's save changed.  It reads the u32
version word at buffer `+0x04`:

- When `version > 0x5b` (unsigned `CMP EDI, 0x5b; JBE` at `0x531e42..0x531e4e`),
  it saves the four dwords at offsets `+0x0c`, `+0x30`, `+0x34`, and `+0xab`
  on the stack and zeroes all four in place before hashing.
- Calls `FUN_006c99f6(ECX=buffer, EDX=length)` (IEEE CRC-32 over table
  `0x6fd3e8`).
- When `version > 0x5b` (unsigned), restores all four saved dwords in place
  and returns the CRC-32 in `EAX`.  Versions `<= 0x5b` are hashed verbatim
  without masking.

Verified by `cd tools/emu && uv run python save_crc_mask.py --exe <game.exe> --mutation-check`
(10 cases over versions `0`, `0x5b`, `0x5c`, `0x60`, `0x80000000`, `0xffffffff`
and direct `FUN_006c99f6` buffers, catching all 9 bytecode mutations).

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_006c99f6` | CRC-32 by the table 0x6fd3e8 (start and end inverted). Its one use is whether the save sent back to a joiner changed (`FUN_00531e30`) | the system zlib's crc32 (components/screenshot, mpq) |
