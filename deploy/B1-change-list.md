# B1 首尔试跑：变更清单与回滚方案（草案，未执行）

状态：**已于 2026-12-23 在首尔执行（提交 `60bc06c`），LO 已批准。** 与原清单的差异见下方「实际执行」。
本文不含服务器地址、密钥或账号信息。

## 前置条件（未满足前不部署）

- [x] 确认目标主机是首尔：元数据 `ap-seoul-2`，2 核 / 3.7GiB / 59G / Ubuntu 24.04.4（2026-12-23 只读预检）。
- [x] 本机可用已有密钥免密登录；`known_hosts` 已有该主机密钥，按严格检查连接。
- [ ] A1 验收通过。方案规定 B1 还需 A2–A4 完成，若 LO 决定提前试跑，需明确放宽。
- [x] 只读预检（2026-12-23）：Asia/Shanghai，NTP 已同步；可用内存约 2.5GiB，交换区 2GiB 空闲；磁盘已用 22%；8022 空闲；Python 3.12.3，**缺 `ensurepip`**；无 `goldesk` 用户和 `/opt/gold-desk`；`ubuntu` 有免密 sudo。

### 预检发现（与方案「未部署应用」的描述不同）

主机上已有在运行的服务：`caddy`（监听 `:80`，管理端口 `127.0.0.1:2019`）、`hermes-dashboard`（`127.0.0.1:9119`）、`hermes` 与若干 node 进程，合计内存几百 MiB。本方案不碰这些服务和 80/443，只在 `127.0.0.1:8022` 新增一个进程。部署前需 LO 确认这些既有服务属于预期。

## 变更清单（全部为新增，不改既有服务）

| # | 变更 | 备注 |
|---|---|---|
| 1 | ~~安装 `python3.12-venv`（apt）~~ 改为：无 pip 的 `venv` + 本机取得的 pip 轮子自举 | 见「实际执行」，**服务器上无任何 apt 改动** |
| 2 | 新建系统用户 `goldesk`（无登录 shell、无 sudo） | 专用非 root 用户 |
| 3 | 新建目录 `/opt/gold-desk/{app,venv}`，属主 `goldesk` | 代码来自公开仓库 `main`，指定提交哈希 |
| 4 | 在 `/opt/gold-desk/venv` 建虚拟环境并 `pip install -r requirements.txt` | 不改系统 Python |
| 5 | 安装 `deploy/gold-desk.service` 到 `/etc/systemd/system/` 并启动 | 仅绑定 `127.0.0.1:8022`，`MemoryMax=400M`，`CPUQuota=100%` |

不做：不开放安全组/防火墙端口，不改 80/443，不装反向代理，不配置域名或 TLS，不启用任何定时任务，不上传 `market.json`、日志或持仓，不开启 `GOLD_DESK_LIVE`，不发送通知。

## 验收（只读访问）

通过本机 SSH 端口转发访问，不对公网暴露：

```bash
ssh -L 18022:127.0.0.1:8022 <首尔主机>
# 本机浏览器打开 http://127.0.0.1:18022/market
```

检查项：三页可打开、`systemctl status` 为 active、`systemd-cgtop` 内存低于 200MiB、既有服务（含其端口）状态与部署前一致。

## 回滚（按相反顺序，只撤销本清单内的变更）

```bash
sudo systemctl disable --now gold-desk
sudo rm /etc/systemd/system/gold-desk.service && sudo systemctl daemon-reload
sudo rm -rf /opt/gold-desk
sudo userdel goldesk
# python3.12-venv 保留（无害），如需移除再单独批准：sudo apt remove python3.12-venv
```

触发回滚：既有服务受影响、内存持续紧张、出现未授权访问。回滚不涉及任何数据，因为演示版没有持久化。

## 实际执行（2026-12-23）

- **未执行第 1 项 apt 安装。** `apt-get install -s python3.12-venv` 模拟显示会升级系统 `python3.12`、`libexpat1`、`setuptools` 等已有包，违反「不改系统 Python」。改用 `python3 -m venv --without-pip` 建环境，再用本机下载的 `pip-24.3.1` 轮子引导，服务器无 apt 改动。
- 其余 2–5 项按清单执行：用户 `goldesk`（系统用户、nologin）、`/opt/gold-desk/{app,venv}`（代码属主 root，只读）、依赖固定版本、systemd 单元。
- 验收：经 SSH 端口转发访问，三页 200、渲染与筛选正常、控制台无报错、`/docs` 404；公网直连 8022 不可达；服务重启后自动恢复且开机自启。
- 既有服务对比：部署前后仅新增 `gold-desk.service` 与 `127.0.0.1:8022`；Caddyfile 哈希不变；caddy、hermes-dashboard 仍运行。新服务约 29MiB。
- 过程中的失误：一次 pip 引导命令因 `|| true` 吞掉错误，发现输出为空后已核查并重做；一次本机 shell 调用写法错误，命令未发出。均未影响服务器。

## 定时刷新（2026-12-23，提交 `6c93586`）

**新增内容**

| 项 | 说明 |
|---|---|
| `gold-desk.service` 改为快照模式 | `GOLD_DESK_MODE=snapshot`、数据目录 `/var/lib/gold-desk`（`StateDirectory`，属主 `goldesk`，0750） |
| `gold-desk-refresh@.service`（oneshot） | 实例 `quotes`、`valuation`；内存上限 300M、CPU 50%、沙箱选项 |
| `gold-desk-refresh-quotes.timer` | 上海工作日 10:31、11:31、14:01、15:05、15:35（方案第 6 节），`Persistent=true` |
| `gold-desk-refresh-valuation.timer` | 上海工作日 20:00，`Persistent=true` |
| `config/public_symbols.json` | 公开标的白名单：沪深300、中证500、创业板指、中证白酒、现货黄金 |

**未做**：不抓美股、不抓 LOF/基金净值、不含持仓；无规则引擎，结构事件如实为空；无通知、无公网入口、无数据库；服务器无 apt 改动。

**逐源核对（首尔 vs 本机，同一时刻）**：4 个 A 股指数的源时间、现价、60 根日线完全一致；估值 63 个指数、源日期一致；现货黄金仅差几分钟（实时价）。首尔未出现 429 或 403。单次完整刷新约 3 秒。

**事故与修复**：首次部署同时启动两个刷新任务，两者共用一把锁，估值任务被跳过且记为成功，估值快照未生成。已改为按任务类型分锁，重叠的同类任务记为失败（退出码 1）。`job_runs.jsonl` 保留了那条错误记录，未改历史。修复后重放同样场景，两个任务均成功。

另有两次 SSH 连接被服务器在认证前断开（与第一台主机的现象相同），未影响服务器状态；重试前确认了无半截部署。短时间内连续建立多次 SSH 连接似乎会触发限流，后续操作应合并命令。

**回滚（只撤销本次新增，按相反顺序）**

```bash
sudo systemctl disable --now gold-desk-refresh-quotes.timer gold-desk-refresh-valuation.timer
sudo rm /etc/systemd/system/gold-desk-refresh@.service /etc/systemd/system/gold-desk-refresh-*.timer
sudo cp /opt/gold-desk/gold-desk.service.prev /etc/systemd/system/gold-desk.service   # 恢复演示模式单元
sudo systemctl daemon-reload && sudo systemctl restart gold-desk
sudo rm -rf /var/lib/gold-desk        # 仅快照与任务记录，可重新生成
# 代码回退：app.prev 是上一个版本目录；完全撤销见上文第一次部署的回滚
```

## 估值每日历史（D2，2026-12-23，本次提交）

LO 批准后实施。改动只在估值刷新链路，web 服务与 quotes 任务不受影响。

| 项 | 说明 |
|---|---|
| `engine/valuation.py` | 新增 `record_daily()`：估值刷新成功后按**源日期**追加 `<数据目录>/valuation/YYYY-MM-DD.json`，63 指数仅存代码/日期/PE/PB；蛋卷 0 值转 None；源日期实测为无年份 `MM-DD`，补年且跨年边界按上海时区判去年；同源日期重跑覆盖（幂等，timer 补跑不产生重复档案）；响应无源日期时拒绝落库。原 `save_snapshot()`（按机器日期建档、从不覆盖）为无调用方的死代码，已移除 |
| `engine/refresh.py` | `refresh_valuation()` 成功分支调用落库；**落库失败任务标红**（历史少一天无法补救），但已抓到的新快照仍写盘，不让展示回退；`job_runs` 详情含「历史已记 / 历史落库失败」 |

**验证**：56 项 unittest 通过（新增 9 项，含跨年、覆盖、众数日期、失败路径）；临时数据目录跑真实蛋卷源，63 指数落 `2026-12-22.json`。

**回滚**：`git -C /opt/gold-desk/app checkout <上一提交>`（或恢复 app.prev）；历史目录 `/var/lib/gold-desk/valuation/` 保留无害，如需彻底撤销 `sudo rm -rf /var/lib/gold-desk/valuation`。

**首尔部署结果（2026-12-23）**：app 拷贝式替换到 `86fbd54`（app 不是 git 仓库；旧版保留为 `app.prev`），web 服务重启后 active（31MiB），手动触发估值刷新退出码 0，`/var/lib/gold-desk/valuation/2026-12-22.json` 生成，job_runs 记「历史已记」，两个定时器 active。

**回滚更正**：`app` 不是 git 仓库，代码回滚用目录替换而非 `git checkout`：`sudo rm -rf app && sudo mv app.prev app && sudo systemctl restart gold-desk`；`/var/lib/gold-desk/valuation/` 保留无害，如需彻底撤销 `sudo rm -rf /var/lib/gold-desk/valuation`。
