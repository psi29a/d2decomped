# SPDX-License-Identifier: GPL-3.0-or-later
# Its own directory: ctest reads a directory's TEST_INCLUDE_FILES before that directory's tests, and tests/' own before
# this one.
get_property(d2d_no_skip_tests DIRECTORY ${PROJECT_SOURCE_DIR}/tests PROPERTY TESTS)
if (WIN32)
    list(REMOVE_ITEM d2d_no_skip_tests test_save_full_disk)   # the file size limit is POSIX's
endif()
list(JOIN d2d_no_skip_tests " " d2d_no_skip_tests)
configure_file(no_skips.cmake.in no_skips.cmake @ONLY)
set_property(DIRECTORY PROPERTY TEST_INCLUDE_FILES ${CMAKE_CURRENT_BINARY_DIR}/no_skips.cmake)
