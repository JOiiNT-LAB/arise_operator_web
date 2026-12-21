# Copyright 2026 Intellimech
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Start the operator web page, by default on http://127.0.0.1:8080."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

ARGUMENTS = {
    'host': ('127.0.0.1', 'Address to listen on: 0.0.0.0 opens the page to the network'),
    'port': ('8080', 'Port of the page'),
    'use_sim_time': ('false', 'true in simulation'),
    'camera_topic': ('/camera/camera/color/image_raw',
                     'Image shown on the page; an ArUco result image also keeps the marker search on'),
}


def generate_launch_description():
    """Declare the arguments and start the node."""
    return LaunchDescription([
        *(DeclareLaunchArgument(name, default_value=value, description=text)
          for name, (value, text) in ARGUMENTS.items()),
        Node(package='arise_operator_web', executable='arise_operator_web', output='screen',
             parameters=[{name: LaunchConfiguration(name) for name in ARGUMENTS}]),
    ])
