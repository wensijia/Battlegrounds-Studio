> **中文** · [English](0002-explicit-mock-obs.en.md)

# ADR 0002 —— Mock OBS 必须显式启用，绝不作为静默回退

- 状态：已接受
- 日期：2026-12-10
- 决策者：实现

## 背景

开发者和评审者经常在没有 OBS Studio 的情况下运行应用。如果录制器在 OBS 不可用时静默替换为
合成画面，对局可能看起来成功，却不包含任何真实游戏内容。这会污染对局库，并使之后的所有分析
失去意义。

## 决策

OBS 行为由 `BGS_OBS__MODE` 选择：

- `auto`（默认）：尝试建立真实的 obs-websocket 连接。失败时，录像被标记为
  `UNAVAILABLE`/`FAILED`，并附带错误信息。不会创建合成文件。
- `real`：与 `auto` 相同，但从不考虑 mock。
- `mock`：显式使用 `MockObsClient`，它在“停止”后渲染一个可播放的 testsrc 片段。界面和
  `recording.source` 显示 `MOCK`。

采集代理绝不会自行更改模式。mock 录像是 `data/recordings/<session_id>/` 下的真实 MP4 文件，
因此流水线的其余部分可以测试。

## 影响

- 没有 OBS 的演示需要主动指定标志，并且会被明显标注。
- 评审者可以信任 `source=OBS`；缺少 OBS 会产生失败，而不是虚假证据。
- 界面需要 mock 徽标，设置页必须说明该模式。
- 未来的适配器（其他采集后端）必须遵循同一规则：显式选择、显式来源。
