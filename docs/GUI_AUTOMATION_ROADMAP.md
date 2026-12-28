# pycore GUI 自动化回归框架演进规划

## 目标

为 Zig Ink、Zig Desk 以及后续 Windows 原生应用提供稳定、可诊断、可复用的实窗回归基础设施。业务测试只描述用户场景；pycore 负责进程、窗口、UIA、原生对话框、焦点、超时、截图和清理。

## 当前基线

- GUI 能力位于 `pycore.gui`，通过 `pycore[gui]` 可选安装。
- `GuiSession` 只管理测试启动的自有进程和主窗口。
- `WindowDriver` 已提供有界 UIA 树、唯一选择器、语义点击、截图、原生文件对话框和 `scroll_into_view`。
- Zig Ink/Zig Desk 的测试仍有重复的等待、打开文件、模式切换和证据处理代码。
- 当前实窗失败中，至少有一类是业务状态尚未稳定就立即查找控件；这不应由每个下游测试自行实现轮询。

## 设计原则

1. **业务与平台分离**：pycore 不知道 Markdown、编辑器或菜单顺序；应用测试适配层拥有业务动作。
2. **所有等待有界**：没有无限轮询；超时使用稳定错误类型和步骤名。
3. **唯一匹配，不猜顺序**：UIA 选择器必须得到唯一可见、可用控件；歧义直接失败。
4. **窗口所有权不变**：所有控件必须属于当前会话 PID 和主窗口；不能附着或清理用户已有进程。
5. **失败证据完整**：保留原始业务异常，同时记录最近步骤、窗口快照、UIA 快照和截图；清理失败不得覆盖原始失败。
6. **IME 与真实输入分开**：ASCII/剪贴板注入只用于确定性场景，真实 IME 另做实窗验收。

## 分阶段计划

### P1：稳定等待与滚动（本次实施）

新增 `WindowDriver.wait_for_uia_control(selector, timeout=..., poll_interval=...)`：

- 重复使用现有唯一 UIA 选择语义。
- 只在控件暂时不存在、不可见或不可用时重试。
- 超时抛出 `InteractionTimeoutError`，包含稳定 `step`，不重发点击或输入。
- `scroll_into_view` 保持显式动作；调用方可先等待，再滚动，再查找/点击。
- 默认超时短且有界，调用方可以为慢速原生对话框传入更长预算。

验收：协议实现、Windows GUI 合同测试、超时不忙等；现有 `find_uia_control` 和 `click_uia` 行为不变。

### P2：项目适配层

在 Zig Ink/Zig Desk 的各自 `tests/gui/support/` 中封装：

- `open_file`、`save`、`switch_mode`、`choose_encoding`、`choose_line_ending`。
- 统一控件选择器和业务等待。
- 测试文件只保留场景断言和文件字节断言。

pycore 不接收应用对象、业务文案表或 Markdown 规则。

### P3：证据和诊断

增加可选的失败快照策略：

- 最近 N 个交互步骤（脱敏字段）。
- 主窗口 `WindowSnapshot` 与有界 UIA 树。
- 失败时自动截图，成功时只保留显式证据。
- 统一报告中的稳定错误码、trace/session ID 和清理结果。

不得记录正文、凭据、完整路径或原始异常文本。

### P4：窗口与输入可靠性

- 多窗口会话的显式窗口句柄切换。
- 焦点断言与焦点恢复。
- DPI 缩放下的客户区坐标一致性。
- IME composing/candidate 状态探针。
- 原生文件对话框统一 8 秒预算和 ID/UIA 回退策略。

## 不做的事

- 不把 pycore 变成 Zig Ink 的业务库。
- 不在 pycore 中实现 Playwright、Markdown、编辑器快捷键或菜单编排。
- 不用“忽略测试失败”替代业务断言。
- 不通过提高全局超时掩盖应用状态同步问题。

## 验收指标

- P1 API 在 `WindowDriver` 协议、Win32 实现和合同测试中一致。
- 任何等待都有明确上限，并在超时后释放自有进程。
- Zig Ink/Zig Desk 场景可以用语义等待替代重复 `time.sleep` 轮询。
- `uv run --locked --extra dev pytest` 和 `ruff check src tests` 通过。
- Windows Python 3.13 GUI 合同测试通过；真实应用回归结果按项目单独记录，不把离屏测试当作实窗证明。

## 当前实施边界

本次先落地 P1 的 `wait_for_uia_control` 和对应合同测试。P2 需要分别理解 Ink/Desk 的业务状态和控件生命周期，另一个实施阶段再做，避免把产品语义错误地下沉到 pycore。
