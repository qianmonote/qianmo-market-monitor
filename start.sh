#!/bin/bash
# 行情监控 GOLD DESK 启动脚本

set -e

cd "$(dirname "$0")"

echo "========================================"
echo "行情监控 GOLD DESK · A1 本地开发服务器"
echo "========================================"

# 检查虚拟环境
if [ ! -d "venv" ]; then
    echo "首次运行：创建虚拟环境..."
    python3 -m venv venv
    source venv/bin/activate
    echo "安装依赖..."
    pip install --upgrade pip
    pip install -r requirements.txt
else
    source venv/bin/activate
fi

# 启动服务器
echo ""
echo "启动服务器（端口 8022）..."
echo "首页：    http://localhost:8022/market"
echo "事件：    http://localhost:8022/market/events"
echo "估值：    http://localhost:8022/market/valuation"
echo ""
echo "按 Ctrl+C 停止服务器"
echo "========================================"
echo ""

python server.py
