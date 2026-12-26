---
name: itech-power
description: 当需要通过 SCPI 控制 ITECH 可编程直流电源（USB-CDC 串口）做输出开关、读实测电压电流、周期掉电/上电测试或排查 SCPI 错误时使用。含 IT-N6300/IT-N6323A 三通道型号必须带通道列表、终止符必须 CRLF、远程/本地模式等实测要点。
---

# ITECH 电源控制与掉电测试

通过 USB-CDC 虚拟串口发 SCPI 命令，控制 ITECH 可编程直流电源：开关输出、读电压电流、做周期性掉电/上电测试、排查通信/面板锁死问题。

## 适用场景

- 需要**开关电源输出**（模拟设备断电/上电），做掉电保存、掉电恢复类测试。
- 需要读电源**实测电压/电流**，确认设备是否真的在工作。
- 需要**周期性地断电/上电**，观察设备重启行为。
- 写命令失败/报错，需要区分是语法、模式（本地/远程）还是硬件故障。

## 必要输入与依赖

- 串口：USB-CDC 虚拟串口（Windows 下如 `COM22`；`pyvisa` 里是 `ASRL22::INSTR`），波特率任意、8N1。
- 电源型号：**命令语法差异很大，先 `*IDN?` 确认**：
  - `IT-N6300` 系列（如 `IT-N6323A`，**三通道**）：`OUTP ON` 不带通道会被拒，必须写 `OUTP ON,(@1)`。
  - `IT6300` / `IT6300B`（单/双通道）：`OUTP ON` 可用；换型号后每条新语法都要用 `SYST:ERR?` 回读确认。
- 依赖：

```bash
pip install pyserial          # 首选（scripts/power.py 走 pyserial）
# pyvisa 可选；本机未装，scripts/power.py 只用 pyserial
```

---

## ⚠ 第一坑：终止符必须是 `\r\n`

这是本技能最重要的一条：

| 终止符 | 查询（`*IDN?`） | **写命令（`OUTP ON,(@1)`）** |
|---|---|---|
| `\n` | ✅ 能读 | ❌ `-200 Execution error` / `170 Invalid command` |
| **`\r\n`** | ✅ | ✅ `ERR=0,"No error"` |
| `\r` | ✅ | ✅ |

**症状**：查询一切正常，但所有写命令都失败，错误码在 `-200` / `170` / `140` 之间跳。

## ⚠ 第二坑：三通道型号必须带 `(@chanlist)`

**官方文档 `IT-N6300 Programming Guide-CN.pdf`（第 4 章 `OUTPut` 子系统）原文：**

```
OUTPut[:STATe][:ALL] <bool>[,(@chanlist)]
示例：OUTP ON,(@1)
查询：OUTPut[:STATe][:ALL]? [(@chanlist)]
```

**正确写法（IT-N6323A 实测）：**

| 操作 | 命令 |
|---|---|
| 开通道 1 | `OUTP ON,(@1)` |
| 关通道 1 | `OUTP OFF,(@1)` |
| 同时开 1+2 | `OUTP ON,(@1,2)` |
| 查通道 1 | `OUTP:STAT? (@1)` |
| 清保护 | `OUTP:PROT:CLE` |
| 设电压 / 限流 | `VOLT 24,(@1)` / `CURR 3.0,(@1)` |
| 读设定值 | `VOLT? (@1)` / `CURR? (@1)` |
| 读实测值 | `MEAS:VOLT? (@1)` / `MEAS:CURR? (@1)` |

**`(@1)` 缺不得的实测后果：**
- `OUTP:STAT:ALL?` 不带参数 → `150,"Wrong number of parameter"`（之前文档写错，已勘误）。
- `MEAS:VOLT?` 不带通道 → 返回 **0**（读不到通道 1 的真实值）。
- `OUTP ON` 不带通道 → 语法不完整，被拒或只作用于"当前通道"。

## ⚠ 第三坑：`SYST:ERR?` 报 `-200` / `30,"Module Init set Module Calibration error"` 时的判定

`SYST:ERR?` 返回 `30,"Module Init set Module Calibration error"` 或 `OUTP ON,(@1)` 报 `-200,"Execution error"` **不能一概判为硬件故障**：

| 场景 | 判据 | 处理 |
|---|---|---|
| **上电自检历史记录** | `*CLS` 后 `SYST:ERR?` 返回 `0,"No error"`，且**能正常开输出** | 无需处理 |
| **本地模式挡路**（最容易误判） | `*CLS` 后仍 `-200`、`OUTP ON,(@n)` 打不开 —— **但 `SYST:REM?` 返回 0** | **不是故障**：本地模式下 SCPI 写命令被忽略。先发 `SYST:REM` 再开，立刻就好 |
| **真故障**（校准/硬件） | `SYST:REM?` **已是 1**，`*CLS` 后仍报 `-200`，且 `OUTP ON,(@n)` 打不开（面板按钮同样打不开） | 电源需断电重启或返修，软件无解 |

同一台 IT-N6323A、同一句 `OUTP ON,(@1)` 的实测对照：

```
本地模式 (SYST:REM?=0)：STAT=0 、SYST:ERR? = -200,"Execution error"
远程模式 (SYST:REM?=1)：STAT=1 、MEAS=23.999V、SYST:ERR? = 0,"No error"
```

**⇒ 判故障前必须先确认 `SYST:REM?` = 1。** 否则会把好电源送去返修。

## ⚠ 第四坑：用完电源必须退出远程模式（发 `SYST:LOC`）

`SYST:REM` 是由上位机独占的，**断电重启电源都不会解除**。若脚本异常退出没发 `SYST:LOC`：

- 现象：**面板按钮"能关不能开"**，同时所有 `OUTP ON` 报 `-200`。
- 恢复：串口发 `SYST:LOC`（`python scripts/power.py --unlock`）。
- 规范：**能不发 `SYST:REM` 就不发**；非要发，就在 `finally` 里无条件补 `SYST:LOC`（正常/异常/Ctrl+C 三条路径都要覆盖）；收尾回读 `SYST:REM?` 应为 0。

`scripts/power.py` 已内置：`--on` / `--off` / `--cycle` 写操作前自动 `SYST:REM`，主流程 `finally` 无条件 `SYST:LOC`。显式 `--remote` 是例外，它会保持远程模式供独占控制；`--query` 不会自动进入远程模式，但退出时仍会发 `SYST:LOC`，因此可能把已有的远程会话归还为本地。

## ⚠ 错误码速查

| 错误码 | 含义 | 该做什么 |
|---|---|---|
| `170,"Invalid command"` | 语法/命令名不认识 | 查命令树，通常是少了 `(@n)` 或拼错 |
| `-200,"Execution error"` | 语法对但执行不了 | 查硬件状态：**先看 `SYST:REM?`** → 保护未清 / 电压设 0 / 校准故障 |
| `150,"Wrong number of parameter"` | 参数个数不对 | 例如 `OUTP:STAT:ALL?` 忘了 `(@1)` |
| `140,"Character data error"` | 参数格式错 | 检查数值/布尔写法 |
| `30,"Module Init set Module Calibration error"` | 上电自检记录或校准故障 | 按第三坑三分法判定 |

**排查顺序：**

```
*CLS                    # 清错误队列
SYST:REM?               # 0 = 本地模式（写命令会被忽略）→ 发 SYST:REM
OUTP:PROT:CLE           # 清保护
VOLT 24,(@1)            # 先设电压（有些机型电压 0 时拒绝开输出）
OUTP ON,(@1)
OUTP:STAT? (@1)         # 期望 1
SYST:ERR?               # 期望 0,"No error"
SYST:LOC                # 结束前归还面板
```

## 执行步骤

1. **探测串口**（只读，不动输出）：
   ```bash
   python scripts/power.py --detect
   ```
2. **读状态**（只查询设定/量测；三通道自动带 `(@1)`；退出时会发 `SYST:LOC`）：
   ```bash
   python scripts/power.py --port COM22 --status
   ```
3. **开关输出**（改状态前会先确认电压在 5~30V）：
   ```bash
   python scripts/power.py --port COM22 --on
   python scripts/power.py --port COM22 --off
   ```
4. **周期开关（掉电测试）**（结束后自动恢复 ON）：
   ```bash
   python scripts/power.py --port COM22 --cycle --on-sec 6 --off-sec 4 -n 3
   ```
5. **退出/进入远程模式**：
   ```bash
   python scripts/power.py --port COM22 --unlock    # SYST:LOC，恢复面板按键
   python scripts/power.py --port COM22 --remote    # SYST:REM，独占控制
   python scripts/power.py --port COM22 --query "MEAS:VOLT? (@1)"
   ```

> 脚本 `--port` 默认 `COM22`（作者机器的 USB-CDC 口）；换机器请先 `--detect` 再显式 `--port`。

## 脚本内置安全约束

- **绝不修改 `VOLT` / `CURR` 设定**（脚本不提供设压设流接口），避免误设高压烧设备。
- 写操作前读 `VOLT?`，不在 5~30V 安全窗口就拒绝执行。
- `--cycle` 正常结束/异常/Ctrl+C 都会在 `finally` 恢复 `OUTP ON,(@1)`；单次 `--off` 保持 OFF。
- 常规分支的 `finally` 无条件发 `SYST:LOC`，把面板交还给人；只有显式 `--remote` 会保持远程模式。

## 常见故障对照

| 现象 | 原因 | 处理 |
|---|---|---|
| 所有写命令失败、查询正常 | 终止符少了 `\r` | 用 `\r\n` |
| `OUTP ON` 报 `170`，`OUTP ON,(@1)` 正常 | 三通道机型少了通道列表 | 带 `(@n)` |
| `OUTP:STAT:ALL?` 报 `150` | 缺参数 | 用 `OUTP:STAT? (@1)` |
| `OUTP ON,(@1)` 报 `-200`、`OUTP:STAT?` 仍 0 | **先查 `SYST:REM?`**；是 1 再查保护/电压设定/校准 | `SYST:REM` + `VOLT 24,(@1)` + `OUTP:PROT:CLE` |
| `-200` 且面板按钮也打不开 | 电源硬件/校准故障 | 拔电源线 30s 重启；仍报 `30` 则需返修 |
| 面板按钮失效（能关不能开） | 远程模式未退出 | 发 `SYST:LOC`，查 `SYST:REM?` 应为 0 |
| `OUTP:STAT? (@1)` 返回 1 但 `MEAS:VOLT? (@1)` 是 0 | 输出已开但负载开路 / 保护 | 检查接线 |
| `MEAS:CURR? (@1)` 一直是 0 | 负载没接 / 只接了万用表（10MΩ） | 正常 |
| 串口打不开 | 端口被其他软件占用 | 关闭厂商上位机/串口助手 |

## 参考文档

- [references/scpi.md](references/scpi.md)：ITECH IT6300 / IT-N6300 系列 SCPI 命令速查与实测踩坑记录。
- ITECH 官方《IT-N6300 Programming Guide》第 4 章（`OUTPut` 子系统）等原始手册。
