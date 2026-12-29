"""Run the prebuilt xllamacpp OpenAI-compatible server for Emergence World."""

import os
import signal
import time

import xllamacpp as xlc


MODEL = os.environ.get(
    "EMERGENCE_MODEL",
    "/usr/share/ollama/.ollama/models/blobs/"
    "sha256-59656d7494d6376ca97e9e20b64ea2e16cd97f12ec6d47bfccba91cb785b5134",
)
HOST = os.environ.get("EMERGENCE_LLM_HOST", "0.0.0.0")
PORT = int(os.environ.get("EMERGENCE_LLM_PORT", "5933"))
CONTEXT = int(os.environ.get("EMERGENCE_LLM_CONTEXT", "131072"))


def main() -> None:
    params = xlc.CommonParams()
    params.model.path = MODEL
    params.hostnames = [HOST]
    params.port = PORT
    params.n_ctx = CONTEXT
    params.n_parallel = 1
    params.n_gpu_layers = -1
    params.cont_batching = True
    params.cache_prompt = True

    print(
        f"[xllamacpp] loading model={MODEL} host={HOST} port={PORT} "
        f"context={CONTEXT} parallel=1",
        flush=True,
    )
    server = xlc.Server(params)
    print(
        f"[xllamacpp] ready address={server.listening_address} "
        f"startup_attempts={server.startup_attempts}",
        flush=True,
    )

    def stop(_signum: int, _frame: object) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while True:
        time.sleep(5)


if __name__ == "__main__":
    main()
