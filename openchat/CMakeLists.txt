cmake_minimum_required(VERSION 3.16)
project(OpenChat LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 REQUIRED COMPONENTS Widgets Network)

add_library(apiclient STATIC src/ApiClient.cpp src/ApiClient.h)
target_link_libraries(apiclient PUBLIC Qt6::Core Qt6::Network)

add_executable(openchat
    src/main.cpp
    src/MainWindow.cpp src/MainWindow.h
    src/SettingsDialog.cpp src/SettingsDialog.h)
target_link_libraries(openchat PRIVATE apiclient Qt6::Widgets)
if(WIN32)
    set_target_properties(openchat PROPERTIES WIN32_EXECUTABLE ON)
endif()

# Небольшой тест разбора SSE-потока (запускается вручную, см. README)
add_executable(sse_test tests/sse_test.cpp)
target_link_libraries(sse_test PRIVATE apiclient)
