"""
ONE command: sim + localization + navigation + RViz + waiter node.

    ros2 launch brew_bot cafe.launch.py [gui:=false] [rviz:=false] [waiter:=false]

Or in separate terminals:
    ros2 launch brew_bot sim.launch.py          # Gazebo
    ros2 launch brew_bot navigation.launch.py   # localization + Nav2 + RViz
    ros2 run brew_bot cafe_waiter.py            # order-taking node
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    pkg = get_package_share_directory('brew_bot')

    args = [
        DeclareLaunchArgument('gui', default_value='true'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('waiter', default_value='true',
                              description='start the order-taking waiter node'),
    ]

    sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'sim.launch.py')),
        launch_arguments={'gui': LaunchConfiguration('gui')}.items())

    navigation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'navigation.launch.py')),
        launch_arguments={'rviz': LaunchConfiguration('rviz')}.items())

    waiter = Node(
        package='brew_bot', executable='cafe_waiter.py', name='cafe_waiter',
        output='screen', parameters=[{'use_sim_time': True}],
        condition=IfCondition(LaunchConfiguration('waiter')))

    return LaunchDescription(args + [sim, navigation, waiter])
