#!/bin/zsh
# Use an existing Python with Flask. This launcher installs nothing.
set -u
cd -- "${0:A:h}" || exit 1
for interpreter in .venv/bin/python3 /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 python3; do
  if "$interpreter" -c "import flask, sys; assert sys.version_info >= (3,11)" 2>/dev/null; then
    print 'GridPilot 正式工作区 · 打开 http://127.0.0.1:7310/ 查看，登录后可切换开发、测试和生产环境。按 Control+C 停止。'
    exec "$interpreter" run.py --mode live --all
  fi
done
print '未检测到带 Flask 的 Python 3.11 或更高版本。请按 README.md 安装依赖后重试。'
exit 1
