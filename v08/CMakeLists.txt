cmake_minimum_required(VERSION 3.21)
project(zxattr VERSION 0.8.18 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTORCC ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release)
endif()

find_package(Qt6 6.5 REQUIRED COMPONENTS Widgets)

# WIN32: a window, and no DOS box behind it
qt_add_executable(zxattr WIN32
    src/main.cpp
    src/app.cpp src/app.h
    src/screen.cpp
    src/ask.cpp src/ask.h
    src/others.cpp src/others.h
    src/tk.cpp src/tk.h
    src/zx.cpp src/zx.h
    resources.qrc)
target_link_libraries(zxattr PRIVATE Qt6::Widgets)
