# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.28)
project(D2Decomp LANGUAGES C CXX) # Bundled StormLib contains both C and C++ sources.

# C++23: nothing here uses C++26, and 23 is what MSVC (/std:c++latest) and
# Coverity's front end can read. -DCMAKE_CXX_STANDARD=... still overrides it.
if(NOT DEFINED CMAKE_CXX_STANDARD)
    set(CMAKE_CXX_STANDARD 23)
endif()
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
# No C++ modules here. Scanning for them (CMake's default at C++20+) puts
# -fmodules-ts & co. on GCC's compile lines, which ccache won't cache.
set(CMAKE_CXX_SCAN_FOR_MODULES OFF)
# ccache when it's installed: a branch switch, a pull or a fresh build dir
# compiles from its cache. Not when a launcher is given (CI passes its own),
# the compiler already is ccache (Flatpak's --ccache) or under MSVC (its /Zi
# debug info can't be cached). -DD2D_CCACHE=OFF turns it off.
option(D2D_CCACHE "Compile through ccache when it's installed" ON)
get_filename_component(d2d_compiler_real "${CMAKE_CXX_COMPILER}" REALPATH)
if(D2D_CCACHE AND NOT CMAKE_CXX_COMPILER_LAUNCHER AND NOT MSVC AND NOT d2d_compiler_real MATCHES "ccache")
    find_program(D2D_CCACHE_PROGRAM ccache)
    if(D2D_CCACHE_PROGRAM)
        set(CMAKE_C_COMPILER_LAUNCHER "${D2D_CCACHE_PROGRAM}")
        set(CMAKE_CXX_COMPILER_LAUNCHER "${D2D_CCACHE_PROGRAM}")
        message(STATUS "ccache: ${D2D_CCACHE_PROGRAM}")
    endif()
endif()

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()

# The one version stamp: the launcher, d2d, Sentry and the package all read
# D2D_VERSION. git describe, else a VERSION file (CI's flatpak builds a git
# archive, no .git), else unknown.
find_package(Git QUIET)
set(D2D_VERSION "0.0.0-unknown")
if(EXISTS "${PROJECT_SOURCE_DIR}/VERSION")
    file(STRINGS "${PROJECT_SOURCE_DIR}/VERSION" D2D_VERSION LIMIT_COUNT 1)
endif()
if(GIT_FOUND)
    execute_process(
        COMMAND ${GIT_EXECUTABLE} describe --tags --always --dirty
        WORKING_DIRECTORY ${PROJECT_SOURCE_DIR}
        OUTPUT_VARIABLE git_describe
        OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    if(git_describe)
        set(D2D_VERSION "${git_describe}")
    endif()
    # Re-stamp on each commit/checkout, not only on a fresh configure.
    if(EXISTS "${PROJECT_SOURCE_DIR}/.git/logs/HEAD")
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${PROJECT_SOURCE_DIR}/.git/logs/HEAD")
    endif()
endif()
string(REGEX REPLACE "-[0-9]+-g" "-g" D2D_VERSION "${D2D_VERSION}")   # drop commits-since-tag
message(STATUS "D2D version: ${D2D_VERSION}")

# windows.h (via StormLib, SDL) otherwise #defines min/max and, through
# the RPC headers, small; near/far it defines regardless, so the code
# avoids those names.
if(WIN32)
    add_compile_definitions(NOMINMAX WIN32_LEAN_AND_MEAN)
endif()
# The near/far guard: off Windows, cmake/no_near_far.hpp makes either name a
# compile error ("'near' is a windows.h macro"), so it fails here and not
# only in the MSVC CI.
if(NOT WIN32)
    add_compile_options("SHELL:-include ${CMAKE_CURRENT_SOURCE_DIR}/cmake/no_near_far.hpp")
endif()

# Structs here lean on default member initializers and are aggregate-
# initialized with only their leading fields ({ x, y, ... }); -Wextra's
# missing-field-initializers flags exactly that idiom. getenv is fine:
# MSVC's _s variants aren't portable.
# Warnings are errors (D2D_WERROR, on by default): switch it off to build
# with a newer compiler that finds new ones.
option(D2D_WERROR "Treat compiler warnings as errors" ON)
if(MSVC)
    # /bigobj: d2d's translation units are large (each includes the app's
    # headers), past COFF's default section limit (C1128).
    add_compile_options(
        "$<$<COMPILE_LANGUAGE:C,CXX>:/W4>"
        "$<$<COMPILE_LANGUAGE:CXX>:/permissive->"
        "$<$<COMPILE_LANGUAGE:C,CXX>:/bigobj>")
    add_compile_definitions(_CRT_SECURE_NO_WARNINGS)
    if(D2D_WERROR)
        add_compile_options("$<$<COMPILE_LANGUAGE:C,CXX>:/WX>")
    endif()
else()
    add_compile_options(-Wall -Wextra -Wpedantic -Wno-missing-field-initializers)
    if(D2D_WERROR)
        add_compile_options(-Werror)
    endif()
endif()
# GCC's stand-ins for MSVC's Windows-leg warnings (tools/validate-linux.sh's
# flags): -Wshadow (C4458), -Wconversion (C4244 / C4267). In the build itself,
# so ninja reports them as it compiles, only for what it rebuilds, and
# tools/presubmit.py needs no second GCC pass. Clang's versions differ: GCC only.
option(D2D_MSVC_PROXY_WARNINGS "GCC: -Wshadow -Wconversion, as the Linux validator" ON)
if(D2D_MSVC_PROXY_WARNINGS AND CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
    add_compile_options("$<$<COMPILE_LANGUAGE:CXX>:-Wshadow;-Wconversion;-Wno-sign-conversion>")
endif()

# newlib (the Vita's, the Switch's) hides POSIX (fileno, strnlen, gethostname,
# ftruncate) from a strict -std=c++NN; glibc's g++ defines this itself.
# -Wno-psabi: GCC notes every std::format call's ABI change since 9.1,
# which a static binary never links across.
if(VITA OR NINTENDO_SWITCH)
    add_compile_definitions(_GNU_SOURCE)
    add_compile_options(-Wno-psabi)
endif()
# devkitA64's g++ registers static destructors with atexit, and GCC 15 can't
# destroy an inline variable's temporary that way: an internal compiler error
# on CLI11's matchBracketChars.
if(NINTENDO_SWITCH)
    add_compile_options($<$<COMPILE_LANGUAGE:CXX>:-fuse-cxa-atexit>)
endif()

# Our find modules (FindOpenAL: Homebrew openal-soft first, as ../thirdeye).
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")
include(HeaderCheck)

option(D2D_FLATPAK "Install apps using Flatpak's runtime and filesystem layout" OFF)
# d2d and nothing else: no launcher, d2proxy, Sentry, tools or tests. The
# builds for D2Vita (Win32 Game.exe, PS Vita) are this; docs/d2vita.md.
option(D2D_GAME_ONLY "Build d2d alone, without crash reports" OFF)
# Crash reports (Sentry Native and its Crashpad handler) are for a tagged
# release: CI turns this on for tags. A development build leaves them out,
# and with them a few hundred objects in the build and in ccache.
option(D2D_SENTRY "Build crash reports (Sentry Native, Crashpad): release builds" OFF)

include(FetchContent)
set(FETCHCONTENT_QUIET OFF)

# CLI argument parsing — CLI11 (header-only), matches thirdeye.
if(D2D_FLATPAK AND
   (NOT FETCHCONTENT_SOURCE_DIR_CLI11 OR
    NOT EXISTS "${FETCHCONTENT_SOURCE_DIR_CLI11}/CMakeLists.txt"))
    message(FATAL_ERROR
        "Flatpak builds must provide CLI11 locally with -DFETCHCONTENT_SOURCE_DIR_CLI11=<source dir>")
endif()
FetchContent_Declare(
    cli11
    GIT_REPOSITORY https://github.com/CLIUtils/CLI11.git
    GIT_TAG        v2.6.2
)
FetchContent_MakeAvailable(cli11)

include(CTest)
enable_testing()

option(D2D_BUILD_APPS  "Build end-user apps under apps/"  ON)
if(D2D_FLATPAK OR D2D_GAME_ONLY)
    set(_d2d_tools_default OFF)
    set(_d2d_tests_default OFF)
else()
    set(_d2d_tools_default ON)
    set(_d2d_tests_default ON)
endif()
option(D2D_BUILD_TOOLS "Build helper tools under tools/"  ${_d2d_tools_default})
option(D2D_BUILD_TESTS "Build tests under tests/"         ${_d2d_tests_default})
# CI turns it off: a test's debug info was ~25% of its compile and most of
# its object (the cache's size); a local build keeps it to debug a test.
option(D2D_TESTS_DEBUG_INFO "Build the tests with debug info" ON)
# Each test linked the static libraries, and with them ~180 MB of the game's
# debug info, ~400 times over. The tests link shared copies instead, made
# from the same objects (cmake/TestsShared.cmake), so the libraries compile
# position-independent; the apps still link them statically. Not on Windows:
# the libraries export nothing a DLL could.
if(D2D_BUILD_TESTS AND NOT (WIN32 OR ANDROID OR EMSCRIPTEN OR VITA OR NINTENDO_SWITCH))
    set(_d2d_tests_shared_default ON)
else()
    set(_d2d_tests_shared_default OFF)
endif()
option(D2D_TESTS_SHARED "Link the tests against shared copies of the libraries" ${_d2d_tests_shared_default})
if(D2D_TESTS_SHARED)
    set(CMAKE_POSITION_INDEPENDENT_CODE ON)
    # GCC's -fPIC would let another library replace any of ours at load, and so
    # inline none across functions; the apps, linking them statically, can't.
    if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
        add_compile_options("$<$<COMPILE_LANGUAGE:C,CXX>:-fno-semantic-interposition>")
    endif()
endif()
# Debug info compressed (zstd, else zlib) in the objects and what links them:
# about a third the size, and gdb reads it as it is. Not on Apple: Mach-O
# keeps no compressed sections, and its clang only warns that it can't.
# -Werror in the checks, so a flag that only warns fails them too.
if(NOT MSVC AND NOT APPLE)
    include(CheckCXXCompilerFlag)
    include(CheckLinkerFlag)
    set(CMAKE_REQUIRED_FLAGS -Werror)
    foreach(flag -gz=zstd -gz)
        string(MAKE_C_IDENTIFIER "D2D_HAS${flag}" var)
        check_cxx_compiler_flag(${flag} ${var}_COMPILE)
        check_linker_flag(CXX ${flag} ${var}_LINK)
        if(${var}_COMPILE AND ${var}_LINK)
            add_compile_options("$<$<AND:$<COMPILE_LANGUAGE:C,CXX>,$<CONFIG:Debug,RelWithDebInfo>>:${flag}>")
            add_link_options("$<$<CONFIG:Debug,RelWithDebInfo>:${flag}>")
            break()
        endif()
    endforeach()
    unset(CMAKE_REQUIRED_FLAGS)
endif()

# Components (shared libs) must configure before apps/tests that link them.
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/components/CMakeLists.txt")
    add_subdirectory(components)
endif()
# Tools before apps: the package (apps/CMakeLists.txt) ships some of them.
if(D2D_BUILD_TOOLS AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/tools/CMakeLists.txt")
    add_subdirectory(tools)
endif()
if(D2D_BUILD_APPS AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/apps/CMakeLists.txt")
    add_subdirectory(apps)
endif()
if(D2D_BUILD_TESTS AND BUILD_TESTING AND
   EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/tests/CMakeLists.txt")
    add_subdirectory(tests)
endif()
