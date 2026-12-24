# Linux desktop benchmark

Use a disposable GNOME test machine and the dedicated account `fftest` with home `/home/fftest`. The runner deletes Documents, Downloads, Pictures and editor state, resets dconf, and starts and stops the test desktop. Never use a personal account or a profile containing real sign-ins. Install the Linux desktop client and its service in the test environment first.

The optional bridge sends test inputs and screenshots to Claude using the CLI's normal login. It listens on loopback only, takes JSON only and has no authentication. Run it only on an isolated test machine. Leave the optional log off unless you intend to retain model output. Run `python3 claude_bridge.py 8897 claude-haiku-5-5 low` and set the sandbox client's chat URL to `http://127.0.0.1:8897/v1/chat/completions`. Keep model and settings identical across both builds. The bridge refuses requests for a while when reported utilization exceeds 85%.

From the disposable account with the test session bus and desktop service configured, run `python3 realworld.py /path/to/client /home/fftest/results --label baseline`. Repeat with a fresh label for each build. Use `--hard` for eight additional tasks or `--day --repeat 5` for a persistent desktop. Compare with `python3 compare.py /home/fftest/results/results.jsonl baseline candidate`. Never reuse labels across models. Verify the task counts because usage-limited tasks are omitted.

Run the offline checks with `python3 -m pytest -q test_claude_bridge.py test_sandbox.py` in this folder.
