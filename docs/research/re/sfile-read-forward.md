# The Storm read forwarder, `FUN_00406900`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x406900 0x406922` and `XrefsTo 0x406900` on 2026-12-18.
d2d has no counterpart of it: the port calls `SFileReadFileEx` through its own
Storm binding. The oracle is `tools/emu/sfile_read_forward.py`; it runs
game.exe's own code with no files and no MPQs:

```sh
cd tools/emu && .venv/bin/python sfile_read_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406900` | `sfile_read_forward` | SFILE.CPP thunk (ECX a Storm record, EDX the buffer, five stack words: count, bytes-read out, overlapped, mask, unused; `RET 0x14`): pushes them in the callee's order and calls `FUN_0041aad0` with no check of its own | no counterpart (Storm) |

## `FUN_00406900` (`sfile_read_forward`)

34 bytes:

```
PUSH EBP
MOV  EBP,ESP
MOV  EAX,[EBP+0x14]     ; the fourth stack word, the mask
PUSH EAX
MOV  EAX,[EBP+0x18]     ; the fifth stack word, unused
PUSH EAX
MOV  EAX,[EBP+0x10]     ; the third
PUSH EAX
MOV  EAX,[EBP+0xc]      ; the second, the bytes-read out pointer
PUSH EAX
MOV  EAX,[EBP+8]        ; the first, the count
PUSH EAX
PUSH EDX                ; the buffer
PUSH ECX                ; the record
CALL FUN_0041aad0       ; SFileReadFileEx2
POP  EBP
RET  0x14
```

The bytes are `558bec8b4514508b4518508b4510508b450c508b4508505251e8b2410100
5dc21400`. The callee reads its record at `[EBP+8]` and its buffer at
`[EBP+0xc]` (storm-file.md:104 lists its seven arguments), so the two last
pushes place ECX and EDX where the callee's first two arguments go. The thunk
adds no check: what it forwards is the whole of its contract, and the answers
come from the callee.

The sibling thunk `FUN_0041b050` (`sfile_read5`, frontier-ring.md:216) pushes
two extra zero words for the same callee; this one forwards its five words.

`XrefsTo 0x406900` lists eight call sites: `00516fd4` in the region
`file_read_error_name` cites (src-frontier.md:218), two in
`d2d_async_data_create` (`0040a793`, `0040a7b6`), `FUN_00430cd0`, two in
`FUN_005fe990` (`005feac6`, `005feb1e`) and two in `FUN_0060bf20`
(`0060bf4f`, `0060bfa8`).

## What the callee answers

Measured 2026-12-18 with `tools/emu/sfile_read_forward.py`: a Storm record
whose +0x110 field holds a loose Win32 handle, the `ReadFile` import scripted to
answer with a fixed number of bytes, and the I/O-error policy global
`0x70834c` set per case.

- A read that fills the count answers 1, writes the count into the bytes-read
  word and makes one `ReadFile(handle, buffer, count, &got, 0)`; no
  `SetFilePointer` runs.
- A short but successful read answers 0, writes the bytes it got into the
  bytes-read word and reports Storm error 0x26 through `FUN_0041c340`.
- A zero count answers 1 with the word at 0 and makes no import call.
- A null buffer (EDX 0) answers 0 and reports error 0x57 without reading.
- A failed `ReadFile` follows the policy at `0x70834c`: policy 0 answers 0
  after one attempt; policy 1 also answers 0 after one attempt when the
  callback hook `DAT_00779030` is null; policy 2 reports each failure through
  `FUN_0041caf0` and retries until a read succeeds; any other value retries
  without reporting. The oracle therefore scripts one failure then success at
  policy 2, and a single failing attempt at policies 0 and 1, so each call
  reaches `RET 0x14`.

## The oracle

`tools/emu/sfile_read_forward.py` builds the record, scripts the import and
calls the thunk natively. Each case carries a sentinel in the buffer past the
scripted bytes, so a wrong length shows up as different contents, and each case
checks the return value, the bytes-read word, the `FUN_0041c340` and
`FUN_0041caf0` reports, the `ReadFile` call list and the buffer's contents and
tail.

The fixed cases are a read that fills its count, a short success, an empty
file, a zero count, one failed read then success at the stock policy 2, a
single failed read at policy 0, a single failed read at policy 1, a 16-byte
read, a 3-byte read, a short read of a larger buffer and a read that fills its
count under retry policy 1; the rest up to `--count` are random and draw a
count from 0 to 256, a first-attempt failure and a policy. The `--mutation-check` run
(`tools/emu/sfile_read_forward.py --exe /path/to/game.exe --mutation-check`,
2026-12-18) prints `ok: 32 calls of FUN_00406900`, one `caught <claim>` line
per mutant (`flag_inverted`, `out_zeroed`, `short_not_reported`, `error_always`,
`count_plus_one`, `buffer_shifted`, `handle_slot_wrong`, `policy_cleared`,
`short_not_retried` and `short_error_wrong`) and `mutants ok`; `--count 1` gives
the fixed-case run with the same caught lines. Each oracle call checks
`EIP == emu.RET_MAGIC` and the expected final ESP before comparing outputs.