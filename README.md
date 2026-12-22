# 行情监控 · GOLD DESK

A1 本地隔离开发版本。

## 快速启动

```bash
# 方式 1：使用启动脚本（自动创建虚拟环境）
./start.sh

# 方式 2：手动启动
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python server.py
```

访问地址：
- 首页：http://localhost:8022/market
- 事件：http://localhost:8022/market/events
- 估值：http://localhost:8022/market/valuation

## 项目结构

```
AGENTS.md  README.md  A1-DELIVERY.md   交接与验收记录
server.py                              FastAPI 入口，只读，仅回环
engine/demo.py                         虚构演示数据（默认）
engine/{market,mcache,valuation}.py    公开行情源与缓存（GOLD_DESK_LIVE=1 时使用）
static/                                三个页面、共享样式、图标
tests/test_a1_smoke.py                 冒烟测试
```

默认不联网。`GOLD_DESK_LIVE=1` 才会对演示标的以外的代码和估值接口读公开行情源，A1 未验收该路径。

验收结果、与原页面的差异、未验证项见 [A1-DELIVERY.md](./A1-DELIVERY.md)。

## 免责声明与许可

本项目只展示行情事实和按固定规则计算的结构信号，不构成任何投资建议，也不执行交易。仓库内的行情、持仓、事件均为虚构演示数据。`GOLD_DESK_LIVE=1` 使用的第三方行情接口不属于本项目，其使用条款和稳定性由数据方决定，使用者自行承担风险。

代码以 [MIT 协议](./LICENSE) 发布，协议不涉及第三方数据的授权。
