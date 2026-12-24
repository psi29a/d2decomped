# FUN_00410340 — `log_message_append`

The log queue entry. log-record.md:79 calls it the log queue entry and notes
its `RET 0xc` at `0x410539` pops its three stack words; log-manager.md:7 puts
the queue and its thread in unnamed-frontier.md. `XrefsTo 0x410340` on
2026-12-18 lists five call sites, each one a log writer.

## Shape

Read from `0x410340..0x410539`, 2026-12-18.

```text
fastcall + three stack words, ret 0xc — ECX the tag, EDX the writer's flag,
                                         [ebp+0x8] newline, [ebp+0xc] format,
                                         [ebp+0x10] va_list
00410398  [0x75e830] != 0 -> the epilogue                    ; the thread is stopping
004103a5  [0x75d2ec] == 0 -> the epilogue                    ; the queue is not up
004103c7  FUN_00682f22(buffer, 0x1000, format, va)          ; the CRT vsnprintf
004103cc  buffer[0xfff] = 0                                  ; the frame's last byte
00410407  newline == 1 -> FUN_00413800(buffer, "\n", 0x1000) ; the append at 0x6ffcb0
00410429  size = FUN_00413750(tag) + 1
00410439  size += FUN_00413750(buffer) + 1
00410447  EnterCriticalSection(0x75e838)                     ; the import at 0x6cc218
00410457  record = FUN_0040ff40(0, size, 0)                  ; size + 0x24 bytes
00410463  LeaveCriticalSection(0x75e838)                     ; the import at 0x6cc214
0041046c  [record+0x08] = size + 0x24
0041046f  [record+0x0c] = 1
0041047d  [record+0x10] = (EDX == 1)
00410484  GetLocalTime(record + 0x14)                        ; the import at 0x6cc1d4
00410496  FUN_004135d0(record + 0x24, tag, size)
0041049c  FUN_00413750(record + 0x24)                        ; strlen of the copy
004104ae  FUN_004135d0(record + 0x24 + strlen + 1, buffer, size)
004104b8  EnterCriticalSection(0x75e838)
004104be  the unlink block: [record] is 0, so it does not run
004104ed  [record+0x00] = tail; [record+0x04] = [tail+0x04]
004104fa  [tail+0x04] = record; [0x75e86c] = record
00410503  [0x75d140] += 1; [0x75d144] += size + 0x24
00410518  LeaveCriticalSection(0x75e838)
```

`size` is the tag and the formatted text, each counted with its NUL. The two
word gates read the shutdown word and the up word the log thread's start-up
`FUN_004101c0` leaves behind (`0x410552` clears the shutdown word and `0x41056c`
sets the up word), so a running game takes the body.

## The record block

`FUN_0040ff40` (log-manager.md, "The message list") allocates `size + 0x24`
bytes through `SMemAlloc` (`FUN_00413020`, the tag string `0x708124`, line -2,
flags ORed with 8) and clears the block's two Storm list dwords, which is why
the unlink block at `0x4104be` has nothing to unlink on this path.

| word | value |
| --- | --- |
| `[+0x00]` | the tail the list held before the record |
| `[+0x04]` | that tail's next word: the next item, or `~` of the list head when the tail is the last item |
| `[+0x08]` | `size + 0x24`, the record's own length |
| `[+0x0c]` | 1 |
| `[+0x10]` | 1 when the writer's flag is 1, else 0 |
| `[+0x14]` | the SYSTEMTIME `GetLocalTime` fills, 16 bytes |
| `[+0x24]` | the tag and its NUL |
| after the tag | the formatted text and its NUL |

The message list is a Storm intrusive list whose head sits at `0x75e868`;
`[0x75e86c]` is that head's prev field and holds the tail (the last item). Its
empty head sets the next word to `~0x75e86c` (log-list-head-init.md), so the
record takes the tail's next word as its own next — the next item, or `~` of
the list head when the old tail was the last item — the old tail's next word
becomes the record and `[0x75e86c]` moves to the record. `[0x75d140]` counts
the records and `[0x75d144]` their bytes.

## The writers

| call site | function | what it passes |
| --- | --- | --- |
| `0041064a` | `log_printf` (`FUN_00410610`) | EDX 1, the newline word 1, the tag it was given |
| `004106a1` | `log_printf_to` (`FUN_00410660`) | EDX 1, the newline word 1, its first argument as the tag |
| `004106f1` | `FUN_004106b0` | EDX 1, the newline word 0 |
| `00410737` | `log_record_value` (`FUN_00410700`) | ECX `0x6cc837` (the empty string), EDX 0, the newline word 0 |
| `0041077e` | `FUN_00410740` | ECX its first argument or `0x6cc837`, EDX 0, the newline word 0 |

## The oracle

`tools/emu/log_message_append.py` keeps the queue's globals installed, one tail
node whose next word points at a second node, and allocates the tag, the
format, the va_list and the record block per case. The CRT vsnprintf,
`SMemAlloc` and `__security_check_cookie` are hooked and answer from the case;
`EnterCriticalSection`, `LeaveCriticalSection` and `GetLocalTime` are answered
through their import slots, the last writing a scripted SYSTEMTIME.
`FUN_0040ff40`, the two string copies, the bounded append, strlen, `__chkstk`
and the cookie stack probe run as game.exe wrote them, so the record block the
oracle compares is the one the real allocator, the real copies and the real
append produce. The observables are the ordered calls, the record block, the
tail's next word, the queue head, the two counters, ESP and EIP; the two word
gates leave the record unallocated and the queue untouched. Thirty-five planted
model defects are checked, the gates, the newline append, the three size terms,
the two format words, the allocation's size, line and flags, the four header
words, the time call and its offset, the two copies and the text offset, the
four critical section calls, the four list writes and the two counters.

Checked with `cd tools/emu && .venv/bin/python log_message_append.py --exe
/path/to/game.exe --mutation-check` on 2026-12-18: 200 cases ok and 35 mutants
caught, and the same at `--count 1`.