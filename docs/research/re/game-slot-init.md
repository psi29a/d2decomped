# game_slot_init — FUN_00564a00 (game.exe 1.14d)

`FUN_00564a00` (0x564a00..0x564b1b, `RET 4`, ECX the record, EDX a value,
one stack word) fills a 0x14-byte slot record and moves the slot block's
node to the head of the list at `0x88c788`. The callers `FUN_00530930`
(0x530bc6) and `FUN_00530bf0` (0x530e5b) allocate the record with
`FUN_0040b380` (size 0x14) and pass EDX 0 plus a pointer word:

```asm
00564a00  PUSH EBX / PUSH ESI / PUSH EDI ; EBX = record, ESI = EDX
          record+0 = timer_now ()        ; 0x564340
          record+4 = EDX ; record+8 = the stack word
00564a16  PUSH 0x88caa8 ; CALL [EnterCriticalSection]   ; IAT 0x6cc218
00564a27  [0x88c788] == 0: [0x88c788] = [0x88c78c] = 0x88c788
          (the list initialises to a self-loop); Leave; return 0
00564a52  node = [0x88c78c]; node the sentinel (0x88c788) or null:
          Leave; return 0
00564a6c  block = node - 0x10; index = [block]; count word = [block+4]
00564a7c  EnterCriticalSection (0x88c7a8 + 24*index)     ; the slot section
00564ab1  record+0xc = block+8; t = [block+0xc]; record+0x10 = t;
          [t] = record+0xc; [block+0xc] = record+0xc
00564acb  LeaveCriticalSection (0x88c7a8 + 24*index)
00564ad6  [block+4] += 1; [0x88c79c] += 1                ; the move counter
00564ae4  unlink node: [[node]+4] = [node+4]; [[node+4]] = [node]
00564aee  head = [0x88c788] (re-read after the unlink); the node joins
          after it: [node] = head; [node+4] = [head+4];
          [[head+4]] = node; [head+4] = node
00564b0a  LeaveCriticalSection (0x88caa8); return 1
```

The record is 0x14 bytes: the creation time (`timer_now`), the EDX value,
the caller's pointer word, and the two link words `+0xc`/`+0x10` that
anchor the block's second link on the record. The block header at
`node-0x10` carries the slot index (picking one of the 24-byte critical
sections at `0x88c7a8`) and a use count. `unnamed-frontier.md` lists this
function among the slot fillers reading `0x88c788..0x88caa8`.

## Oracle

`tools/emu/game_slot_init.py` seeds the record, the slot block, the link
word and the node chain as fixtures, and seeds the globals at
`0x88c788..0x88c79c` per case (the next case resets them). `timer_now` is
hooked; the IAT slots for `EnterCriticalSection`/`LeaveCriticalSection`
point at logging stubs. The model replays the same pointer writes in the
same order on a mirror of the fixture regions; the observables are the
final value of each watched dword, the logged enter/leave calls with their
arguments, and EAX (0 on the three early exits, 1 after the move). 9 fixed
cases; 17 planted model defects, each caught at `--count 1` and at the
default count.

Trace date: 2026-12-16.