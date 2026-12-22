# B1 首尔试跑：变更清单与回滚方案（草案，未执行）

状态：**草案，未在任何服务器上执行，单元文件未经测试。** 需要 LO 批准清单后才能动手。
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
| 1 | 安装 `python3.12-venv`（apt） | 预检确认缺 `ensurepip`，必须装。唯一的系统级包改动。若不批准，改用 `uv` 等用户态方案 |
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
