"""GridPilot local control plane. Never connect to ambient databases."""

import argparse
import socket
from contextlib import ExitStack
from pathlib import Path
from threading import Thread

from werkzeug.serving import make_server

from app import DEFAULT_ENVIRONMENTS, ENVIRONMENTS, WORKSPACES, create_app

HOST = "127.0.0.1"


def workspace(mode, environment, port):
    return create_app(
        {"DEMO": mode == "demo", "ENVIRONMENT": environment, "PORT": port}
    )


def announce(mode, environment, port):
    label = "测试模式" if mode == "demo" else "工作区"
    print(
        f"GridPilot [{label} · {ENVIRONMENTS[environment]}]  http://{HOST}:{port}/",
        flush=True,
    )


def serve_all(mode):
    with ExitStack() as stack:
        # Reserve all three ports before opening or migrating any database.
        listeners = {}
        for env, (_, port) in WORKSPACES[mode].items():
            try:
                listeners[env] = stack.enter_context(socket.create_server((HOST, port)))
            except OSError as exc:
                raise SystemExit(
                    f"无法启动{ENVIRONMENTS[env]}，端口 {port} 不可用：{exc}"
                ) from exc
        servers = []
        for env, listener in listeners.items():
            port = WORKSPACES[mode][env][1]
            app = workspace(mode, env, port)
            server = make_server(HOST, port, app, threaded=True, fd=listener.fileno())
            servers.append(stack.enter_context(server))
        for env, (_, port) in WORKSPACES[mode].items():
            announce(mode, env, port)
        # Ctrl+C stops the foreground server and unwinds the others in this process.
        for server in servers[1:]:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
        servers[0].serve_forever()


def main():
    parser = argparse.ArgumentParser(description="GridPilot · 服务器任务调度与产出评测平台")
    parser.add_argument(
        "--mode",
        choices=("live", "test", "demo"),
        default="live",
        help="live 可接入执行端，test 仅使用本地测试数据。旧参数 demo 与 test 等效。",
    )
    parser.add_argument(
        "--env",
        "--environment",
        choices=ENVIRONMENTS,
        help="开发 dev、测试 test、生产 prod。工作区默认 prod，测试模式默认 test",
    )
    parser.add_argument(
        "--all", action="store_true", help="同时启动当前模式下的三套环境"
    )
    parser.add_argument("--port", type=int, help="自定义单个环境的端口")
    parser.add_argument(
        "--import-dir",
        type=Path,
        help="Import local JSON exports into an empty live database",
    )
    args = parser.parse_args()
    # Keep the original database, cookie and port mappings for local test data.
    if args.mode == "test":
        args.mode = "demo"
    if args.all:
        if args.env or args.port is not None or args.import_dir:
            parser.error("--all 不能同时指定 --env、--port 或 --import-dir")
        return serve_all(args.mode)
    if args.import_dir and args.mode != "live":
        parser.error("导入仅支持 --mode live，在空工作区执行。")
    env = args.env or DEFAULT_ENVIRONMENTS[args.mode]
    port = args.port if args.port is not None else WORKSPACES[args.mode][env][1]
    if not 1 <= port <= 65535:
        parser.error("端口需在 1 到 65535 之间")
    app = workspace(args.mode, env, port)
    if args.import_dir:
        from app.store import import_legacy

        with app.app_context():
            import_legacy(args.import_dir)
        return
    announce(args.mode, env, port)
    app.run(host=HOST, port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
