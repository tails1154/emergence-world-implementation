# Emergence World — independent local recreation

This folder contains an independent, non-commercial research/educational recreation based on the public documentation in this repository. It is not the official Emergence World service and does not reproduce proprietary backend code or production data. See the upstream `LICENSE` and preserve Emergence AI attribution when distributing adaptations.

## Run

```bash
python -m pip install -r requirements.txt
python app.py --host 0.0.0.0 --port 6230 --model-url http://127.0.0.1:5933/v1
```

Open `http://127.0.0.1:6230`. The viewer receives live state over `/ws`. Use `--autostart` to begin turn scheduling immediately; otherwise use the Start button in the browser. Citizen turns always use the existing OpenAI-compatible llama-server. If the model is unavailable or returns malformed/unauthorized tool JSON, the world pauses and reports the error instead of switching to a scripted policy. State is persisted in `world.db`.

To reset the local recreation to Day 1, stop the current process and restart with `--reset`:

```bash
python app.py --reset --autostart --workers 10
```

Each world tick dispatches citizen model requests through a thread pool. `--workers` controls the maximum number of concurrent llama-server requests; tool mutations and clock advancement are then committed in deterministic citizen order. Set it to `1` for serialized debugging.

The recreation uses a controllable local-time tick for practical research. The documented 1:1 real-time behavior can be approximated with `--tick-seconds 3600` (one simulated hour per wall-clock hour), while the default is accelerated for development.

