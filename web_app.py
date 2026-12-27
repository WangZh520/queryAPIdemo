"""新版 Web 前端启动入口：python web_app.py [--host 127.0.0.1] [--port 8600]

打开浏览器访问 http://127.0.0.1:8600 即可使用（全屏交互界面，替代 / 补充原 Streamlit 入口）。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description="queryAPIdemo Web 前端")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8600)
    args = parser.parse_args()

    import uvicorn

    uvicorn.run("web.server:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
