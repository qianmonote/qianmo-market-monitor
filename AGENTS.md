# qianmo-market-monitor

行情监控 GOLD DESK 独立项目。

## 主文档

**所有涉及行情规则、拆分、回放、调度或部署的任务，先读本机主文档**：
[行情监控开发与部署方案](/Users/lane/Documents/03-项目管理/方案设计/行情监控-GOLD-DESK-开发与部署方案.md)

按第 7 节任务表和第 9 节最新交接继续。方案不是部署授权；测试不得覆盖真实日志或监控状态。

## 设计规范

设计文档位于 `docs/design/`。视觉基线来自原项目：
- 行情页 v2.7
- 结构事件页 v1.5  
- 估值全量页 v1.1

当前版本无对应 Stitch 稿，设计未同步。UI 变更遵守项目 UI 同步门。

## 范围边界

本项目只包含：
- 行情数据拉取（A 股、美股、LOF、黄金、估值）
- MACD 结构判定与事件记录
- 只读展示接口与 GOLD DESK 前端
- 虚构演示数据（engine/demo.py）

**不包含**：
- 销售 Copilot 功能
- 客户归档与录音转写
- 真实持仓与成本数据
- Kev 或其他模型密钥
- 生产环境凭据

## 本地开发

```bash
# 使用独立虚拟环境
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 启动开发服务器（端口 8022，仅回环；GOLD_DESK_PORT 可改）
python server.py

# 访问页面
open http://localhost:8022/market
open http://localhost:8022/market/events
open http://localhost:8022/market/valuation

# 运行测试（不访问真实数据）
python -m unittest discover -s tests -v
```

## 交接状态

- **创建日期**：2026-12-23
- **当前阶段**：A1 本地隔离开发
- **验收标准**：匿名样例跑通三页与只读行情 API，无原仓库/密钥可启动
- **后续任务**：见主文档第 7 节任务表
