cmake_minimum_required(VERSION 3.8)
project(qr_generator)

find_package(ament_cmake REQUIRED)

file(GLOB images "${CMAKE_CURRENT_SOURCE_DIR}/QR_*.png")
if(images)
  install(FILES ${images} DESTINATION share/${PROJECT_NAME})
endif()

install(PROGRAMS make_qr.py DESTINATION lib/${PROJECT_NAME})

ament_package()
