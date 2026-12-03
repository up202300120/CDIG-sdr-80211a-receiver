# Copyright 2020 Free Software Foundation, Inc.
#
# This file is part of GNU Radio
#
# SPDX-License-Identifier: GPL-3.0-or-later
#

list(APPEND ieee802_11_python_files
    chunks_to_symbols_python.cc
    constellations_python.cc
    decode_mac_python.cc
    ether_encap_python.cc
    extract_csi_python.cc
    frame_equalizer_python.cc
    mac_python.cc
    mapper_python.cc
    parse_mac_python.cc
    signal_field_python.cc
    sync_long_python.cc
    sync_short_python.cc
    append_crc32_python.cc python_bindings.cc)

file(GLOB templates CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/docstrings/*_pydoc_template.h")
foreach(template IN LISTS templates)
    get_filename_component(name "${template}" NAME)
    string(REPLACE "_template" "" name "${name}")
    configure_file("${template}" "${CMAKE_CURRENT_BINARY_DIR}/${name}" COPYONLY)
endforeach()

pybind11_add_module(ieee802_11_python ${ieee802_11_python_files})
target_include_directories(ieee802_11_python PRIVATE "${CMAKE_CURRENT_BINARY_DIR}"
    "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(ieee802_11_python PRIVATE gnuradio-ieee802_11 Python3::NumPy)
get_filename_component(python_install_dir "${CDIG_PYTHON_INSTALL_DIR}" ABSOLUTE
    BASE_DIR "${CMAKE_INSTALL_PREFIX}")
file(RELATIVE_PATH library_from_python "${python_install_dir}" "${CMAKE_INSTALL_FULL_LIBDIR}")
set_target_properties(ieee802_11_python PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY "${CDIG_PYTHON_BUILD_DIR}"
    INSTALL_RPATH "$ORIGIN/${library_from_python}")
install(TARGETS ieee802_11_python LIBRARY DESTINATION "${CDIG_PYTHON_INSTALL_DIR}")
