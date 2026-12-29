# Emergence World — independent local recreation

This folder contains an independent, non-commercial research/educational recreation based on the public documentation in this repository. It is not the official Emergence World service and does not reproduce proprietary backend code or production data. See the upstream `LICENSE` and preserve Emergence AI attribution when distributing adaptations.

## Run

```bash
python -m pip install -r requirements.txt
python app.py --host 0.0.0.0 --port 6230 --model-url http://127.0.0.1:5933/v1
```

Open `http://127.0.0.1:6230`. The viewer receives live state over `/ws`. Use `--autostart` to begin turn scheduling immediately; otherwise use the Start button in the browser. Citizen turns always use the existing OpenAI-compatible llama-server. Malformed tool output is corrected through an unlimited retry loop by default (`--format-retries N` can bound it). State is persisted in `world.db`.

To reset the local recreation to Day 1, stop the current process and restart with `--reset`:

```bash
python app.py --reset --autostart --workers 10
```

To create the narrated video at a local wall-clock time, use a 12-hour time with an `A` or `P` suffix:

```bash
python app.py --autostart --create-video-at-real-world-time 1030A
```

The trigger uses the host machine's local time. If that time has already passed when the process starts, it creates the video immediately.

Each world tick dispatches citizen model requests through a thread pool. `--workers` controls the maximum number of concurrent llama-server requests; tool mutations and clock advancement are then committed in deterministic citizen order. Set it to `1` for serialized debugging.

The recreation uses a controllable local-time tick for practical research. The documented 1:1 real-time behavior can be approximated with `--tick-seconds 3600` (one simulated hour per wall-clock hour), while the default is accelerated for development.

For one real-world minute per in-world hour, use:

```bash
python app.py --autostart --game-hour-seconds 60
```

`--game-hour-seconds` is the scalable clock setting. For example, `10` means one simulated hour every ten real seconds. Model inference time is included in the cadence rather than added on top when it completes within the interval.

Use `--goal-days N` to stop after N completed days. Without it, the world continues until every agent is dead. Agents have energy and HP, can commit crimes, call for help, whisper as “A wise voice,” talk to the range-limited AI police officer, and be jailed.

Create a narrated story from the current world with the browser’s `CREATE VIDEO` button. It pauses the world, asks every citizen to reflect using its accumulated reasoning, decisions, memories, tool calls, and events, then asks the narrator to weave the perspectives together. The MP4 downloads in the browser and the source context is saved under `artifacts/`. For an automatic end-of-day export:

```bash
python app.py --reset --autostart --workers 1 --goal-days 7 --create-video 7
```

Video narration prefers Piper when `PIPER_BIN` and `PIPER_MODEL` are set. Example:

```bash
PIPER_BIN=/usr/local/bin/piper PIPER_MODEL=/path/to/voice.onnx python app.py --autostart
```

