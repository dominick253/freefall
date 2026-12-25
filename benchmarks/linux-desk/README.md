# Linux desktop benchmark

Use a disposable GNOME test machine and the dedicated account `fftest` with home `/home/fftest`. The runner deletes Documents, Downloads, Pictures and editor state, resets dconf, and starts and stops the test desktop. Never use a personal account or a profile containing real sign-ins. Install the Linux desktop client and its service in the test environment first.

The optional bridge sends test inputs and screenshots to Claude using the CLI's normal login. It listens on loopback only, takes JSON only and has no authentication. Run it only on an isolated test machine. Leave the optional log off unless you intend to retain model output. Run `python3 claude_bridge.py 8897 claude-haiku-5-5 low` and set the sandbox client's chat URL to `http://127.0.0.1:8897/v1/chat/completions`. Keep model and settings identical across both builds. The bridge refuses requests for a while when reported utilization exceeds 85%.

From the disposable account with the test session bus and desktop service configured, run `python3 realworld.py /path/to/client /home/fftest/results --label baseline`. Repeat with a fresh label for each build. Use `--hard` for eight additional tasks or `--day --repeat 5` for a persistent desktop. Compare with `python3 compare.py /home/fftest/results/results.jsonl baseline candidate`. Never reuse labels across models. Verify the task counts because usage-limited tasks are omitted.

Run the offline checks with `python3 -m pytest -q test_claude_bridge.py test_sandbox.py` in this folder.

## Live window smoothness

Use a disposable outer GNOME session on wayland-9 as fftest, with the FreeFall window extension, client, desktop service, GTK 4, AT-SPI and GStreamer installed. The probe controls that session, stops the test desktop and records its contents. Start with no other windows or active tasks. Use a fresh private output folder. From this folder in the test session run

```sh
out=$(mktemp -d)
python3 smooth_window.py /path/to/client "$out" "Bigger or smaller picture"
```

The four phases measure the animation source, incoming picture, GTK paint events and a 10 ms main loop timer. Each shows events per second and the 95th percentile and longest gaps in milliseconds. Compare like hardware, load and display modes. The last six seconds are recorded separately as smooth.avi so encoding cannot affect the timed phases. The width-change timing includes accessibility button activation. The recording samples motion at 25 fps and cannot measure 60 Hz delivery.

To isolate PipeWire from the UI, run `python3 smooth_stream.py /path/to/client "$out/anim.json"` separately. A setting with no negotiated caps gives no measurement. Run `python3 -m pytest -q test_smooth_metrics.py` to check the frame geometry and timing calculations without a desktop.
