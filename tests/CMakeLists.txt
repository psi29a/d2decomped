# SPDX-License-Identifier: GPL-3.0-or-later
# All tests. Each `test_*.cpp` becomes its own executable + ctest entry.
# ponytail: no framework, no fixtures. asserts + int main.

# Tests use plain asserts; NDEBUG would strip them and make the test a no-op
# under Release / RelWithDebInfo. Keep asserts on: drop NDEBUG from this
# directory's flags (a -UNDEBUG on top trips MSVC's D9025 override warning).
foreach(v CMAKE_CXX_FLAGS_RELEASE CMAKE_CXX_FLAGS_RELWITHDEBINFO CMAKE_CXX_FLAGS_MINSIZEREL)
    string(REGEX REPLACE "[-/]DNDEBUG" "" ${v} "${${v}}")
endforeach()
# D2D_TESTS_DEBUG_INFO on: line tables only (-g1), enough for a backtrace
# and a breakpoint; the libraries the tests link keep their full -g.
# Off (CI): no debug info for this directory's
# compiles, GCC / Clang's -g or MSVC's /Z7 (CMAKE_MSVC_DEBUG_INFORMATION_FORMAT
# sets each target's as it's made), and no MSVC debug link: RelWithDebInfo's
# /debug /INCREMENTAL still wrote a .pdb (the libraries' /Z7 info) and an .ilk
# for each of the ~560 tests, which filled the Windows runner's disk.
if (D2D_TESTS_DEBUG_INFO AND NOT MSVC)
    foreach(v CMAKE_CXX_FLAGS_RELWITHDEBINFO CMAKE_CXX_FLAGS_DEBUG)
        string(REGEX REPLACE "(^| )-g[0-9]*( |$)" " -g1 " ${v} "${${v}}")
    endforeach()
elseif (NOT D2D_TESTS_DEBUG_INFO)
    foreach(v CMAKE_CXX_FLAGS_RELWITHDEBINFO CMAKE_CXX_FLAGS_DEBUG)
        string(REGEX REPLACE "(^| )-g[0-9]*( |$)" " " ${v} "${${v}}")
    endforeach()
    set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT "")
    if (MSVC)
        foreach(v CMAKE_EXE_LINKER_FLAGS_RELWITHDEBINFO CMAKE_EXE_LINKER_FLAGS_DEBUG)
            string(REGEX REPLACE "(^| )[-/][Dd][Ee][Bb][Uu][Gg](:[A-Za-z]+)?( |$)" " " ${v} "${${v}}")
            string(REGEX REPLACE "(^| )[-/]INCREMENTAL(:NO)?( |$)" " " ${v} "${${v}}")
            string(APPEND ${v} " /DEBUG:NONE /INCREMENTAL:NO")
        endforeach()
    endif()
endif()

# A test with no data to run on (no MPQs, ISO or game.exe) exits 77
# (D2D_TEST_SKIPPED in the C++ tests, sys.exit(77) in the .py tests): ctest
# lists it as skipped, so a green run says which data-backed checks ran.
set(d2d_skip_code 77)

include(${PROJECT_SOURCE_DIR}/cmake/TestsShared.cmake)

# Every test_*.cpp here or in a subdirectory (tests/game/, tests/monsters/)
# is a test, named by its file (names stay unique): adding one needs no line here, so two
# pull requests that each add a test don't both edit this file. A test names
# what it links in its own header, under the SPDX line:
#   // test-links: rules mpq          (targets; none: an empty `test-links:`)
#   // test-sources: apps/d2d/x.cpp   (extra sources, from the repo root)
#   // test-includes: apps/d2d        (extra include dirs, from the repo root)
file(GLOB_RECURSE d2d_test_sources CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/test_*.cpp)
# The oracle-mode tests: run alone they skip; ctest runs each through
# tools/emu/oracle_test.py, game.exe's own code on the same cases (it skips
# without the emu .venv or game.exe). A new one: its tools/emu recipe and name.
set(d2d_oracle_tests armor_hit boss_level cold_length freeze_resume freeze_rules grim_ward_row hammer_hit light_pierce missile_hit
    next_hit sk_resist static_field umod_stats walk_velocity)
find_package(Python3 COMPONENTS Interpreter)
set(d2d_cpp_tests "")
foreach(test_source ${d2d_test_sources})
    get_filename_component(name ${test_source} NAME_WE)
    file(STRINGS ${test_source} directives REGEX "^// test-(links|sources|includes):")
    if (NOT directives MATCHES "test-links:")
        message(FATAL_ERROR "${name}.cpp: no `// test-links:` line under the SPDX line (tests/CMakeLists.txt)")
    endif()
    if (TARGET ${name})
        message(FATAL_ERROR "${test_source}: another test is already named ${name}")
    endif()
    add_executable(${name} ${test_source})
    # tests/ itself too: a test in a subdirectory includes the shared *_cases.inc by name.
    target_include_directories(${name} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
    target_compile_definitions(${name} PRIVATE D2D_TEST_SKIPPED=${d2d_skip_code})
    foreach(directive ${directives})
        string(REGEX MATCH "^// test-([a-z]+):(.*)$" _ "${directive}")
        set(kind ${CMAKE_MATCH_1})
        separate_arguments(values UNIX_COMMAND "${CMAKE_MATCH_2}")
        if (kind STREQUAL "links")
            foreach(value ${values})
                d2d_test_library(${value} linked)
                target_link_libraries(${name} PRIVATE ${linked})
            endforeach()
        else()
            list(TRANSFORM values PREPEND ${PROJECT_SOURCE_DIR}/)
            if (kind STREQUAL "sources")
                target_sources(${name} PRIVATE ${values})
            else()
                target_include_directories(${name} PRIVATE ${values})
            endif()
        endif()
    endforeach()
    string(REGEX REPLACE "^test_" "" recipe ${name})
    if (Python3_Interpreter_FOUND AND recipe IN_LIST d2d_oracle_tests)
        add_test(NAME ${name} COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/emu/oracle_test.py ${recipe} $<TARGET_FILE:${name}>)
        set_tests_properties(${name} PROPERTIES TIMEOUT 900)
    elseif (name STREQUAL "test_act_hop_landing")
        add_test(NAME ${name} COMMAND ${name} ${PROJECT_SOURCE_DIR}/tools/emu/act_hop_landing.expect)
    elseif (name STREQUAL "test_gidbinn_pack")
        add_test(NAME ${name} COMMAND ${name} ${PROJECT_SOURCE_DIR}/tools/emu/gidbinn_pack.expect)
    elseif (name STREQUAL "test_council_rounds")
        add_test(NAME ${name} COMMAND ${name} ${PROJECT_SOURCE_DIR}/tools/emu/council_rounds.expect)
    else()
        add_test(NAME ${name} COMMAND ${name})
    endif()
    set_tests_properties(${name} PROPERTIES SKIP_RETURN_CODE ${d2d_skip_code})
    list(APPEND d2d_cpp_tests ${name})
endforeach()

# `test_load_gold --load-gold` on a case file that cannot be opened must exit nonzero and say so
# (an oracle diff of two empty files would otherwise pass). PASS_REGULAR_EXPRESSION ignores the
# exit code, so expect_fail.cmake checks both; its "SKIP:" line is the skip (the test's exit 77).
add_test(NAME test_load_gold_missing_cases
    COMMAND ${CMAKE_COMMAND} -DCMD=$<TARGET_FILE:test_load_gold> -DARGS=--load-gold|${CMAKE_CURRENT_BINARY_DIR}/no-such-cases.tsv
        -DPATTERN=cannot\ open -DSKIP_CODE=${d2d_skip_code} -P ${CMAKE_CURRENT_SOURCE_DIR}/expect_fail.cmake)
set_tests_properties(test_load_gold_missing_cases PROPERTIES SKIP_REGULAR_EXPRESSION "SKIP:")

# End-to-end: headless d2d driven over devctl (SDL dummy driver).
# Python3_EXECUTABLE rather than `python3`: Windows installs it as python.exe.
if (Python3_Interpreter_FOUND)
    # The scripts' own socket helper, without d2d.
    add_test(NAME test_devctl_client
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test_devctl_client.py)
    add_test(NAME smoke_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/smoke_d2d.py $<TARGET_FILE:d2d>)
    # Local co-op over devctl's virtual pads (docs/design/local-coop.md).
    add_test(NAME coop_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/coop_d2d.py $<TARGET_FILE:d2d>)
    add_test(NAME coop_lobby_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/coop_lobby_d2d.py $<TARGET_FILE:d2d>)
    add_test(NAME keyboard_bindings_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --keyboard-ux)
    add_test(NAME pad_identify_classic_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --identify-ux)
    add_test(NAME pad_identify_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --identify-ux --skill-buttons)
    add_test(NAME pad_seed_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --seed-ux)
    add_test(NAME pad_portal_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --portal-ux)
    add_test(NAME pad_controls_ux_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --controller-ux)
    add_test(NAME pad_menus_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --menus-ux)
    add_test(NAME touch_controls_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --touch-ux)
    add_test(NAME touch_corpse_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --touch-ux --corpse-ux)
    add_test(NAME pad_skill_use_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d> --skill-buttons)
    # The pad's A on portals and waypoints.
    add_test(NAME pad_use_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/pad_use_d2d.py $<TARGET_FILE:d2d>)
    # Real scenes painted by the GPU and the CPU, the same pixels (skipped without a GPU d2d can use).
    add_test(NAME renderer_d2d
             COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/renderer_d2d.py $<TARGET_FILE:d2d>)
    # One per act, each from a new character: `ctest -R quests_act -j3` checks
    # every act's quests in about the time of one. A new act: its number here.
    set(d2d_quest_tests "")
    foreach (act 1 2 3 4 5)
        add_test(NAME quests_act${act}
                 COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/quests_d2d.py $<TARGET_FILE:d2d> ${act})
        list(APPEND d2d_quest_tests quests_act${act})
    endforeach()
    set_tests_properties(smoke_d2d coop_d2d coop_lobby_d2d keyboard_bindings_d2d pad_identify_classic_d2d pad_identify_d2d pad_menus_d2d pad_controls_ux_d2d pad_portal_d2d pad_seed_d2d pad_skill_use_d2d pad_use_d2d renderer_d2d touch_controls_d2d touch_corpse_d2d ${d2d_quest_tests}
                         PROPERTIES SKIP_RETURN_CODE ${d2d_skip_code})
endif()

# Optional game-data inputs, handed to the tests that use them (they skip
# those parts when unset): -DD2_PATCH_INSTALLER=.../LODPatch_114d.exe,
# -DD2_SAVES_DIR=<dir of real .d2s saves>, -DD2_GAME_EXE=.../game.exe,
# -DD2_MPQ_DIR=<dir with d2data.mpq> (default: the ~/Workspace/private/diablo2
# most tests fall back to, so the ones that read only D2_MPQ_DIR run too).
set(d2d_default_mpq_dir "$ENV{D2_MPQ_DIR}")
if (NOT d2d_default_mpq_dir AND EXISTS "$ENV{HOME}/Workspace/private/diablo2/d2data.mpq")
    set(d2d_default_mpq_dir "$ENV{HOME}/Workspace/private/diablo2")
endif()
set(D2_MPQ_DIR "${d2d_default_mpq_dir}" CACHE PATH "Diablo II install dir with d2data.mpq for the data tests")
set(D2_PATCH_INSTALLER "$ENV{D2_PATCH_INSTALLER}" CACHE FILEPATH "LODPatch_114d.exe for the 1.14d tables")
set(D2_GAME_EXE "$ENV{D2_GAME_EXE}" CACHE FILEPATH "game.exe 1.14d (1.14.3.71) for test_exe_tables")
set(D2_SAVES_DIR "$ENV{D2_SAVES_DIR}" CACHE PATH "Real .d2s saves for parser checks")
set(d2d_test_env "D2_BUILD=${PROJECT_BINARY_DIR}")                     # tools/emu's mpq-cat (oracle_test.py)
if (D2_MPQ_DIR)
    list(APPEND d2d_test_env "D2_MPQ_DIR=${D2_MPQ_DIR}")
endif()
if (D2_PATCH_INSTALLER)
    list(APPEND d2d_test_env "D2_PATCH_INSTALLER=${D2_PATCH_INSTALLER}")
endif()
if (D2_GAME_EXE)
    list(APPEND d2d_test_env "D2_GAME_EXE=${D2_GAME_EXE}")
endif()
if (D2_SAVES_DIR)
    list(APPEND d2d_test_env "D2_SAVES_DIR=${D2_SAVES_DIR}")
endif()
if (d2d_test_env)
    set_tests_properties(${d2d_cpp_tests} PROPERTIES ENVIRONMENT "${d2d_test_env}")
    set_tests_properties(test_load_gold_missing_cases PROPERTIES ENVIRONMENT "${d2d_test_env}")   # loads the tables before the cases file
    if (TARGET d2d AND Python3_Interpreter_FOUND)
        set_tests_properties(smoke_d2d coop_d2d coop_lobby_d2d keyboard_bindings_d2d pad_identify_classic_d2d pad_identify_d2d pad_menus_d2d pad_controls_ux_d2d pad_portal_d2d pad_seed_d2d pad_skill_use_d2d pad_use_d2d renderer_d2d touch_controls_d2d touch_corpse_d2d ${d2d_quest_tests} PROPERTIES ENVIRONMENT "${d2d_test_env}")
    endif()
endif()

# With the game files, a skipped test fails.
add_subdirectory(no_skips)
