# ITECH Power Control Skill

[![CI](https://github.com/Kayden-Lee-2025/itech-power-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/Kayden-Lee-2025/itech-power-skill/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-2ea44f.svg)](https://agentskills.io/)

Agent skill for controlling ITECH programmable DC power supplies over SCPI (USB-CDC serial): switch output on/off, read setpoints and measurements, run power-cycling (power-loss) tests, and diagnose SCPI / panel-lock issues.

一个用于控制 ITECH 可编程直流电源的 Agent Skill：通过 USB-CDC 虚拟串口发 SCPI 命令，开关输出、读实测电压/电流、做周期掉电/上电测试，并排查 SCPI 报错与面板锁死问题。

![Demo: real IT-N6323A status output with serial redacted](assets/demo.png)

*终端示意截图：数据来自真实 IT-N6323A 的实测输出（2026-12-26，序列号已脱敏）。只展示 `--status`；脚本不会修改 `VOLT` / `CURR` 设定。*

> 非官方社区项目，与 ITECH 无隶属或背书关系。ITECH 及产品型号是其各自权利人的商标或型号名称。

## Features / 特性

- `SKILL.md`：可直接被支持 Agent Skills（`SKILL.md` + YAML frontmatter）的 Agent 加载。
- `scripts/power.py`：最小可用的控制脚本——只开关输出，**绝不修改 `VOLT` / `CURR` 设定**；带电压安全窗口检查；常规操作退出时用 `finally` 发 `SYST:LOC` 归还面板（显式 `--remote` 除外）。
- `references/scpi.md`：ITECH IT6300 / IT-N6300 系列 SCPI 速查与实测踩坑记录。
- 实测要点：终止符必须 `\r\n`；三通道型号（IT-N6300 系列，如 IT-N6323A）输出/量测命令必须带通道列表 `(@1)`；本地模式下写命令会被忽略并报 `-200`，判故障前先看 `SYST:REM?`。

## Install / 安装

把本仓库的内容放到你的 Agent 的 skills 根目录下，并将技能目录命名为 `itech-power`（必须与 `SKILL.md` 的 `name` 一致）：

| Agent / 框架 | 安装位置 |
|---|---|
| DeepSeek Harness（DSH） | `$DSH_HOME/skills/itech-power/`（未设置 `DSH_HOME` 时通常为 `~/.dsh/skills/itech-power/`） |
| CodeBuddy | `~/.codebuddy/skills/itech-power/` |
| Codex | `~/.codex/skills/itech-power/` |
| Claude Code | `~/.claude/skills/itech-power/` |
| 其它支持 `SKILL.md` 的 Agent/框架 | 放到其 skills 目录，或将该目录加入技能搜索路径 |

`agents/openai.yaml` 是可选的 OpenAI/Codex 风格界面元数据，不影响脚本运行。DSH 会自动发现新增的本地技能；如果当前会话的目录尚未更新，开始新会话或重新载入技能即可。

也可以用 Agent Skills CLI 一键安装：

```bash
npx skills add Kayden-Lee-2025/itech-power-skill -g -y
```

依赖：

```bash
pip install pyserial
```

## Quick start / 快速开始

```bash
# 1) 探测串口（只读，不动输出）
python scripts/power.py --detect

# 2) 读状态（查询后会发 SYST:LOC 归还本地模式）
python scripts/power.py --port COM22 --status

# 3) 开关输出（先确认电压在 5~30V 安全窗口）
python scripts/power.py --port COM22 --on
python scripts/power.py --port COM22 --off

# 4) 周期掉电测试（结束后自动恢复 ON，并归还面板 SYST:LOC）
python scripts/power.py --port COM22 --cycle --on-sec 6 --off-sec 4 -n 3

# 5) 面板按键失效（能关不能开）时恢复
python scripts/power.py --port COM22 --unlock

# 6) 任意查询
python scripts/power.py --port COM22 --query "MEAS:VOLT? (@1)"
```

> `--port` 默认值 `COM22` 是作者机器上的 USB-CDC 串口号；换机器请先 `--detect` 再显式传 `--port`。

> `--status` 和 `--query` 不会自动进入远程模式，但退出时仍会发送 `SYST:LOC`；如果电源正被其它上位机以远程模式独占，请不要用它做“纯观察”，以免归还本地模式。需要持续独占时使用 `--remote`，结束时再用 `--unlock` 归还面板。

## English quick start

Requirements: Python 3.10+ and `pip install pyserial`. Use a USB-CDC serial port (for example `COM22` on Windows or `/dev/ttyACM0` on Linux); the default `COM22` is the author's port, so run `--detect` first on a new machine.

```bash
python scripts/power.py --detect
python scripts/power.py --port COM22 --status
python scripts/power.py --port COM22 --off
python scripts/power.py --port COM22 --on
python scripts/power.py --port COM22 --cycle --on-sec 6 --off-sec 4 -n 3
```

The script only switches channel 1; it never changes `VOLT`/`CURR` setpoints. It verifies the setpoint is inside the 5–30 V safety window before writing, restores output `ON` after `--cycle`, and returns the front panel with `SYST:LOC` on exit. See [SKILL.md](SKILL.md) for the full safety rules and troubleshooting table.

## Tested hardware / 已验证硬件

- ITECH `IT-N6323A`（三通道），固件 `1.01.1501-1.01.1301`，USB-CDC 虚拟串口，2026-11 至 2026-12 实测。
- 其它型号（`IT6300` / `IT6300B` 单/双通道等）语法可能有差异：先 `*IDN?` 确认型号，用 `SYST:ERR?` 回读验证每条命令。

> 当前版本只包含既有实测结论与脚本，不表示所有 ITECH 型号都已验证。没有连接真实电源时只能做静态检查，首次使用请在明确安全的负载与限流条件下复核。

## Safety / 安全注意

- 脚本不提供设压/设流接口，不会改电源的 `VOLT`/`CURR` 设定。
- 写操作前读取 `VOLT?`，超出 5~30V 拒绝执行。
- 除显式 `--remote` 外，常规分支退出时都会发 `SYST:LOC`；远程模式（`SYST:REM`）断电也不会解除，会导致面板按钮"能关不能开"，只能靠 `SYST:LOC` 恢复。
- 操作真实负载前请自行确认接线与限流值；本 skill 不替代硬件保护与急停手段。

## References / 参考

- `references/scpi.md`：命令速查、判读要点、实测踩坑表。
- ITECH 官方 [IT-N6300 系列产品页](https://www.itechate.com/en/product/dc-power-supply/IT-N6300.html) 与 [下载中心](https://www.itechate.com/en/download.html)：用户手册、编程指南等请从厂商渠道获取。
- 本仓库不随附官方 PDF；`SKILL.md` 中引用的《IT-N6300 Programming Guide》相关章节仅供查证，请以厂商发布的原版文档为准。

## Contributing / 参与完善

欢迎补充：

- 其它 ITECH 型号（IT6300/IT6300B、IT-N6300 单/双通道、USB-TMC/LAN/GPIB 后端）的实测命令表；
- `scripts/power.py` 的跨平台串口自动探测（Windows/Linux/macOS）、`--port auto`、通道参数 `--chan`；
- 英文文档与更多测试模板（掉电保存、反复重启、上下电时序扫描等）。

提交 PR 时请使用[贡献模板](.github/pull_request_template.md)，附上机型、固件版本（`*IDN?` 返回）、执行的命令与 `SYST:ERR?` 实际返回。涉及命令或脚本行为的改动必须在真实硬件上复核后再合并；纯文档改动可注明无需硬件验证。

CI 会在每次 push / PR 时运行离线模拟串口测试，见 [Actions](https://github.com/Kayden-Lee-2025/itech-power-skill/actions)；变更记录见 [CHANGELOG.md](CHANGELOG.md) 与 [Releases](https://github.com/Kayden-Lee-2025/itech-power-skill/releases)。

## License / 许可

本项目采用 [MIT License](LICENSE)。Copyright (c) 2026 Kayden Li。本 skill 由 Kayden Li 基于 ITECH 官方公开文档与实测记录、使用 AI 辅助编写；不含官方手册原文或 PDF，详见 [PROVENANCE.md](PROVENANCE.md)。
