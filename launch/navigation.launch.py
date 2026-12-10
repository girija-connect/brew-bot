import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from nav2_common.launch import RewrittenYaml


def generate_launch_description():
    pkg = get_package_share_directory('brew_bot')
    nav2_bringup = get_package_share_directory('nav2_bringup')

    use_sim_time = LaunchConfiguration('use_sim_time')
    sim_time_param = ParameterValue(use_sim_time, value_type=bool)

    args = [
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('map', default_value=os.path.join(pkg, 'maps', 'cafe_map.yaml')),
        DeclareLaunchArgument('keepout_mask',
                              default_value=os.path.join(pkg, 'maps', 'cafe_keepout_mask.yaml'),
                              description='keep-out / preferred-lane mask (same frame as the map)'),
        DeclareLaunchArgument('local_keepout_mask',
                              default_value=os.path.join(pkg, 'maps', 'cafe_keepout_mask_local.yaml'),
                              description='keep-out mask for the local costmap (margin removed)'),
        DeclareLaunchArgument('params_file', default_value=os.path.join(pkg, 'config', 'nav2.yaml')),
        DeclareLaunchArgument('rviz', default_value='true'),
    ]

    params = RewrittenYaml(
        source_file=LaunchConfiguration('params_file'),
        root_key='',
        param_rewrites={'use_sim_time': use_sim_time},
        convert_types=True)

    # --- localization: map_server + AMCL (map -> odom)
    localization = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(pkg, 'launch', 'localization.launch.py')),
        launch_arguments={
            'use_sim_time': use_sim_time,
            'run_amcl': 'true',
            'map': LaunchConfiguration('map'),
        }.items())

    # --- keep-out zones: mask publisher + filter info, with their own lifecycle manager
    keepout = [
        Node(package='nav2_map_server', executable='map_server', name='filter_mask_server',
             output='screen',
             parameters=[params, {'yaml_filename': LaunchConfiguration('keepout_mask')}]),
        Node(package='nav2_map_server', executable='map_server', name='local_filter_mask_server',
             output='screen',
             parameters=[params, {'yaml_filename': LaunchConfiguration('local_keepout_mask')}]),
        Node(package='nav2_map_server', executable='costmap_filter_info_server',
             name='costmap_filter_info_server', output='screen', parameters=[params]),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_costmap_filters', output='screen',
             parameters=[{'use_sim_time': sim_time_param,
                          'autostart': True,
                          'node_names': ['filter_mask_server', 'local_filter_mask_server',
                                         'costmap_filter_info_server']}]),
    ]

    # --- navigation servers
    lifecycle_nodes = [
        'controller_server',
        'smoother_server',
        'planner_server',
        'behavior_server',
        'bt_navigator',
        'waypoint_follower',
        'velocity_smoother',
    ]

    def nav2_node(package, executable, name, remappings=None):
        return Node(package=package, executable=executable, name=name, output='screen',
                    parameters=[params], remappings=remappings or [])

    nodes = [
        nav2_node('nav2_controller', 'controller_server', 'controller_server',
                  [('cmd_vel', 'cmd_vel_nav')]),
        nav2_node('nav2_smoother', 'smoother_server', 'smoother_server'),
        nav2_node('nav2_planner', 'planner_server', 'planner_server'),
        nav2_node('nav2_behaviors', 'behavior_server', 'behavior_server',
                  [('cmd_vel', 'cmd_vel_nav')]),
        nav2_node('nav2_bt_navigator', 'bt_navigator', 'bt_navigator'),
        nav2_node('nav2_waypoint_follower', 'waypoint_follower', 'waypoint_follower'),
        nav2_node('nav2_velocity_smoother', 'velocity_smoother', 'velocity_smoother',
                  [('cmd_vel', 'cmd_vel_nav'), ('cmd_vel_smoothed', 'cmd_vel')]),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_navigation', output='screen',
             parameters=[{'use_sim_time': sim_time_param,
                          'autostart': True,
                          'node_names': lifecycle_nodes}]),
    ]

    # --- RViz
    rviz = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(nav2_bringup, 'launch', 'rviz_launch.py')),
        launch_arguments={
            'namespace': '',
            'use_namespace': 'False',
            'rviz_config': os.path.join(pkg, 'rviz', 'nav2_default_view.rviz'),
        }.items(),
        condition=IfCondition(LaunchConfiguration('rviz')))

    return LaunchDescription(args + [localization] + keepout + nodes + [rviz])