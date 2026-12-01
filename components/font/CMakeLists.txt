# SPDX-License-Identifier: GPL-3.0-or-later
add_library(font INTERFACE)
target_include_directories(font INTERFACE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(font INTERFACE dc6 palette tbl)
target_compile_features(font INTERFACE cxx_std_${CMAKE_CXX_STANDARD})
