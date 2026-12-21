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

"""
Operator web page: the camera, what object_locator saw, the chat with the robot and STOP.

Texts for the operator published by any module on notice_topic (std_msgs/String, e.g. ARISE
Ergo's posture alerts) appear in the chat log as 'notice' lines.

The page has no control logic of its own: it calls the same interfaces as the terminal chat,
so confirmations, limits and refusals stay where they are.

GET  /                -> the page
GET  /camera.jpg      -> last camera image (204 if none yet)
GET  /debug.jpg       -> last image of object_locator, masks and answer on top (204 if none)
GET  /log?after=N     -> {"lines": [[who, text], ...]} from line N on
GET  /sequence        -> {"steps", "current", "state", "message"}, or {} if never received
POST /say  {"text"}   -> goal to the chat action, answers appear in /log
POST /stop            -> {"success", "message"} of the stop service
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
from urllib.parse import parse_qs, urlparse

from ament_index_python.packages import get_package_share_directory
import cv2
import numpy as np
import rclpy
from rclpy.action import ActionClient
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, qos_profile_sensor_data, QoSProfile
from sensor_msgs.msg import Image
from std_msgs.msg import String
from std_srvs.srv import Trigger

# The interfaces of other modules are optional: without one its panel says so, the rest works.
try:
    from arise_llm_app_msgs.action import LlmApp
    from std_skills.msg import Meta
except ImportError:
    LlmApp = Meta = None
try:
    from arise_arm_interfaces.msg import SequenceState
except ImportError:
    SequenceState = None

MAX_BODY = 4096
MAX_TEXT = 500
STOP_TIMEOUT_S = 2.0
_CHANNELS = {'rgb8': 3, 'bgr8': 3, 'rgba8': 4, 'bgra8': 4}


def to_jpeg(msg):
    """Encode a color sensor_msgs/Image as JPEG; None for other encodings."""
    n = _CHANNELS.get(msg.encoding)
    if n is None:
        return None
    rows = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)
    image = rows[:, :msg.width * n].reshape(msg.height, msg.width, n)[:, :, :3]
    if msg.encoding.startswith('rgb'):
        image = image[:, :, ::-1]
    return cv2.imencode('.jpg', np.ascontiguousarray(image), [cv2.IMWRITE_JPEG_QUALITY, 80])[1]


class OperatorWeb(Node):

    def __init__(self):
        super().__init__('operator_web')
        self.declare_parameter('host', '127.0.0.1')
        self.declare_parameter('port', 8080)
        self.declare_parameter('camera_topic', '/camera/camera/color/image_raw')
        self.declare_parameter('debug_topic', '/object_locator/debug_image')
        self.declare_parameter('chat_action', '/skill/llm_app')
        self.declare_parameter('stop_service', '/stop_sequence')
        self.declare_parameter('sequence_topic', '/sequence_state')
        self.declare_parameter('notice_topic', '/operator_notice')
        self.images = {}  # 'camera' / 'debug' -> last message, encoded only when asked for
        self._lines, self._lock = [], threading.Lock()
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        for key, qos in (('camera', qos_profile_sensor_data), ('debug', latched)):
            self.create_subscription(Image, self._value(f'{key}_topic'),
                                     lambda msg, key=key: self.images.__setitem__(key, msg), qos)
        self.sequence = {}
        if SequenceState is not None:
            self.create_subscription(SequenceState, self._value('sequence_topic'),
                                     self._on_sequence, latched)
        self.create_subscription(String, self._value('notice_topic'),
                                 lambda msg: self.add('notice', msg.data), 10)
        self._chat = LlmApp and ActionClient(self, LlmApp, self._value('chat_action'))
        self._stop = self.create_client(Trigger, self._value('stop_service'))

    def _on_sequence(self, msg):
        self.sequence = {'steps': list(msg.steps), 'current': msg.current, 'state': msg.state,
                         'message': msg.message}

    def _value(self, name):
        return self.get_parameter(name).value

    def add(self, who, text):
        with self._lock:
            self._lines.append((who, text))

    def lines_after(self, n):
        with self._lock:
            return self._lines[n:]

    def say(self, text):
        self.add('you', text)
        if self._chat is None:
            self.add('error', 'chat not available: arise_llm_app_msgs is not installed')
            return
        if not self._chat.server_is_ready():
            self.add('error', f"chat not available: no {self._value('chat_action')} (llm_app)")
            return
        goal = LlmApp.Goal(skill_data=text, meta=Meta(caller='web', priority=Meta.NORMAL_PRIORITY))
        self._chat.send_goal_async(
            goal, feedback_callback=lambda f: self.add('progress', f.feedback.feedback.data_str)
        ).add_done_callback(self._on_accepted)

    def _on_accepted(self, future):
        handle = future.result()
        if not handle.accepted:
            self.add('error', 'request rejected by the robot')
            return
        handle.get_result_async().add_done_callback(
            lambda f: self.add('robot', f.result().result.value))

    def stop(self):
        if not self._stop.service_is_ready():
            answer = (False, f"no {self._value('stop_service')}: is the arm controller running?")
        else:
            done = threading.Event()
            future = self._stop.call_async(Trigger.Request())
            future.add_done_callback(lambda _: done.set())
            if done.wait(STOP_TIMEOUT_S):
                answer = (future.result().success, future.result().message)
            else:
                answer = (False, 'the stop service did not answer')
        self.add('stop' if answer[0] else 'error', f'STOP: {answer[1]}')
        return answer


def handler(node, page):
    """HTTP handler bound to the node and to the page bytes."""
    class Handler(BaseHTTPRequestHandler):

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == '/':
                self._send(200, page, 'text/html; charset=utf-8')
            elif url.path in ('/camera.jpg', '/debug.jpg'):
                msg = node.images.get(url.path[1:-4])
                jpeg = to_jpeg(msg) if msg is not None else None
                if jpeg is None:
                    self._send(204, b'', 'image/jpeg')
                else:
                    self._send(200, jpeg.tobytes(), 'image/jpeg')
            elif url.path == '/sequence':
                self._json(node.sequence)
            elif url.path == '/log':
                after = parse_qs(url.query).get('after', ['0'])[0]
                lines = node.lines_after(int(after) if after.isdigit() else 0)
                self._json({'lines': lines})
            else:
                self._send(404, b'', 'text/plain')

        def do_POST(self):
            if self.path == '/stop':  # first and without a body: nothing may delay it
                success, message = node.stop()
                self._json({'success': success, 'message': message})
                return
            length = int(self.headers.get('Content-Length') or 0)
            if self.path != '/say' or not 0 < length <= MAX_BODY:
                self._send(400, b'', 'text/plain')
                return
            try:
                text = str(json.loads(self.rfile.read(length))['text']).strip()[:MAX_TEXT]
            except (ValueError, KeyError, TypeError):
                text = ''
            if not text:
                self._send(400, b'', 'text/plain')
                return
            node.say(text)
            self._send(204, b'', 'text/plain')

        def _json(self, data):
            self._send(200, json.dumps(data).encode(), 'application/json')

        def _send(self, code, body, kind):
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass  # one line per image request would flood the launch output

    return Handler


def main():
    rclpy.init()
    node = OperatorWeb()
    with open(os.path.join(get_package_share_directory('arise_operator_web'), 'index.html'),
              'rb') as f:
        page = f.read()
    address = (node.get_parameter('host').value, node.get_parameter('port').value)
    server = ThreadingHTTPServer(address, handler(node, page))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    node.get_logger().info(f'Operator page on http://{address[0]}:{address[1]}')
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        server.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
