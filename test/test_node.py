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

from http.server import ThreadingHTTPServer
import json
import threading
import urllib.error
import urllib.request

from arise_operator_web.node import handler, to_jpeg
import cv2
import pytest
from sensor_msgs.msg import Image


def image(encoding, rgb):
    """1x2 image of one colour, with one byte of row padding."""
    pixel = list(rgb[::-1]) if encoding.startswith('bgr') else list(rgb)
    extra = [255] if encoding.endswith('a8') else []
    row = (pixel + extra) * 2 + [7]
    return Image(height=1, width=2, step=len(row), encoding=encoding, data=row)


@pytest.mark.parametrize('encoding', ['rgb8', 'bgr8', 'rgba8', 'bgra8'])
def test_to_jpeg_keeps_colours(encoding):
    decoded = cv2.imdecode(to_jpeg(image(encoding, (200, 30, 30))), cv2.IMREAD_COLOR)
    blue, green, red = decoded[0, 0].astype(int)
    assert red > 150 and green < 80 and blue < 80


def test_to_jpeg_refuses_depth():
    assert to_jpeg(Image(height=1, width=1, step=4, encoding='32FC1', data=[0] * 4)) is None


class FakeNode:

    def __init__(self):
        self.images, self.said, self.lines = {}, [], [('robot', 'hello')]
        self.sequence = {}

    def say(self, text):
        self.said.append(text)

    def stop(self):
        return True, 'stopped'

    def lines_after(self, n):
        return self.lines[n:]


@pytest.fixture
def server():
    node = FakeNode()
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), handler(node, b'<html></html>'))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield node, f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()


def call(url, body=None):
    request = urllib.request.Request(url, data=body, method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(request, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b''


def test_http(server):
    node, url = server
    assert call(url + '/') == (200, b'<html></html>')
    assert call(url + '/camera.jpg')[0] == 204
    assert json.loads(call(url + '/sequence')[1]) == {}
    node.images['camera'] = image('rgb8', (0, 0, 0))
    assert call(url + '/camera.jpg')[0] == 200
    assert json.loads(call(url + '/log?after=0')[1]) == {'lines': [['robot', 'hello']]}
    assert json.loads(call(url + '/log?after=x')[1]) == {'lines': [['robot', 'hello']]}
    assert json.loads(call(url + '/stop', b'')[1]) == {'success': True, 'message': 'stopped'}
    assert call(url + '/say', b'{"text": "  vedi il cubo rosso?  "}')[0] == 204
    assert node.said == ['vedi il cubo rosso?']


@pytest.mark.parametrize('body', [b'not json', b'{"text": "  "}', b'{"other": 1}', b'x' * 5000])
def test_say_refuses_bad_bodies(server, body):
    node, url = server
    assert call(url + '/say', body)[0] == 400
    assert node.said == []


def test_starts_without_the_other_modules_interfaces(monkeypatch):
    import importlib
    import sys
    import arise_operator_web.node as node_module
    for name in ('arise_llm_app_msgs.action', 'std_skills.msg', 'generic_arm_interfaces.msg'):
        monkeypatch.setitem(sys.modules, name, None)  # None: importing it raises ImportError
    try:
        module = importlib.reload(node_module)
        assert module.LlmApp is None and module.SequenceState is None
    finally:
        monkeypatch.undo()
        importlib.reload(node_module)
