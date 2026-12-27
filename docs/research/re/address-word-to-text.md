# SOURCE: address word to text — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-16
(`python3 tools/gaps.py`; the function is cited by name and address in
[mcp-connect.md](mcp-connect.md), which describes it as turning a server's
address into dotted text) but had no oracle of its own. It sits between
`safesock_fields` at `0x40e0b0` and `host_address_string` at `0x40e0d0` in
names.tsv address order; the queue entry that brought it here is T487 of the
workspace TODO.md. Re-check with `tools/ghidra/fn.py <address>`. The **d2d**
column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040e080` | `address_word_to_text` | ECX = a pointer to one address word; no stack word, plain `RET`. The pointer is pushed and handed to the thunk at `0x6b013e` (the delay-import slot game-functions.tsv lists as `Ordinal_1260`, word to text), whose callee pops its own argument — the convention `host_address_string.py` proves for this thunk. The NUL-terminated text the thunk answers is copied byte by byte, NUL included, into the static buffer at `0x75d020`, and EAX comes back holding that buffer's address; EDX ends one past the last copied byte. Run: `cd tools/emu && .venv/bin/python address_word_to_text.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0040e080` (`0x40e080..0x40e0a3`, 36 bytes, read 2026-12-16 with `Disasm`)
is

    0040e080  PUSH ECX                       ; the pointer to one address word
    0040e081  CALL 0x006b013e                ; Ordinal_1260, word to text; the callee pops it
    0040e086  MOV EDX,0x75d020               ; the static destination buffer
    0040e08b  JMP 0x0040e090                 ; over three padding bytes (8d 49 00)
    0040e090  MOV CL,byte ptr [EAX]          ; the copy loop: one byte at a time
    0040e092  MOV byte ptr [EDX],CL
    0040e094  ADD EAX,0x1
    0040e097  ADD EDX,0x1
    0040e09a  TEST CL,CL
    0040e09c  JNZ 0x0040e090                 ; runs through the NUL and one past it
    0040e09e  MOV EAX,0x75d020               ; the answer is the buffer, not the text pointer
    0040e0a3  RET

`DumpBytes 0x40e080 0x40e0a5 0x26` (2026-12-16) gives the bytes

    51 e8 b8 20 2a 00 ba 20 d0 75 00 eb 03 8d 49 00
    8a 08 88 0a 83 c0 01 83 c2 01 84 c9 75 f2 b8 20
    d0 75 00 c3 cc

The `CALL` reaches `0x6b013e`; net-join.md already records that slot as a
delay-import (`Ordinal_1260`) and host_address_string.py (`host_address_string`
in names.tsv, `0x40e0d0`) hooks it with the callee popping one stack word, so
this function's pushed ECX is consumed there and its own `RET` pops only the
caller's return word. The copy starts at the text pointer the thunk answers
with (EAX) and stops after writing that pointer's NUL: a text whose first byte
is 0 leaves exactly one written byte, and bytes past an inner NUL of the source
stay uncopied because the loop tests the stored byte, not any length.

XrefsTo (`0x40e080`, 2026-12-16) gives five call sites in four functions, none
named in names.tsv: `0x443b59` and `0x443baa` inside `FUN_004439f0`,
`0x44a07d` inside `FUN_0044a070`, `0x44af98` inside `FUN_0044af30`, and
`0x44ac7a` in a range Ghidra leaves unanalysed. The two sites read at 2026-12-16
in `FUN_004439f0` load a pointer out of the record in ESI (`[ESI+0x78a477]`,
`[EBP-5]`) into ECX, call this function, and push its answer for the next call;
mcp-connect.md ties `FUN_0044af30`'s kind of reply to a server address held as
text at `0x7992cc`, with 0x12 bytes of such text copied on by `FUN_004135d0`.

The static buffer at `0x75d020` is the same region host_address_string's
answer uses ten words later (`0x75d040`); both live in .data and hold NUL-
terminated text.

## Verification

`tools/emu/address_word_to_text.py` runs the real bytes under Unicorn with the
thunk hooked: it records the pointer argument, answers with a text block the
oracle controls (its NUL followed by a filler tail so an overrun copy is
visible), and the model — written from the disassembly above — compares the
call log, EAX, EDX, ESP, EBP/ESI and the whole 32-byte window at `0x75d020`
against the pattern with the text plus its NUL over it. Fixed cases cover a
plain quad, an empty text with word 0, the longest quad text, an inner NUL with
bytes behind it, and a single-character text; random cases add other words and
texts. Planted defects: `word_text_call_dropped`, `arg_wrong`, `copy_dropped`,
`copy_stops_early`, `copy_overruns`, `buffer_address_wrong`, `ret_word_wrong`.

    cd tools/emu
    .venv/bin/python address_word_to_text.py --exe /path/to/game.exe --mutation-check