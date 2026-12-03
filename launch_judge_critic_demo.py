"""Open an existing combined demo, or start it once on its own local port."""
import json
import os
from pathlib import Path
import socket
import sys
import urllib.request
import webbrowser


def main():
    root = Path(__file__).resolve().parent
    port = int(os.getenv('CRITIC_PORT', '8768'))
    origin = f'http://127.0.0.1:{port}'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(origin + '/api/status.json', timeout=2) as response:
            status = json.load(response)
        if status.get('appId') == 'critic-demo-local' and status.get('workflow') == 'judge-critic':
            webbrowser.open(origin)
            print('Judge → Critic 已在运行：' + origin)
            return
    except (OSError, ValueError):
        pass
    with socket.socket() as probe:
        try:probe.bind(('127.0.0.1', port))
        except OSError:raise SystemExit(f'端口 {port} 已被其他服务占用，请修改 CRITIC_PORT 后重试。')
    os.environ['CRITIC_PORT'] = str(port)
    os.environ['CRITIC_REVIEW_WORKFLOW'] = 'judge-critic'
    os.chdir(root)
    os.execv(sys.executable, [sys.executable, str(root / 'server.py'), '--open-browser'])


if __name__ == '__main__':
    main()
