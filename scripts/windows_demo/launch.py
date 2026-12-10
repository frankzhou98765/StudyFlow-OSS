"""Start the portable single-user demo in its own directory."""
import argparse
import os
from pathlib import Path
import webbrowser


def configure(root):
    # A developer may run the demo beside a live installation.
    for name in list(os.environ):
        if name.startswith(("PLANNER_", "LLM_", "DEEPSEEK_", "ACCOUNT_", "SMTP_")):
            del os.environ[name]
    data = root / "demo-data"
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        PLANNER_MODE="demo",
        PLANNER_AUTH_MODE="local",
        PLANNER_DB=str(data / "planner.db"),
        PLANNER_AUTH_ROOT=str(data / "accounts"),
        PLANNER_FRONTEND_DIR=str(root / "dist"),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    root = Path(__file__).resolve().parent
    os.chdir(root)
    configure(root)

    import uvicorn

    class DemoServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                port = self.servers[0].sockets[0].getsockname()[1]
                url = f"http://127.0.0.1:{port}"
                print(f"知序已启动  {url}", flush=True)
                if not options.no_browser:
                    webbrowser.open(url)

    # Let Windows choose an available loopback port, including when 8000 is in use.
    config = uvicorn.Config("backend.main:app", host="127.0.0.1", port=0)
    server = DemoServer(config)
    server.run()
    if not server.started:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
