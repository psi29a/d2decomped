# SPDX-License-Identifier: GPL-3.0-or-later
# game.exe's compiled excel tables (.bin) read back into txt::Tables, by its own column lists.
add_library(txtbin STATIC bin_table.cpp)
target_include_directories(txtbin PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(txtbin PUBLIC txt)
target_compile_features(txtbin PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
