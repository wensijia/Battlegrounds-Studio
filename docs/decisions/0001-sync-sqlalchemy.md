> **中文** · [English](0001-sync-sqlalchemy.en.md)

# ADR 0001 —— 使用短生命周期会话的同步 SQLAlchemy

- 状态：已接受
- 日期：2026-12-10
- 决策者：实现

## 背景

本地 API 在一台机器上为单个用户提供服务，使用 SQLite 数据库。采集代理作为 asyncio 任务运行，
每秒最多写入少量行。SQLAlchemy 2 同时支持同步和异步引擎；异步会为每个服务和测试引入
`aiosqlite`、异步会话管线以及 greenlet 相关的调试。

## 决策

使用同步 SQLAlchemy 2 会话，每次操作都从共享的 `sessionmaker` 创建，并设置
`expire_on_commit=False` 和 `autoflush=False`。API 的同步路由处理程序运行在 FastAPI 的
线程池中。采集代理调用相同的服务层；阻塞式数据库调用很短且相互隔离。引擎 pragma
（WAL、外键、busy timeout）在每个连接上设置。

## 影响

- 服务、测试和 Alembic 集成更简单；不会出现 greenlet 带来的意外。
- SQLite 写入是串行的；对单个本地用户足够。
- 未来任何在 asyncio 协程中长时间运行的数据库工作都必须推到线程（`asyncio.to_thread`），
  或移到 worker 进程。
- WebSocket 处理程序是异步的，但从不直接访问数据库；它读取内存中的事件总线。
