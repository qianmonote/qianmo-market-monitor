# A1 本地隔离 · 交付记录

日期：2026-12-23 · 执行：Kiro CLI · 状态：**待 LO 验收**（见「未验证」）

## 做了什么

新建 `~/repos/qianmo-market-monitor`，复制行情页、结构事件页、估值全量页和共享样式，新写 FastAPI 入口 `server.py`。默认使用虚构演示数据（`engine/demo.py`），启动和渲染都不联网，不读取原仓库的 `market.json`、日志、估值快照或任何凭据。原仓库只读，未修改。

## 与原页面的差异（均为 A1 范围内的有意改动）

| 改动 | 原因 |
|---|---|
| 去掉子页「切换模块」下拉（含销售 Copilot、历史归档、门户入口） | 不暴露原站 |
| 去掉首页「＋自选」弹窗、跑马灯「×」及对应写接口调用 | 云端首版关闭自选写入 |
| 去掉页脚「旧版三栏」链接；页脚改标「演示数据」 | `market-classic` 留在 Mac；演示数据需显式标注 |
| 页脚数据源文案改为「LIVE 模式：腾讯行情 / 蛋卷；默认为虚构演示数据」 | 与默认行为一致 |
| 删除上述功能遗留的死 CSS | 无功能影响 |
| 复制 `favicon.ico`、`icons/icon-32.png` | 原页面引用 |

UI 有改动，但新项目 `docs/design/` 尚无设计归档，**未做设计同步和 `design-check`**，留给 LO 决定是否补。

## 运行与测试

```bash
cd ~/repos/qianmo-market-monitor
./start.sh                                   # 建 venv、装依赖、启动，端口 8022（GOLD_DESK_PORT 可改）
venv/bin/python -m unittest discover -s tests -v
```

页面：`/market`、`/market/events`、`/market/valuation`、深链 `/market/events?symbol=demo-d&tf=m60`。
API（GET，只读）：`/api/market/{watchlist,events,valuation,valuation/all}`、`/api/market/quote/{symbol}`、`/api/market/structure/{symbol}`。

## 实测结果

- `unittest` 12 项通过：路由、数据形状（与页面读取的字段一致）、无越界入口、只读（POST 返回 404/405）、文档页关闭、非法代码拒绝、演示数据不联网。
- ego-browser 实测（Chrome，1920 宽）：
  - 首页：2 张持仓卡；信号 5 条且不含非为准记录；估值 3 条；跑马灯 6 项；日历事件 2 条；其中一张卡显示「日线底部结构为准（12-20 起）」，另一张显示「无为准结构」；两个「更多」均 `target=_blank`。
  - 事件页：共 8 条。筛选「顶部」得 5 条，再叠「失效」得 1 条；搜索「接替」得 1 条；深链 `?symbol=demo-d&tf=m60` 预选标的与周期，显示 2 / 8 条。
  - 估值页：5 行；外链新窗口打开；无模块切换器。
- 控制台：三页加载期间无 `exceptionThrown`、无 error/warning 级日志、无资源加载失败（已用注入的已知错误验证抓取方式有效）。
- 8020 原服务实测仍在运行（pid 未变）；测试服务已停止，8022 无监听。

## 未验证与已知问题

- **未与视觉基线截图比对。** 三张 `2026-12-22-rename-market*-1920.png` 可能含真实持仓，按「不读取私人文件」未打开。请 LO 本地对照。
- **未测 `GOLD_DESK_LIVE=1`**（联网读公开源）路径，A1 不作为验收项。
- 演示数据的差异：估值页副标题仍写「蛋卷全历史口径」，外链指向蛋卷的 `DEMO01…` 代码会 404；页面标题仍带「阡陌工作台」（沿用原基线）。
- 首页「周期」一行里 `m60` 状态等字段为演示值，不代表规则引擎输出。
- 结构判定（MACD、成立/失效）、回放、持久化均**未迁移**，属 A2–A4。
- 首次启动端口检查：曾有一次 8021 绑定失败，原因未查明，之后改用 8022。
- 创建项目时目录里出现过一个非我创建的 `.kiro/settings/mcp.json`，已删除；若需要请重新生成。
- 未提交 Git，未建仓库，未部署，未登录任何服务器。

## 回退

删除 `~/repos/qianmo-market-monitor` 即可；原仓库无改动。
