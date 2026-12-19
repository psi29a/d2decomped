# SOURCE: packet split enqueue — game.exe 1.14d

`FUN_0052aeb0` is the local-mode send splitter: it walks a caller's buffer of
framed client packets, asks the receive-side parser how long each frame is,
copies each frame into its own 0x210-byte node, stamps the length and a tick,
and links the node onto the tail of the game queue `DAT_00882ce4` or the
system queue `DAT_00882cdc`, chosen by the frame's first id byte. The gaps row
(`build/gaps/functions.tsv`, regenerated 2026-12-18) reads 292 bytes, status
cited, two call sites and six callees, one caller ported; the queue file
attributes it to SRC/Client.cpp. Its status flips to oracle with this
document's companion `tools/emu/packet_split_enqueue.py`. Related rows:
`net-join.md:167` gives the send path `FUN_0052b330(mode, client, buf, len)`
with mode 2 and local delivery going through this function, `net-join.md:87`
documents the receive-side splitter `FUN_0052a8d0`, which takes each packet's
size from the same parser `FUN_0052b920`, and `net-join.md:104-106` records
the node layout (size at +0x204, tick at +0x208, next pointer at +0x20c) and
the 0xAF id split between the two queues.

Re-check the disassembly with:

```sh
H="${GHIDRA_INSTALL_DIR:+$GHIDRA_INSTALL_DIR/support/analyzeHeadless}"
if [ ! -x "$H" ]; then H=$(command -v ghidra-analyzeHeadless || command -v analyzeHeadless || echo "$(brew --prefix ghidra)/libexec/support/analyzeHeadless"); fi
"$H" tools/ghidra/project D2Decomp \
  -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts \
  -postScript Disasm 0x52aeb0 0x52afd4 /tmp/bk757-d.txt
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052aeb0` | `packet_split_enqueue` | plain call, no stack words; ECX the buffer, EDX the signed byte count. While the count is positive: allocate a 0x210-byte node (`FUN_0040b380`, file `.\SRC\Client.cpp` at `0x6e0400`, line 0x1FD), ask the parser (`FUN_0052b920`, ECX the cursor, EDX the remaining count, a stack word for the length out, RET 4); a false answer ends the walk quietly. A length above 0x204 dies at line 0x203, a length of zero at line 0x204. Copy the length bytes into the node (`FUN_006829c0`, three stack words, the caller pops them), stamp +0x204 = length, +0x208 = `GetTickCount()` (import slot `0x6cc260`), +0x20c = 0, then pick the queue by the first byte: below 0xAF the game queue head `DAT_00882ce4`, 0xAF..0xB4 the system queue head `DAT_00882cdc`, 0xB5 or above dies at line 0x217 after the copy and stamps. Empty head takes the node; otherwise walk +0x20c to the tail and link there. Then count -= length, cursor += length | no counterpart: the ported tree has no client send queue; `net-join.md:167` describes the send path around it |

The name follows the two queues and the splitter's job: frames are split out
of one caller buffer and enqueued, one node each. `net-join.md:87` calls the
receive-side sibling the splitter; this one is its send-side twin, feeding the
same node layout and the same two queue heads that the queue readers
(`net-join.md:107`, `FUN_0052a8b0` and `FUN_0052a890`) drain.

## FUN_0052aeb0

Head bytes at `0x52aeb0`:
`55 8b ec 51 53 8b da 85 db 57 8b f9 0f 8e e3 00` — PUSH EBP; MOV EBP,ESP;
PUSH ECX/EBX; MOV EBX,EDX (count); TEST EBX,EBX; PUSH EDI; MOV EDI,ECX
(buffer); JLE past the loop, so a zero or negative count is quiet.

```text
0052aec3  CALL 0x40b380             ; ECX 0x210, EDX 0x6e0400, line 0x1FD, flag 0 (RET 8)
0052aee3  CALL 0x52b920             ; ECX cursor, EDX count, &ebp-4 out -> length or 0
0052aee8  TEST EAX,EAX ; JZ 0x52afa4 ; false ends the walk, epilogue
0052aef3  CMP EAX,0x204 ; JA 0x52afab ; unsigned: length above 0x204 dies at 0x203
0052af00  JLE 0x52afca              ; length zero dies at 0x204
0052af09  CALL 0x6829c0             ; node, cursor, length on the stack; caller ADD ESP,0xc
0052af1a  CALL dword ptr [0x6cc260] ; GetTickCount(); +0x204 = length, +0x208 = tick, +0x20c = 0
0052af32  CMP CL,0xaf ; JNC ...     ; byte below 0xAF -> head DAT_00882ce4
0052af41  CMP CL,0xb5 ; JNC 0x52afd8 ; byte 0xB5 or above dies at 0x217
0052af4e  JNZ 0x52af6a              ; head taken: walk +0x20c to the tail, link
0052af55  MOV [0x882ce4],ESI        ; or become the game/system queue head
0052af98  SUB EBX,EAX ; ADD EDI,EAX ; count -= length, cursor += length
0052af9e  JG 0x52aec3               ; signed: loop while the count stays positive
0052afaa  RET                       ; no stack words
0052afab  PUSH 0x203 ; ...          ; error triad: line, FUN_00408090, FUN_00408a60, exit
0052afd1  PUSH 0x21e ; JMP 0x52afb0 ; dead code: no path reaches it
0052afd8  PUSH 0x217 ; JMP 0x52afb0 ; the 0xB5-byte site, same triad
```

Each error site pushes its line, calls `FUN_00408090` — which returns its own
return address, `0x52afb5`, at each site — then `FUN_00408a60` with the
empty string at `0x6cc837` and that address, and exits through
`FUN_00681e09(-1)`. The queue-pick tests re-read the first byte after the
head test (`0x52af50`..`0x52af62`) so an empty head links into the queue the
byte chose. The loop's exit test at `0x52af9e` is signed (`JG`), which is why
a negative count returns at once.

## Callees

- `FUN_0040b380`: the debug allocator — ECX the size, EDX the file string,
  two stack words (line, flag), callee pops them (RET 8). Hooked in the
  oracle: it records size, string, line and flag, returns a fresh block, and
  the function stores the node pointer at `[EBP-4]`'s neighbour register ESI.
- `FUN_0052b920` (the parser, `net-join.md:87`): a false answer for an empty
  count or an id above the table at `DAT_00730ae8`; a true answer writes the
  frame length through the stack word. Hooked: the case's script supplies the
  answers in order; once the script runs dry the hook answers false.
- `FUN_006829c0`: the copy — node, cursor and length on the stack, the caller
  pops `0xc`. Hooked: it copies from the pattern buffer and records the pair.
- The import slot `0x6cc260` (`GetTickCount`): hooked through a stub so the
  tick stamp is the case's value.
- `FUN_00408090` (`assert_caller_address`, `names.tsv:21`): four bytes,
  returns its own return address; `runtime-support.md` "The internal-error
  path" records why the pushed line is a source line for the reader and the
  reported value is a code address. Hooked: it returns `0x52afb5`.
- `FUN_00408a60` (the report) and `FUN_00681e09` (exit): hooked to record the
  pair and stop the run.

## Callers

XrefsTo on `0x52aeb0` (2026-12-18) gives two sites:

- `0x52b383` in `FUN_0052b330`, the send path (`net-join.md:167`):
  `len > 0x204` is fatal through the same triad (line 0x158); the local-mode
  gate `FUN_0052b7e0` reads `DAT_00882d10` — the mode word
  `net_store_882d10` (`names.tsv:2016`) writes at init — and mode 2 and local
  delivery call this function, then return the length.
- `0x52b0e8` in `FUN_0052b0e0`: a wrapper — it moves EDX into ECX, loads the
  stack word into EDX, calls this function and returns 1 (RET 4).

The queue heads this function writes are drained by `FUN_0052a8b0` (system)
and `FUN_0052a890` (game), both through `FUN_0052b820` and under the lock at
`0x882ce8` (`net-join.md:107`), zeroed by `FUN_0052a750` at init and freed by
`net_close_sequence` (`FUN_0052a7e0`, `names.tsv:2013`) through
`FUN_0052b8b0`.

## Reproducing

```sh
cd tools/emu
.venv/bin/python packet_split_enqueue.py --exe /path/to/game.exe --mutation-check
```

200 cases and 20 planted defects, 15 of the cases fixed: the quiet zero and
negative count, one record per bucket with both bounds (0xAF and 0xB4), the
longest legal record (0x204) and the two length errors (0x205 at line 0x203,
zero at line 0x204), the 0xB5 byte dying at line 0x217 after the copy, seeded
tails in both queues, the parser running dry, a length past the remaining
count, a huge length 0x80000001 and an A,B,A mix. The mutants:
max_len_off_by_one, zero_len_accepted, huge_len_signed, error_lines_swapped,
bucket_low_threshold, bucket_high_threshold, bucket_lists_swapped,
append_at_head, tail_next_not_zero, seed_order_ignored, copy_src_ahead,
copy_len_minus_one, parser_size_not_shrunk, offset_not_advanced,
bucket_byte_ahead, tick_not_stamped, len_not_stamped, alloc_line_wrong,
loop_exit_unsigned, error_after_link_217. `--count 1` runs the 15 fixed cases
only.