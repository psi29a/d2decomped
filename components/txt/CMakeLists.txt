# SPDX-License-Identifier: GPL-3.0-or-later
# Header-only reader for D2's tab-separated excel tables (data\global\excel\*.txt).
add_library(txt STATIC txt.cpp)
target_include_directories(txt PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(txt PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
