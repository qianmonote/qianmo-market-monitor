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
engine/demo.py                         虚构演示数据（默认模式）
engine/refresh.py                      定时刷新任务：公开行情与估值快照
engine/store.py                        快照原子写入与过期判断
engine/{market,valuation}.py           公开行情源
config/public_symbols.json             公开标的白名单（不含持仓）
static/                                三个页面、共享样式、图标
deploy/                                systemd 单元与定时器、变更清单与回滚
tests/                                 42 项测试，不联网
```

## 两种模式

- `GOLD_DESK_MODE=demo`（默认）：虚构演示数据，不联网。
- `GOLD_DESK_MODE=snapshot`：只读 `engine.refresh` 写下的快照（`GOLD_DESK_DATA_DIR`）。请求处理中不访问外部网络；没有持仓，没有规则引擎，结构事件为空。

手动刷新：`GOLD_DESK_DATA_DIR=/tmp/gd venv/bin/python -m engine.refresh all`。失败时保留旧数据并标记过期，退出码为 1。

验收结果、与原页面的差异、未验证项见 [A1-DELIVERY.md](./A1-DELIVERY.md)；服务器部署见 [deploy/B1-change-list.md](./deploy/B1-change-list.md)。

## 免责声明与许可

本项目只展示行情事实和按固定规则计算的结构信号，不构成任何投资建议，也不执行交易。仓库内的行情、持仓、事件均为虚构演示数据。快照模式使用的第三方行情接口不属于本项目，其使用条款和稳定性由数据方决定，使用者自行承担风险。

代码以 [MIT 协议](./LICENSE) 发布，协议不涉及第三方数据的授权。
