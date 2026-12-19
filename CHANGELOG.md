# Changelog

## Unreleased (arise-v2)

- The chat uses the action type `arise_llm_app_msgs/action/LlmApp` (package renamed in `arise_llm_app`);
  the action name `/skill/llm_app` is unchanged.

## Unreleased

First version.

- Web page with the camera, the last image of `arise_object_locator`, the chat with the robot (action
  `/skill/llm_app`) and STOP (`/stop_sequence`). Standard library HTTP server, no new dependency.
- Diagram of the robot's sequence from `/sequence_state`: saved steps, the one running, done, failed or stopped.
