# Windows GUI 实窗测试

## 安装与迁移

在 **Windows CPython 3.13–3.15** 的应用测试项目中安装，不需要更改应用的 Zig/C 构建。需要已解锁、可交互的 Windows 桌面；使用同一个桌面的场景串行执行，不并发争抢焦点。`pycore` 默认安装不加载或安装 GUI 平台依赖。项目自己声明 pytest，只有通过 pytest 运行时才需要它。

```powershell
uv add --dev "pycore[gui] @ git+https://github.com/ouraihub/pycore.git@<commit-sha>" pytest
uv sync --locked
```

将 `<commit-sha>` 替换为验收过的完整 Git 提交 SHA，并提交自己的 `uv.lock`。旧 `aether-windows-gui-tests` 改为 `pycore[gui]`，导入从 `gui_testkit` 改为 `pycore.gui`，pytest 插件改为 `pycore.gui.testing.pytest_plugin`；CLI 命令仍是 `gui-test`。

## pytest 接入

在测试项目的 `conftest.py` 注册：

```python
pytest_plugins = ["pycore.gui.testing.pytest_plugin"]
```

产品负责准备 EXE、临时文件、配置目录、窗口标识和业务动作：

```python
from pycore.gui import GenericFrontend, SubprocessLauncher, WindowSpec


def test_document_workflow(gui_session_factory, executable, tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    frontend = GenericFrontend("example", WindowSpec(title="Verified title"))
    launcher = SubprocessLauncher(env_overrides={"LOCALAPPDATA": str(profile)})
    with gui_session_factory(
        executable,
        frontend,
        evidence_dir=tmp_path / "evidence",
        client_size=(1000, 700),
        process_launcher=launcher,
    ) as session:
        open_edit_save_and_assert(session, tmp_path)
```

`open_edit_save_and_assert` 由产品实现，必须断言实际业务结果；截图只证明可见状态。窗口标题、类名及控件选择器从真实应用取得。启动器仅覆盖子进程环境，不修改调用者；应用若在 EXE 旁写设置，另准备隔离的 EXE 目录。

```mermaid
sequenceDiagram
    participant Test as 下游 pytest 场景
    participant Factory as GuiSessionFactory
    participant Session as GuiSession
    participant Driver as Win32WindowDriver
    Test->>Factory: 传入 EXE、窗口标识和证据目录
    Factory->>Session: 启动自有进程，绑定唯一 PID 窗口
    Session-->>Factory: 返回已绑定的窗口驱动
    Factory->>Driver: 调整客户区或聚焦，采集基线
    Factory-->>Test: 交给场景使用
    Test->>Driver: 等待控件、真实点击
    Test->>Test: 断言业务结果
    Test->>Factory: 退出 with，传递场景异常（若有）
    Factory->>Session: 退出会话
    Session->>Session: 清理自有进程
```

初始化失败也会清理自有进程；清理失败不替换原始异常。不要附加到用户已启动的实例或按进程名清理。`type_ascii()` 绕过当前 IME，`type_text()` 通过剪贴板粘贴，均不能替代真实输入法验收。

原生 Windows 文件对话框先按系统控件 ID（`IDOK`、`IDCANCEL`、`edt1`）定位；现代 Shell 对话框若 Win32 子控件树未暴露文件名输入框，则通过 UI Automation 的 `FileNameControlHost` AutomationId 查找内部 Edit，并把得到的 HWND 交回 PID 校验和有界 Win32 消息路径。最后才接受唯一可见且启用的 Edit/ComboBox；多个候选会报告歧义，不猜顺序或显示语言。`window.controls()` 返回 Win32 控件；`window.uia_controls(max_depth, max_nodes)` 返回有界 UIA 树快照（parent index、AutomationId、ControlType、Name、状态、屏幕矩形）；`window.find_uia_control(UIASelector(...))` 要求唯一语义匹配；`window.wait_for_uia_control(selector, timeout=..., poll_interval=...)` 提供有界语义等待，不重复输入或点击；`window.click_uia(selector)` 按匹配控件区域中心点击，并沿用 DPI/窗口归属保护。应用菜单遍历顺序和验收动作由消费项目的场景编排，不放入 pycore。

原生文件对话框的填写、确认/取消和关闭等待共用 8 秒预算，超时抛出 `InteractionTimeoutError`（`GUI_INTERACTION_TIMEOUT`）。超时后不自动重发可能已被目标接收的消息；会话仍负责回收自有进程。

在 pycore 仓库验收框架：`uv sync --locked --extra dev --extra gui --python 3.13`，再执行 `uv run --locked --extra dev --extra gui pytest -k test_gui tests`。GUI 合同测试只在平台或 Python 版本不支持时跳过；Windows Python 3.13–3.15 中依赖缺失或导入损坏均为收集错误。

## CLI 与证据

```powershell
uv run gui-test --exe path/to/app.exe --app-name example --window-title "Verified title" --scenario baseline --evidence build/gui-evidence
```

可用 `--window-class` 收窄匹配，或用 `--window-title-contains` 替代精确标题；`--arg` 可重复传入产品参数。退出码：`0` 通过、`1` 业务断言失败、`2` 配置错误、`3` 自动化失败、`4` 清理失败。

pytest 工厂写 `run.jsonl`、截图及几何 sidecar；CLI 额外写 `report.json`。窗口已绑定的会话发生异常时，会在清理前尝试保存两份独立证据：

- `failure.png` 和 `failure.png.json`：截图及窗口几何；失败时记录 `failure_screenshot_unavailable`。
- `failure-uia.json`：最多 256 个控件，只记录节点关系、控件类型、可见和启用状态及屏幕坐标，不记录控件名称、自动化 ID 或输入值；失败时记录 `failure_uia_unavailable`。

证据采集失败不替换原始错误，也不跳过清理。用 Trace ID 关联 JSONL 中的窗口 PID/HWND、操作步骤与结果。截图及几何 sidecar 仍可能包含窗口标题和画面，必须使用临时测试数据并将证据目录视为非公开产物。CLI 报告使用稳定错误分类，不输出原始异常正文。
