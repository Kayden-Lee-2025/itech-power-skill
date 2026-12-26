#!/usr/bin/env python3
"""ITECH 可编程直流电源的极简控制工具（SCPI over USB-CDC 串口）。

设计原则：**只开关输出，绝不改电压/电流设定**，避免误设高压烧设备。

用法：
    python power.py --detect                 # 探测可用串口（只读）
    python power.py --status                 # 读状态（只读）
    python power.py --on                     # 打开输出
    python power.py --off                    # 关闭输出
    python power.py --cycle -n 3             # 周期开关（默认 ON 6s / OFF 4s）
    python power.py --cycle --on-sec 10 --off-sec 5 -n 5
    python power.py --query "MEAS:VOLT?"     # 发单条查询
    python power.py --port COM3 --status     # 指定串口

安全：
    · 启动前读 `VOLT?`，不在 V_MIN~V_MAX 就拒绝执行
    · 任何退出路径（正常/异常/Ctrl+C）都会在 finally 里恢复 `OUTP ON`
"""
import argparse
import re
import sys
import time

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    print('需要 pyserial:  pip install pyserial')
    raise

DEFAULT_PORT = 'COM22'
BAUD = 115200          # CDC 虚拟串口不校验波特率，随便填
TERM = b'\r\n'         # ⚠ 必须是 CRLF，用 \n 会让所有写命令失败
V_MIN, V_MAX = 5.0, 30.0


def log(msg):
    print('[%s] %s' % (time.strftime('%H:%M:%S'), msg), flush=True)


class PSU:
    def __init__(self, port, timeout=1.5):
        self.s = serial.Serial(port, BAUD, bytesize=8, parity='N',
                               stopbits=1, timeout=timeout)
        time.sleep(0.2)
        self.s.reset_input_buffer()

    def write(self, cmd, wait=0.25):
        self.s.write(cmd.encode('ascii') + TERM)
        time.sleep(wait)

    def query(self, cmd, wait=0.25):
        self.write(cmd, wait)
        return self.s.readline().decode('ascii', 'replace').strip()

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass


def detect():
    """列出串口，并试 `*IDN?` 找出 ITECH 电源。"""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        print('未发现任何串口')
        return 1

    print('发现 %d 个串口：' % len(ports))
    found = []
    for p in ports:
        print('  %-8s %s' % (p.device, p.description))
    print()
    print('逐个试 *IDN? ...')
    for p in ports:
        try:
            psu = PSU(p.device, timeout=1.0)
            idn = psu.query('*IDN?')
            psu.close()
            if idn and not idn.startswith('0') and len(idn) > 4:
                print('  %-8s -> %s' % (p.device, idn))
                if 'ITECH' in idn.upper():
                    found.append(p.device)
            else:
                print('  %-8s -> 无响应/非仪器' % p.device)
        except Exception as e:
            print('  %-8s -> 打不开 (%s)' % (p.device, str(e)[:40]))

    print()
    if found:
        print('ITECH 电源: %s' % ', '.join(found))
        return 0
    print('未找到 ITECH 电源')
    return 1


def status(psu):
    idn = psu.query('*IDN?')
    # ⚠ 三通道机型（IT-N6323A）：查询也要带 `(@1)`。
    #   `OUTP:STAT:ALL?` 不带参数会报 **150 "Wrong number of parameter"**（2026-11-13 实测），
    #   而 `MEAS:VOLT?` 不带通道会返回 0（读不到通道 1 的真实值）。
    volt = psu.query('VOLT? (@1)')
    curr = psu.query('CURR? (@1)')
    outp = psu.query('OUTP:STAT? (@1)')
    meas_v = psu.query('MEAS:VOLT? (@1)')
    meas_a = psu.query('MEAS:CURR? (@1)')
    err = psu.query('SYST:ERR?')

    print('=' * 62)
    print('  %s' % idn)
    print('  设定   : %s V / %s A' % (volt, curr))
    print('  输出   : %s' % ('ON' if outp.strip() == '1' else 'OFF'))
    print('  实测   : %s V / %s A' % (meas_v, meas_a))
    print('  错误   : %s' % err)
    print('=' * 62)

    # 判读
    try:
        if outp.strip() == '1' and float(meas_v) < 1.0:
            print('  ⚠ 输出已使能但实测 0V —— 检查保护/接线')
        elif outp.strip() == '1' and float(meas_a) < 0.01:
            print('  提示：电压正常、电流 0A ⇒ 负载开路（没接设备/只接万用表）')
    except (ValueError, TypeError):
        pass
    return volt


def main():
    ap = argparse.ArgumentParser(description='ITECH 电源控制（只开关输出，不改设定）')
    ap.add_argument('--port', default=DEFAULT_PORT, help='串口，默认 %s' % DEFAULT_PORT)
    ap.add_argument('--detect', action='store_true', help='探测串口（只读）')
    ap.add_argument('--status', action='store_true', help='读状态（只读）')
    ap.add_argument('--on', action='store_true', help='打开输出')
    ap.add_argument('--off', action='store_true', help='关闭输出')
    ap.add_argument('--cycle', action='store_true', help='周期开关')
    ap.add_argument('--on-sec', type=float, default=6.0)
    ap.add_argument('--off-sec', type=float, default=4.0)
    ap.add_argument('-n', '--rounds', type=int, default=3)
    ap.add_argument('--query', default=None, help='发单条查询并打印')
    ap.add_argument('--unlock', action='store_true',
                    help='退出远程模式（SYST:LOC）恢复面板按键 —— 面板"能关不能开"时用')
    ap.add_argument('--remote', action='store_true',
                    help='进入远程模式（SYST:REM），供脚本独占控制')
    args = ap.parse_args()

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    if args.detect:
        return detect()

    try:
        psu = PSU(args.port)
    except Exception as e:
        print('✗ 打开 %s 失败: %r' % (args.port, e))
        print('  先跑  python power.py --detect  确认端口')
        return 2

    # ---- 显式模式切换：在主 try 之前直接返回 ----
    # 不能放进下面的 try/finally：finally 无条件发 `SYST:LOC`，会把刚发出的
    # `SYST:REM` 立刻覆盖掉，导致 `--remote` 变成空操作。
    if args.unlock or args.remote:
        cmd = 'SYST:LOC' if args.unlock else 'SYST:REM'
        try:
            psu.write(cmd, wait=0.3)
            print('已发出 %s' % cmd)
            # 0 = 面板已解锁（本地）；1 = 远程锁定中。个别型号不支持该查询，
            # 回读为空/报错时只提示，不视为失败 —— 面板是否恢复以按键实测为准。
            rem = psu.query('SYST:REM?')
            print('SYST:REM? -> %s  (%s)' % (rem, '面板已解锁' if rem.strip() == '0' else '请实测面板'))
            return 0
        except Exception as e:
            print('✗ %s 失败: %r' % (cmd, e))
            return 2
        finally:
            psu.close()

    restore_on_exit = False    # **只有 --cycle 才需要**：单次 --off 必须保持 OFF
    try:
        if args.status or (not args.on and not args.off and not args.cycle and not args.query):
            volt = status(psu)
            args.status = True

        if args.query:
            print(psu.query(args.query))
            return 0

        # 写操作必须先在远程模式：IT-N6323A 实测本地模式下 `OUTP ON,(@1)`
        # 被静默忽略（STAT 仍 0）且 `SYST:ERR?` 报 -200，容易误判成电源故障。
        # 本脚本退出时 finally 无条件发 `SYST:LOC`，面板一定还给人。
        if args.on or args.off:
            psu.write('SYST:REM', wait=0.3)
            volt = float(psu.query('VOLT?'))
            if not (V_MIN <= volt <= V_MAX):
                print('✗ 电压 %.2fV 不在安全窗口 %.0f~%.0fV，拒绝执行' % (volt, V_MIN, V_MAX))
                return 3
            # ⚠ 三通道机型（IT-N6323A）**必须带通道列表**，官方语法：
            #     OUTPut[:STATe][:ALL] <bool>[,(@chanlist)]   示例 OUTP ON,(@1)
            #   不带 `(@1)` 会被拒（170 Invalid command / -200 Execution error）。
            if args.on:
                psu.write('OUTP ON,(@1)', wait=0.6)
                log('OUTP ON,(@1)  -> %s' % psu.query('OUTP:STAT? (@1)'))
            else:
                psu.write('OUTP OFF,(@1)', wait=0.6)
                log('OUTP OFF,(@1) -> %s' % psu.query('OUTP:STAT? (@1)'))
            return 0

        if args.cycle:
            psu.write('SYST:REM', wait=0.3)   # 同上：写前确保远程，退出时 finally 归还面板
            volt = float(psu.query('VOLT?'))
            if not (V_MIN <= volt <= V_MAX):
                print('✗ 电压 %.2fV 不在安全窗口，拒绝执行' % volt)
                return 3
            restore_on_exit = True     # 周期开关结束后回到 ON，避免设备被留在断电状态
            for i in range(1, args.rounds + 1):
                log('[%d/%d] OUTP ON,(@1) → 保持 %.1f 秒' % (i, args.rounds, args.on_sec))
                psu.write('OUTP ON,(@1)', wait=0.4)
                time.sleep(args.on_sec)
                log('        实测 %s V / %s A'
                    % (psu.query('MEAS:VOLT? (@1)'), psu.query('MEAS:CURR? (@1)')))

                log('[%d/%d] OUTP OFF,(@1) → 保持 %.1f 秒' % (i, args.rounds, args.off_sec))
                psu.write('OUTP OFF,(@1)', wait=0.4)
                time.sleep(args.off_sec)

            log('全部轮次完成')
            return 0

        return 0

    except KeyboardInterrupt:
        log('用户中断')
        return 1
    except Exception as e:
        log('异常: %r' % e)
        return 2
    finally:
        if restore_on_exit:
            try:
                psu.write('OUTP ON,(@1)', wait=0.4)
                log('已恢复 OUTP ON,(@1)（安全收尾）')
            except Exception as e:
                print('⚠ 恢复输出失败，请手动检查: %r' % e)
        # ---- **必须退出远程模式**（2026-11-13 现场踩到，最严重的一条）------
        # 开头发过 `SYST:REM` 后，**面板按键会被完全锁住**。
        # 若异常退出没发 `SYST:LOC`，现象是：
        #     「面板按钮能关，但打不开」+ 所有 `OUTP ON` 报 `-200 Execution error`
        # 而且断电重启电源也**不会**解除（REM 状态由上位机独占）。
        # ⇒ 任何退出路径都补一条 `SYST:LOC`。
        try:
            psu.write('SYST:LOC', wait=0.25)
        except Exception:
            pass
        psu.close()


if __name__ == '__main__':
    sys.exit(main())
