"""Start The People's Charts: python run.py"""

import argparse
import threading
import webbrowser

from peoples_charts import create_app


def main():
    parser = argparse.ArgumentParser(description="Run The People's Charts on this computer.")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--data", help="folder for the database (default: ./data)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    parser.add_argument("--no-update-check", action="store_true", help="do not look for updates on start")
    args = parser.parse_args()

    app = create_app(args.data, check_updates=not args.no_update_check)
    address = f"http://127.0.0.1:{args.port}"
    print(f"The People's Charts is running at {address}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [address]).start()
    # Local only: there are no user accounts, so it must not be reachable from the network.
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
