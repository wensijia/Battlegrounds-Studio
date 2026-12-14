> **中文** · [English](AGENTS.en.md)

# AGENTS.md

## 项目目标

构建 Battlegrounds Studio：一个面向 Windows 的本地桌面应用，自动录制《炉石传说：酒馆战棋》
对局、分析游戏事件、生成完整对局视频与短视频，并在发布前把成品视频提交人工审核。

## 强制规则

1. 实现功能前先阅读 docs/。
2. 不得修改炉石传说二进制文件、注入代码、挂钩游戏进程、读取进程内存或自动化游戏操作。
3. 仅使用被动日志读取和屏幕捕获。
4. 没有显式的人工审批记录，绝不允许发布。
5. 绝不明文存储凭据、Cookie 或令牌。
6. 每条业务记录都必须归属于某个档案。
7. 长时间运行的工作必须在 worker 中执行，而不是在 API 请求处理程序中。
8. 所有任务都必须持久化，尽可能幂等，并且可安全重试。
9. OBS、游戏日志、LLM、TTS、FFmpeg 和发布都必须通过适配器。
10. 当日志或视觉识别不确定时，不得臆造游戏事实。
11. 所有 AI 输出都必须通过 schema 校验。
12. 保留原始录像；生成的资源必须使用独立路径。
13. 不得静默删除用户文件。
14. 不得使用未授权的音乐或第三方素材。
15. 在官方授权和端到端测试验证之前，不得声称支持 Bilibili 上传。

## 开发流程

1. 检查仓库和现有实现。
2. 阅读相关文档并确定验收标准。
3. 编写简短的实现计划。
4. 一次实现一个垂直切片。
5. 添加单元测试和集成测试。
6. 运行格式化工具、linter、类型检查和测试。
7. 更新文档和变更日志。
8. 报告改动的文件、执行的命令、测试结果和已知缺口。

## 后端

- Python 3.12+
- FastAPI、SQLAlchemy 2、Alembic、Pydantic 2
- pytest
- 公共函数必须提供类型注解
- 适配器使用依赖注入
- 避免全局可变状态

## 前端

- Vue 3、TypeScript、Vite、Pinia
- 严格 TypeScript
- 可复用组件
- API 调用必须经过带类型的服务模块
- 必须提供加载、空、错误和成功状态

## 视频处理

- 使用带超时和退出码检查的 FFmpeg/ffprobe 子进程
- 绝不用不安全的字符串拼接构建 shell 命令
- 渲染时间线以 JSON 存储
- 在标记任务成功前验证输出

## 任务管理

- 任务状态持久化到 SQLite
- 支持重试次数、错误详情、进度和取消
- 使用唯一的幂等键
- 同一输入和输出类型不得运行重复任务

## 安全

- 默认将本地 API 绑定到 127.0.0.1
- OBS WebSocket 必须启用身份验证
- 密钥保存在操作系统凭据存储中
- 根据配置的数据根目录校验所有路径
- 绝不记录凭据

## 提交信息

- 所有 commit message 的标题和正文必须使用中文描述。
- 可保留 Conventional Commits 类型前缀（`feat`、`fix`、`docs`、`chore`、`refactor`、`test`），前缀后的描述必须是中文。
- 示例：`feat: 新增完整对局重新渲染`、`fix: 修复全静音成片响度归一化失败`。
- 禁止只写英文描述；版本号、文件路径和命令等技术标识可保留原文。

## 仓库布局

```text
apps/desktop/          Vue 3 + TypeScript 界面与 Tauri 2 外壳
services/local-api/    FastAPI API、SQLite 模型、采集代理
docs/                  产品、架构、API、安全与测试文档
scripts/               Windows 开发与诊断脚本
data/                  运行时数据（已 git 忽略）
```

## 版本管理

- 每个用户可见的功能模块（例如分析、诊断、发布）递增次版本号，修复则递增修订版本号。
- 保持以下文件同步：根目录 `package.json`、`apps/desktop/package.json`、
  `apps/desktop/src-tauri/tauri.conf.json`、`apps/desktop/src-tauri/Cargo.toml`、
  `services/local-api/pyproject.toml`、`services/local-api/app/__init__.py`、
  `services/local-api/app/core/config.py`，以及 UI 页脚版本字符串。
- 提交前为 `CHANGELOG.md` 添加新版本的章节。

## 命令

```powershell
# 一次性初始化
.\scripts\setup.ps1

# 启动 API (http://127.0.0.1:8787) 与 Vite 界面 (http://127.0.0.1:1420)
.\scripts\dev-start.ps1
.\scripts\dev-stop.ps1

# 验证
.\.venv\Scripts\python -m pytest services\local-api\tests -q
pnpm --dir apps\desktop test
pnpm --dir apps\desktop build
```

## 完成报告

每次任务都要报告：
- 摘要
- 改动的文件
- 数据库/API 变更
- 运行的测试及结果
- 手动验证步骤
- 已知限制
- 建议的下一步任务
