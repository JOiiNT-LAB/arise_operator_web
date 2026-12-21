# arise_operator_web

One web page for the operator: the camera, what `arise_object_locator` saw, the chat with the robot and a
STOP button. The page has no control logic of its own: it calls the same ROS interfaces as the terminal
chat, so confirmations, limits and refusals stay where they are.

```
browser ── HTTP ──► operator_web ── /skill/llm_app (action) ──► llm_app ──► robot skills
                                 ── /stop_sequence (Trigger) ──► arm controller
                                 ◄─ camera image, /object_locator/debug_image, /sequence_state
                                 ◄─ /operator_notice (std_msgs/String) from any module
```

It needs only `sensor_msgs`, `std_msgs` and `std_srvs`. The interfaces of the other modules are optional:
`arise_llm_app_msgs` + `std_skills` for the chat, `arise_arm_interfaces` for the sequence diagram.
A module not installed or not running is reported in its panel; the rest of the page works.

## Use

```bash
colcon build --packages-up-to arise_operator_web
ros2 launch arise_operator_web arise_operator_web.launch.py
```

Then open http://127.0.0.1:8080. With the ROS 2 Arise stack: `bringup.launch.py ... enable_web:=true`: there the page
shows the ArUco result image (`/aruco_single/result`, or `/aruco_markers/result` with `marker_ids`), so the
operator sees the marker box and the marker search stays on without an image viewer.

The launch file takes `host`, `port`, `use_sim_time` and `camera_topic`; the other parameters below are set
with `--ros-args -p`.

The chat speaks as caller `web`: a command that needs a confirmation is confirmed by answering "conferma" (or
"sì") from the page within 15 s.

| Parameter | Default | |
|---|---|---|
| `host`, `port` | `127.0.0.1`, `8080` | `0.0.0.0` opens the page to the network: anyone who reaches it can move the robot |
| `camera_topic` | `/camera/camera/color/image_raw` | rgb8, bgr8, rgba8 or bgra8 |
| `debug_topic` | `/object_locator/debug_image` | |
| `chat_action` | `/skill/llm_app` | `arise_llm_app_msgs/action/LlmApp` |
| `stop_service` | `/stop_sequence` | `std_srvs/srv/Trigger` |
| `sequence_topic` | `/sequence_state` | `arise_arm_interfaces/msg/SequenceState`: the diagram at the top |
| `notice_topic` | `/operator_notice` | `std_msgs/msg/String`: texts for the operator from any module (e.g. ARISE Ergo's posture alerts), shown in the chat log |

The STOP button stops the running sequence through the controller. It is not an emergency stop:
keep the robot's own emergency button within reach.

## Licence

Apache-2.0.
