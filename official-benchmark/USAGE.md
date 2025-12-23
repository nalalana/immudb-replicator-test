# 使用指南

## 问题分析

在使用 Python 代码进行并发写入测试时遇到的问题：

1. **事务冲突**：大量 "tx read conflict" 和 "tx write conflict" 错误
2. **重试过多**：重试次数过多导致总时长增加
3. **性能下降**：并发写入反而比单线程写入慢

## 解决方案

### 关键优化点

1. **批量插入（Batch Insert）**
   - 使用 `INSERT INTO table VALUES (...), (...), (...)` 批量插入
   - 减少事务提交次数，降低冲突概率
   - 每批插入 100 条记录（可调整）

2. **独立连接**
   - 每个 worker 线程使用独立的客户端连接
   - 避免连接池竞争和会话冲突

3. **避免长事务**
   - 不使用显式事务（BEGIN TRANSACTION）
   - 每条批量插入自动提交

4. **最小化重试**
   - 只在事务冲突时重试一次
   - 快速失败，避免无限重试

## 使用方法

### Go 版本（推荐）

Go 版本更接近官方实现，性能更好：

```bash
cd official-benchmark/go

# 安装依赖
go mod init official-benchmark
go get github.com/codenotary/immudb/pkg/client

# 运行写入测试
go run stress_test.go \
    --host 127.0.0.1 \
    --port 3325 \
    --workers 20 \
    --entries 1000000 \
    --test write

# 运行读取测试
go run stress_test.go \
    --host 127.0.0.1 \
    --port 3325 \
    --workers 20 \
    --entries 1000000 \
    --test read
```

### Python 版本

Python 版本使用相同的优化策略：

```bash
cd official-benchmark/python

# 安装依赖（需要 immudbIO 模块）
# 确保 experiments-code/immudbIO 目录在 Python 路径中

# 运行测试
python stress_test.py \
    --host 127.0.0.1 \
    --port 3325 \
    --workers 20 \
    --entries 1000000 \
    --batch-size 100 \
    --test write
```

## 性能对比

### 单节点模式

- **目标性能**：1.2M entries/s 写入，2.5M entries/s 读取
- **测试配置**：20 个并发 worker，100 万条记录

### 集群模式

- **预期提升**：2-3 倍性能提升
- **测试方法**：连接到集群节点（端口 3325）进行测试

## 关键代码差异

### 旧版本（有冲突问题）

```python
# 单条插入，每次提交事务
for i in range(count):
    tclient.insertToTable(table, fields, values, params)
    # 每次插入都会提交事务，导致冲突
```

### 新版本（批量插入）

```python
# 批量插入，减少事务提交
batch_size = 100
for i in range(0, count, batch_size):
    # 构建批量 VALUES 子句
    values_str = "(@id0, @value0, @ts0), (@id1, @value1, @ts1), ..."
    query = f"INSERT INTO {table} (id, value, ts) VALUES {values_str}"
    tclient.client.sqlExec(query, params)
    # 一次提交 100 条记录
```

## 故障排查

### 如果仍然出现冲突

1. **减少批量大小**：将 `--batch-size` 从 100 降到 50 或 25
2. **减少并发数**：将 `--workers` 从 20 降到 10
3. **检查网络延迟**：确保本地连接，无网络延迟
4. **检查 immudb 配置**：确保 immudb 配置了足够的资源

### 如果性能不达标

1. **检查硬件**：CPU、内存、磁盘 I/O
2. **检查 immudb 版本**：使用最新版本的 immudb
3. **检查集群配置**：确保集群节点正确配置和连接
4. **使用 Go 版本**：Go 版本性能通常更好

## 测试结果解读

### 成功指标

- **吞吐量**：接近或超过 1.2M entries/s（单节点）
- **延迟**：P95 延迟 < 10ms
- **成功率**：> 99.9%
- **重试次数**：< 1%（理想情况下为 0）

### 失败指标

- **吞吐量**：< 500K entries/s
- **延迟**：P95 延迟 > 100ms
- **成功率**：< 95%
- **重试次数**：> 10%

## 下一步

1. 运行测试并记录结果
2. 对比单节点和集群模式的性能差异
3. 调整参数优化性能
4. 分析瓶颈并进一步优化

