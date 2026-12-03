cmake_minimum_required(VERSION 3.18)
project(CDIGReceiver VERSION 1.0 LANGUAGES C CXX)

include(GNUInstallDirs)
find_package(PkgConfig REQUIRED)
pkg_check_modules(GNURADIO REQUIRED IMPORTED_TARGET
    gnuradio-runtime gnuradio-blocks gnuradio-filter gnuradio-analog
    gnuradio-fft gnuradio-digital volk)
find_path(Boost_INCLUDE_DIR boost/crc.hpp REQUIRED)
find_package(spdlog REQUIRED)
find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module NumPy)
set(PYBIND11_FINDPYTHON ON)
find_package(pybind11 CONFIG REQUIRED)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CDIG_PYTHON_BUILD_DIR "${PROJECT_BINARY_DIR}/python/ieee802_11")
set(CDIG_PYTHON_INSTALL_DIR
    "${CMAKE_INSTALL_LIBDIR}/python${Python3_VERSION_MAJOR}.${Python3_VERSION_MINOR}/site-packages/ieee802_11"
    CACHE PATH "Install destination for the ieee802_11 Python module")

add_subdirectory(lib)
add_subdirectory(include/ieee802_11)
add_subdirectory(python)
add_subdirectory(grc)
