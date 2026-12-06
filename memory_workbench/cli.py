import argparse
import json
import tempfile
from pathlib import Path
from .fixtures import seed
from .store import Store
from .harness import Harness


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["serve", "benchmark", "seed"])
    ap.add_argument("--data", default=".data")
    ap.add_argument("--output", default="reports/demo")
    ap.add_argument("--port", type=int, default=8767)
    args = ap.parse_args()
    Path(args.data).mkdir(parents=True, exist_ok=True)
    if args.command == "serve":
        import uvicorn
        from .api import create_app

        uvicorn.run(
            create_app(args.data, seed_demo=True), host="127.0.0.1", port=args.port
        )
    elif args.command == "seed":
        seed(Store(str(Path(args.data) / "memory.sqlite")))
        print("Synthetic sources loaded.")
    else:
        from .benchmark import evaluate

        with tempfile.TemporaryDirectory() as directory:
            store = Store(str(Path(directory) / "memory.sqlite"))
            seed(store)
            harness = Harness(store, str(Path(directory) / "checkpoints.sqlite"))
            try:
                print(json.dumps(evaluate(store, harness, args.output), indent=2))
            finally:
                harness.close()


if __name__ == "__main__":
    main()
