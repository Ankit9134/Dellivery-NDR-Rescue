"""
Entry point — run from backend/ folder.

Commands:
  python main.py setup    # create sandbox tenant, print TMS_KEY
  python main.py api      # launch FastAPI server + ops console
  python main.py eval     # run eval harness (300 sample conversations)
  python main.py poll     # run poller only
"""
import sys
import os

# ensure backend/ is on path so imports work
sys.path.insert(0, os.path.dirname(__file__))


def setup():
    import tms_client as tms
    name = input("Tenant name: ").strip() or "dellivery-pilot"
    result = tms.create_tenant(name)
    print(f"\nTMS_KEY={result.get('key') or result.get('api_key') or result}")
    print("Add this to your .env file as TMS_KEY=<value>")


def api_server():
    import subprocess
    subprocess.run([sys.executable, "-m", "uvicorn", "api:app",
                    "--host", "0.0.0.0", "--port", "8000", "--reload"])


def eval_run():
    import eval
    eval.run_eval()


def poll():
    import poller
    poller.start()
    print("Polling... Ctrl+C to stop")
    import time
    while True:
        time.sleep(1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "dashboard"
    {"setup": setup, "api": api_server, "eval": eval_run, "poll": poll}.get(cmd, api_server)()
