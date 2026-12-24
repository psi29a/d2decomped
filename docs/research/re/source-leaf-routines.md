# Short routines in game.exe 1.14d

Each row names a separate emulator test. With D2_GAME_EXE set to the local
1.14d executable, run the named Python file from tools/emu with
`--count 300 --seed 1 --mutation-check` and repeat with seed 37.

The shared rig checks the image hash, executes original instructions with
synthetic inputs and compares EAX, return address, stack cleanup, preserved
EBX/ESI/EDI/EBP, stack saves and ordered non-stack stores. ECX and EDX
must retain their inputs on paths that write no alias of the register.
Each case declares the input bytes it expects the routine to read, including
the return address and any stack argument bytes used on that path. The
trace must cover those bytes and may also read bytes the routine has
written. Stale links and unused argument bytes remain in memory without
granting permission to read them. This checks byte coverage, not the
number or order of loads.

The rig requires every instruction byte and both feasible outcomes of each conditional jump
across the cases. At 0x4435e5 the taken edge is impossible because the
sign-extended byte is at most 127. Small case counts can fail coverage.
These checks do not establish all paths, valid game inputs, caller intent
or parity with the port.
Reference gives the hexadecimal caller column from game-calls.tsv.
ExportCalls.java uses the containing function's entry point when known,
otherwise the reference address itself. A data reference can be an
address taken in code or held in a table and does not imply execution.
Cleanup excludes the return address. Sizes and cleanup are in bytes.

| Address | Oracle | Size | Cleanup | Reference | Observation |
|---|---|---:|---:|---|---|
| `FUN_00401070` | `init_sparse_fields_808.py` | 29 | 0 | call `004082e0` | Install 0x6ff984 and zero fields at +4, +8, +0x408 and +0x808. |
| `FUN_00401210` | `field_04_nonzero.py` | 9 | 0 | call `00407a80` | Test the dword at ECX+4 for nonzero. |
| `FUN_00402c10` | `compare_unsigned_at_0.py` | 28 | 0 | data `00402ee0` | Compare unsigned fields at offset 0 returning minus one, zero or one. |
| `FUN_00427420` | `append_be_word.py` | 39 | 0 | call `00428c60` | Append the low word of ECX high byte first and advance the cursor twice. |
| `FUN_0042e680` | `arg_read_offset_8.py` | 13 | 4 | data `0070458c` | Read dword at argument plus 8. |
| `FUN_0042e690` | `arg_read_offset_12.py` | 13 | 4 | data `0070455c` | Read dword at argument plus 12. |
| `FUN_0042e6a0` | `set_dword_7795bc.py` | 7 | 0 | call `00437550` | Store ECX at 0x7795bc. |
| `FUN_0042e6b0` | `set_dword_779954.py` | 11 | 0 | call `00437550` | Store 1 at 0x779954. |
| `FUN_0042f6d0` | `read_dword_779974.py` | 6 | 0 | call `0043b8bb` | Return the dword at 0x779974. |
| `FUN_00436ea0` | `read_dword_7799d8.py` | 6 | 0 | call `0043c180` | Return the dword at 0x7799d8. |
| `FUN_0043c6a0` | `mark_77ac34_if_set.py` | 12 | 0 | call `00435e10` | Set bit 1 at 0x77ac34 only for nonzero ECX. |
| `FUN_0043db10` | `read_dword_77bbf8.py` | 6 | 0 | call `00448050` | Return the dword at 0x77bbf8. |
| `FUN_004435d0` | `third_arg_ascii_range.py` | 38 | 12 | data `00445ff0` | Accept first byte of argument three from 32 through 127 inclusive. |
| `FUN_00449bf0` | `publish_arg_79929c.py` | 15 | 4 | call `0044a1d0` | Copy the stack argument to 0x79929c and EAX. |
| `FUN_00449c10` | `read_dword_7992e8.py` | 6 | 0 | call `00432fa5` | Return the dword at 0x7992e8. |
| `FUN_00449c20` | `publish_arg_7992e8.py` | 15 | 4 | call `00432fc2` | Copy the stack argument to 0x7992e8 and EAX. |
| `FUN_00449c30` | `read_dword_7992e0.py` | 6 | 0 | call `00432fe5` | Return the dword at 0x7992e0. |
| `FUN_00449c40` | `publish_arg_7992e0.py` | 15 | 4 | call `00433002` | Copy the stack argument to 0x7992e0 and EAX. |
| `FUN_00449c50` | `read_dword_799298.py` | 6 | 0 | call `00433025` | Return the dword at 0x799298. |
| `FUN_00449c60` | `publish_arg_799298.py` | 15 | 4 | call `00433042` | Copy the stack argument to 0x799298 and EAX. |
| `FUN_00449c70` | `read_dword_7992f0.py` | 6 | 0 | call `00433065` | Return the dword at 0x7992f0. |
| `FUN_00449c80` | `publish_arg_7992f0.py` | 15 | 4 | call `00433082` | Copy the stack argument to 0x7992f0 and EAX. |
| `FUN_00449c90` | `publish_arg_799100.py` | 15 | 4 | call `0044ae8b` | Copy the stack argument to 0x799100 and EAX. |
| `FUN_00449cc0` | `publish_arg_7992a0.py` | 15 | 4 | call `0044aeab` | Copy the stack argument to 0x7992a0 and EAX. |
| `FUN_00449d90` | `publish_arg_7992a8.py` | 15 | 4 | call `0044aefb` | Copy the stack argument to 0x7992a8 and EAX. |
| `FUN_00449db0` | `publish_arg_798f5c.py` | 15 | 4 | call `0044af1b` | Copy the stack argument to 0x798f5c and EAX. |
| `FUN_00449dd0` | `publish_arg_798f84.py` | 15 | 4 | call `0044af30` | Copy the stack argument to 0x798f84 and EAX. |
| `FUN_00449e20` | `read_dword_799104.py` | 6 | 0 | call `004453b0` | Return the dword at 0x799104. |
| `FUN_00449e40` | `read_dword_798f7c.py` | 6 | 0 | call `00441b70` | Return the dword at 0x798f7c. |
| `FUN_0044b850` | `read_1ef_mask_04.py` | 16 | 0 | call `00453100` | Return bit 2 in place from byte +0x1ef via 0x7a0438. |
| `FUN_0044be80` | `set_dword_7a0660.py` | 7 | 0 | call `0047e720` | Store ECX at 0x7a0660. |
| `FUN_0044be90` | `read_dword_7a0660.py` | 6 | 0 | call `0047e750` | Return the dword at 0x7a0660. |
| `FUN_0044bea0` | `set_dword_7a0664.py` | 7 | 0 | call `00463d90` | Store ECX at 0x7a0664. |
| `FUN_0044bef0` | `set_dword_7a0658.py` | 11 | 0 | call `00461dc0` | Store 1 at 0x7a0658. |
| `FUN_0044bfe0` | `nonzero_7a066c.py` | 12 | 0 | call `00499bb0` | Test dword 0x7a066c for nonzero. |
| `FUN_0044c930` | `select_70ef0c_entry.py` | 19 | 0 | call `00460550` | Publish ECX and its indexed dword from 0x70ef0c. |
| `FUN_0044ce40` | `set_dword_7a04fc.py` | 7 | 0 | call `004c6680` | Store ECX at 0x7a04fc. |
| `FUN_0044ce50` | `read_dword_7a04fc.py` | 6 | 0 | call `004d9fc0` | Return the dword at 0x7a04fc. |
| `FUN_0044ce60` | `read_dword_7a04a4.py` | 6 | 0 | calls `00477980`, `004804e0` | Return the dword at 0x7a04a4, the ping the debug overlay prints. |
| `FUN_0044ce70` | `read_dword_7a04d0.py` | 6 | 0 | call `00477dd0` | Return the dword at 0x7a04d0. |
| `FUN_0044d510` | `set_dword_7a062c.py` | 11 | 0 | call `00482ef0` | Store 1 at 0x7a062c. |
| `FUN_0044d530` | `set_dword_7a0628.py` | 7 | 0 | call `00482ef0` | Store ECX at 0x7a0628. |
| `FUN_0044d540` | `read_dword_7a05f4.py` | 6 | 0 | call `00477f70` | Return the dword at 0x7a05f4. |
| `FUN_0044db10` | `read_dword_7a04c4.py` | 6 | 0 | call `004807c0` | Return the dword at 0x7a04c4. |
| `FUN_0044dc70` | `write_byte_7a060c.py` | 7 | 0 | call `0045c8b0` | Copy CL to 0x7a060c. |
| `FUN_0044dc90` | `set_dword_7a04f8.py` | 7 | 0 | call `0045c8b0` | Store ECX at 0x7a04f8. |
| `FUN_00451990` | `read_dword_7a2788.py` | 6 | 0 | call `00451b30` | Return the dword at 0x7a2788. |
| `FUN_00451ab0` | `publish_presence_70f7e0.py` | 31 | 4 | data `0070f7f8` | Publish whether field +8 is nonzero and clear field +0x18. |
| `FUN_004576c0` | `resolve_state_7a51a8.py` | 40 | 0 | call `00459440` | When both selectors equal one replace state with two for zero input or zero otherwise. |
| `FUN_00459140` | `set_dword_7a51a4.py` | 11 | 0 | call `004654c0` | Store 2 at 0x7a51a4. |
| `FUN_00460480` | `set_dword_7a5238.py` | 7 | 0 | call `00482ef0` | Store ECX at 0x7a5238. |
| `FUN_00463810` | `type_one_read_44.py` | 23 | 0 | call `00464a60` | Type one with nonnull link at +20, read at link plus 44 (4 bytes, fallback 0). |
| `FUN_00468010` | `publish_pair_mode_six.py` | 28 | 0 | call `004c4620` | Publish ECX and EDX with both mode fields set to six. |
| `FUN_00468040` | `publish_mode_seven_eight.py` | 42 | 0 | call `00488b00` | Publish ECX with mode seven for zero EDX or eight otherwise. |
| `FUN_00469420` | `check_ax_103_104.py` | 44 | 0 | call `00469c20` | Accept AX 0x103 or 0x104 with a nonzero table entry and optionally write 0xf8a. |
| `FUN_00472c50` | `initialize_once_7a8a08.py` | 41 | 0 | call `004e3c50` | Initialize three globals and save ECX only if 0x7a8a08 is clear. |
| `FUN_0047a990` | `read_dword_712efc.py` | 6 | 0 | call `0044f360` | Return the dword at 0x712efc. |
| `FUN_0047a9a0` | `set_dword_712efc.py` | 7 | 0 | call `0045c8b0` | Store ECX at 0x712efc. |
| `FUN_00481820` | `read_dword_7bc9bc.py` | 6 | 0 | call `004b9760` | Return the dword at 0x7bc9bc. |
| `FUN_004818c0` | `table_8e_byte_61.py` | 42 | 0 | call `004ca900` | Read byte +61 at stride 142. Invalid indices use a synthetic mapped low page. Only AL replaced. |
| `FUN_004818f0` | `table_8e_byte_62.py` | 42 | 0 | call `004caa10` | Read byte +62 at stride 142. Invalid indices use a synthetic mapped low page. Zero extended. |
| `FUN_00487b70` | `set_dword_7bcc0c.py` | 11 | 0 | jump `004b2640` | Store 1 at 0x7bcc0c. |
| `FUN_00489870` | `read_dword_7bcc48.py` | 6 | 0 | call `004b2650` | Return the dword at 0x7bcc48. |
| `FUN_004979e0` | `nonzero_7befa0.py` | 12 | 0 | call `0047eb50` | Test dword 0x7befa0 for nonzero. |
| `FUN_00498e90` | `set_dword_7bef98.py` | 11 | 0 | call `00456ee0` | Store 1 at 0x7bef98. |
| `FUN_004a2610` | `in_rect_230_391.py` | 27 | 0 | call `004a3e40` | Set AL for inclusive rectangle (230, 391) through (259, 423). |
| `FUN_004a2690` | `in_rect_278_392.py` | 27 | 0 | call `004a3e40` | Set AL for inclusive rectangle (278, 392) through (313, 425). |
| `FUN_004ac7c0` | `type_one_read_38.py` | 25 | 0 | call `00466360` | Type one with nonnull link at +20, read at link plus 38 (2 bytes, fallback 0). |
| `FUN_004ae130` | `type_one_read_60.py` | 24 | 0 | call `004b3380` | Type one with nonnull link at +20, read at link plus 60 (4 bytes, fallback -1). |
| `FUN_004ae150` | `type_one_write_60.py` | 20 | 0 | call `00466360` | Type one with nonnull link at +20, write at link plus 60. |
| `FUN_004b1670` | `read_dword_7c0d2d.py` | 6 | 0 | call `004bfc50` | Return the dword at 0x7c0d2d. |
| `FUN_004b32e0` | `read_dword_7c0d47.py` | 6 | 0 | call `004a1950` | Return the dword at 0x7c0d47. |
| `FUN_004b6410` | `init_packed_726df9.py` | 35 | 0 | call `004b66b0` | Write two unaligned dwords and a word then return one. |
| `FUN_004b8580` | `optional_field_44.py` | 12 | 0 | call `004b1a87` | Return ECX+0x44 contents or minus one for null. |
| `FUN_004b90f0` | `read_dword_7c0e78.py` | 6 | 0 | call `0048edf0` | Return the dword at 0x7c0e78. |
| `FUN_004b9100` | `read_dword_7c0e68.py` | 6 | 0 | call `0048edf0` | Return the dword at 0x7c0e68. |
| `FUN_004bac50` | `return_zero_plain.py` | 3 | 0 | data `006da720` | Clear EAX with caller cleanup. |
| `FUN_004bac60` | `assign_arg_offset_36.py` | 13 | 4 | data `006da724` | Store argument at ECX plus 36 and return it. |
| `FUN_004bad70` | `return_zero_pop_four.py` | 5 | 4 | data `006da708` | Clear EAX and discard one argument. |
| `FUN_004bb200` | `assign_arg_offset_32.py` | 13 | 4 | data `006da7c4` | Store argument at ECX plus 32 and return it. |
| `FUN_004bb990` | `assign_arg_offset_24.py` | 13 | 4 | data `006da7bc` | Store argument at ECX plus 24 and return it. |
| `FUN_004bbf90` | `classify_fields_34_38.py` | 23 | 0 | data `006da868` | Return one for nonzero +0x34 else twice the truth of +0x38. |
| `FUN_004bc160` | `consume_state_30.py` | 45 | 4 | data `006da84c` | Clear active state and consume the first one at +0x34 or +0x38. |
| `FUN_004be080` | `install_6da6c0.py` | 7 | 0 | call `004badd0` | Set the first dword at ECX to 0x6da6c0. |
| `FUN_004be0a0` | `read_word_180748.py` | 8 | 0 | data `006dab20` | Zero extend the word at ECX+0x180748. |
| `FUN_004bec30` | `read_dword_180738.py` | 7 | 0 | data `006dab18` | Load the dword at ECX+0x180738. |
| `FUN_004c1e30` | `clear_words_7c78a8.py` | 15 | 0 | call `00461010` | Clear words at 0x7c78a8 and 0x7c78ac. |
| `FUN_004dcf10` | `clear_sparse_eab0.py` | 24 | 0 | call `00476b10` | Clear four dwords relative to ECX and return zero. |
| `FUN_004df870` | `read_dword_7c8c78.py` | 6 | 0 | call `00482c20` | Return the dword at 0x7c8c78. |
| `FUN_004df880` | `sound_enabled_get.py` | 6 | 0 | call `004ca92d` | Same six bytes as `FUN_004df870`: the sound-enabled flag `unit_sound_category_playing` tests first. |
| `FUN_004e6c50` | `bound_index_a80.py` | 24 | 0 | call `0054e600` | Return index if nonnegative and below count at +0xa80 else minus one. |
| `FUN_004efc20` | `row_23c_field_332.py` | 43 | 0 | call `004f2b20` | Check signed index and read offset 332 at stride 572 or return zero. |
| `FUN_004f4110` | `row_23c_field_348.py` | 43 | 0 | call `004f4a30` | Check signed index and read offset 348 at stride 572 or return zero. |
| `FUN_004f51c0` | `signed_min_four_7c8cb0.py` | 13 | 0 | call `004d97f0` | Test signed global against four inclusive. |
| `FUN_004f9180` | `publish_arg_7d55ec.py` | 15 | 4 | call `004359d0` | Copy the stack argument to 0x7d55ec and EAX. |
| `FUN_004f91a0` | `write_second_arg_04.py` | 21 | 8 | call `0043f560` | Write second argument at first plus four and return one. |
| `FUN_004fb0c0` | `address_stride_100.py` | 11 | 0 | call `00470ec0` | Add ECX times 256 to 0x7d6468. |
| `FUN_004fda80` | `word_equals_ff.py` | 24 | 0 | call `004feae0` | Test word at ECX for exactly 255. |
| `FUN_005093f0` | `scaled_entry_87eba0.py` | 11 | 0 | call `0050bf50` | Shift the indexed dword left eight places. |
| `FUN_00509650` | `read_dword_87efe8.py` | 6 | 0 | call `0050b7b0` | Return the dword at 0x87efe8. |
| `FUN_0050bf40` | `read_link_7c9148.py` | 9 | 0 | call `0050b690` | Read field +20 through 0x7c9148. |
| `FUN_0050dbc0` | `write_triplet_880b58.py` | 27 | 4 | call `00508fe0` | Store DL, stack byte and CL in consecutive bytes. |
| `FUN_0050ea40` | `append_link_20.py` | 29 | 0 | call `0050ebe0` | Append ECX to EAX list with node links at +20 and +24. |
| `FUN_0050ef40` | `append_link_12.py` | 29 | 0 | call `0050f0f0` | Append ECX to EAX list with node links at +12 and +16. |
| `FUN_0050ef80` | `unlink_head_0c.py` | 46 | 0 | call `0050efe0` | Remove first node, repairing the back link or clearing the tail. |
| `FUN_00513bb0` | `read_dword_72f830.py` | 6 | 0 | call `00516140` | Return the dword at 0x72f830. |
| `FUN_00515060` | `read_dword_8817fc.py` | 6 | 0 | call `004fa160` | Return the dword at 0x8817fc. |
| `FUN_00523aa0` | `read_dword_882750.py` | 6 | 0 | call `0051e0b0` | Return the dword at 0x882750. |
| `FUN_00527ae0` | `compare_unsigned_at_2.py` | 21 | 0 | data `00527b00` | Compare unsigned fields at offset 2 by subtraction. |
| `FUN_0052c320` | `publish_arg_731004.py` | 15 | 4 | call `0044d86b` | Copy the stack argument to 0x731004 and EAX. |
| `FUN_0052daf0` | `return_one_plain.py` | 6 | 0 | call `0053f100` | Return one without stack arguments consumed. |
| `FUN_0052dfa0` | `publish_arg_883d44.py` | 15 | 4 | call `0044d5dd` | Copy the stack argument to 0x883d44 and EAX. |
| `FUN_00535e80` | `type_one_read_48.py` | 23 | 0 | call `00537230` | Type one with nonnull link at +20, read at link plus 48 (4 bytes, fallback 0). |
| `FUN_0053fae0` | `clear_link_bit_400.py` | 18 | 0 | call `0053b000` | Clear mask 0x400 at linked field +8 when link exists. |
| `FUN_00546f90` | `indexed_link_10f0.py` | 11 | 0 | call `00552560` | Index dwords at linked base plus 72. |
| `FUN_00552d60` | `type_one_write_80.py` | 20 | 0 | call `005b2a00` | Type one with nonnull link at +20, write at link plus 80. |
| `FUN_00554650` | `or_when_nibble_clear.py` | 21 | 0 | call `005a5560` | OR EDX into +96 only when mask 0xf0 is clear. |
| `FUN_00555c90` | `row_address_e4.py` | 36 | 0 | call `0062e660` | Return base plus 228 times signed in-range index else zero. |
| `FUN_00572520` | `copy_pair_via_0.py` | 15 | 0 | call `00569490` | Follow two links from ECX+0 and copy two dwords to EDX. |
| `FUN_00572530` | `copy_pair_via_4.py` | 16 | 0 | call `00569490` | Follow two links from ECX+4 and copy two dwords to EDX. |
| `FUN_00573910` | `table_or_linear_09.py` | 23 | 0 | call `00573930` | Below nine signed use table else ten times index plus 260. |
| `FUN_00586b30` | `bounded_word_ae0.py` | 23 | 0 | call `005ef320` | Read indexed word up to index 65 unsigned else minus one. |
| `FUN_00592f80` | `mark_and_copy_28.py` | 37 | 4 | call `005436b0` | Set byte +73 and copy argument field +12 or minus one into +40. |
| `FUN_005a0120` | `type_one_address_28.py` | 23 | 0 | call `0053e2e0` | Type one with nonnull link at +20, address at link plus 28. |
| `FUN_005a0140` | `type_one_read_20.py` | 26 | 0 | call `0053e2e0` | Type one with nonnull link at +20, read at link plus 20 (2 bytes, fallback 5382). |
| `FUN_005a0200` | `type_one_write_38.py` | 21 | 0 | call `005a49b0` | Type one with nonnull link at +20, write at link plus 38. |
| `FUN_005b0d60` | `read_ecx_dword.py` | 3 | 0 | call `005421a0` | Read the dword at ECX. |
| `FUN_005c3400` | `is_23_or_56.py` | 20 | 0 | call `005c37c0` | Accept ECX equal to 23 or 56. |
| `FUN_00600c00` | `set_range_741f08.py` | 23 | 4 | call `004547b0` | Store argument only in range one through five. |
| `FUN_00600d30` | `is_pair_8_16.py` | 37 | 8 | call `006000b0` | Accept only arguments eight and sixteen. |
| `FUN_00638ac0` | `compare_unsigned_at_4.py` | 30 | 0 | data `00638ae0` | Compare unsigned fields at offset 4 returning minus one, zero or one. |
| `FUN_00638cc0` | `address_96cab0.py` | 6 | 0 | call `00578790` | Return fixed address 0x96cab0. |
| `FUN_0063e7e0` | `lookup_signed_byte_pair.py` | 35 | 12 | call `004ae7b0` | Sign extend two indexed bytes into separate output dwords. |
| `FUN_00659e30` | `bounded_row_96c7b4.py` | 40 | 4 | call `00663310` | Return base plus twelve times signed in-range argument else zero. |
| `FUN_00661230` | `copy_second_byte_08.py` | 16 | 8 | call `0049f410` | Copy low byte of second argument to first plus eight. |
| `FUN_0066ba70` | `select_mask_48.py` | 31 | 0 | call `0061aa40` | Selector one returns one, two returns mask 0x80000 from +40, others return zero. |

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0044daa0`, `FUN_0044dac0`, `FUN_0044dad0` | Shift and stand still held, a click that was spent on a unit, the frame's time, the last click's time and one word: each stored or read alone | its UI state is plain members of ClientSession and the panels' state structs (session.hpp), read and set in place |
| `FUN_004dc0a0` | the held fade let go | its UI state is plain members of ClientSession and the panels' state structs (session.hpp), read and set in place |
