> **中文** · [English](0003-log-discovery-driver.en.md)

# ADR 0003 —— 日志发现由运行中的游戏进程驱动

- 状态：已接受
- 日期：2026-12-10
- 决策者：实现

## 背景

最初的发现实现使用 Windows 注册表（`InstallLocation`）、已知的 Steam 库和 Program Files
路径。在开发机上，炉石传说通过 Battle.net 安装在 `F:\Battle.net\Hearthstone`，而注册表中
没有暴雪键，因此所有候选都是 `exists=False`，采集代理无法找到 `Power.log`。

现代炉石传说还会为每次启动写入一个文件夹
（`Logs\Hearthstone_YYYY_MM_DD_HH_MM_SS\Power.log`），而不是 `Logs\Power.log`。

## 决策

1. 通过 `psutil`（`exe`）向运行中的进程询问其可执行文件路径，并以 0.99 的置信度加入
   `<exe_dir>\Logs`，以 0.90 的置信度加入 `<exe_dir>\Hearthstone\Logs`。这不受安装器或
   驱动器影响。
2. 保留注册表/Steam/Program Files 和浅层磁盘扫描，作为置信度较低（0.55）的回退方案。
3. 如果候选目录下没有直接的 `Power.log`，则检查其子文件夹，并优先选择 `Power.log` 的
   mtime 最新的那个。
4. 当游戏进程从不存在变为出现时，使缓存的选择失效，以便接收新的时间戳文件夹。
5. 手动覆盖始终优先，并按绝对且存在的目录进行校验。

## 影响

- 任何驱动器上的 Battle.net 安装都无需配置即可找到。
- 发现过程会执行进程枚举和浅层磁盘扫描；两者开销小且有界。它不会递归遍历磁盘。
- 选中的是子文件夹，也就是“Use path”界面所显示的内容。
- 如果游戏未运行且未设置手动路径，发现过程可能合理地返回空；采集代理会报告
  `NOT_CONFIGURED`，而不是猜测。
