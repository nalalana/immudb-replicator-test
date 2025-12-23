# 官方性能测试复现工具

本目录用于复现 immudb 官方性能测试结果，解决并发写入冲突问题。

## 问题分析

在使用 Python 代码测试时遇到的问题：
- 并发写入时出现大量事务冲突（tx read conflict / tx write conflict）
- 重试次数过多，导致并发写入总时长反而不如单点写入
- 无法复现官方测试中集群模式下的性能提升

## 解决方案

### 1. Go 语言版本（推荐）

使用 Go 语言实现，完全复刻官方 `stress_tool_sql.go` 的实现方式：
- 使用官方 immudb Go SDK
- 避免事务冲突的关键技术：
  - 批量插入（batch insert）
  - 每个 worker 使用独立连接
  - 不使用长事务
  - 使用连接池

### 2. Python 优化版本

优化的 Python 实现，解决并发冲突问题：
- 使用批量插入减少事务冲突
- 优化连接管理
- 使用更短的超时和重试策略

## 使用方法

### Go 版本

```bash
cd official-benchmark/go
go mod init official-benchmark
go get github.com/codenotary/immudb/pkg/client
go run stress_test.go --host 127.0.0.1 --port 3325 --workers 20 --entries 1000000
```

### Python 版本

```bash
cd official-benchmark/python
python stress_test.py --host 127.0.0.1 --port 3325 --workers 20 --entries 1000000
```

## 测试目标

- **单节点模式**：1.2M entries/s 写入，2.5M entries/s 读取
- **集群模式**：性能应显著提升（2-3倍）

## 关键差异

官方测试工具的关键特性：
1. **批量操作**：使用批量插入而非单条插入
2. **无事务模式**：避免长事务导致的冲突
3. **连接复用**：合理使用连接池
4. **错误处理**：最小化重试，快速失败

