# immudb 性能测试项目

本项目用于测试 immudb 数据库的性能，特别是高并发写入场景下的性能表现和事务冲突问题。

## 项目结构

```
immudb-test/
├── single/                    # 单节点部署配置
│   └── docker-compose.yml
├── cluster/                   # 集群部署配置（Primary + Replica + Replicator）
│   └── docker-compose.yml
├── experiments-code/          # 实验代码
│   ├── benchmark_high_performance.py      # 高性能基准测试（单节点）
│   ├── test_replicator_performance.py     # Replicator 性能测试（集群）
│   ├── initialize.py          # 数据库初始化脚本
│   ├── main.py                # 基础性能测试
│   └── immudbIO/              # immudb IO 封装
└── official-benchmark/         # 官方性能测试复现工具
    ├── go/                    # Go 语言版本（推荐）
    │   └── main.go
    └── python/                # Python 优化版本
        └── stress_test.py
```

## 环境要求

- Docker 和 Docker Compose
- Python 3.8+
- Go 1.21+（可选，用于 Go 版本测试）
- immudb Python SDK: `pip install immudb`

## 启动方式

### 1. 单节点模式

```bash
cd single
docker-compose up -d
```

单节点服务信息：
- 地址: `127.0.0.1:3322`
- 用户名: `immudb`
- 密码: `immudb`

### 2. 集群模式（Primary + Replica + Replicator）

```bash
cd cluster
docker-compose up -d
```

集群服务信息：
- Primary: `127.0.0.1:3325` (用户名: `immudb`, 密码: `immudb`)
- Replica: `127.0.0.1:3323` (用户名: `immudb`, 密码: `immudb`)
- Replicator: 自动从 Primary 复制到 Replica（延迟 30 秒）

### 3. 初始化数据库

```bash
cd experiments-code
python initialize.py
```

这会为单节点（端口 3322）和集群（端口 3325）分别创建测试数据库和表。

## 运行测试

### 1. 高性能基准测试（单节点）

测试单节点性能，目标：1.2M entries/s 写入，2.5M entries/s 读取。

```bash
cd experiments-code
python benchmark_high_performance.py \
    --host 127.0.0.1 \
    --port 3325 \
    --username immudb \
    --password immudb \
    --database primarydb \
    --workers 20 \
    --entries 1000000
```

### 2. Replicator 性能测试（集群）

测试数据复制性能和正确性。

```bash
cd experiments-code
python test_replicator_performance.py \
    --primary-host 127.0.0.1 \
    --primary-port 3325 \
    --replica-host 127.0.0.1 \
    --replica-port 3323 \
    --username immudb \
    --password immudb \
    --database primarydb \
    --threads 4 \
    --writes 1000
```

### 3. 官方性能测试复现（推荐）

#### Go 版本（性能最佳）

```bash
cd official-benchmark/go
go mod init official-benchmark
go get github.com/codenotary/immudb/pkg/client
go run main.go \
    --host 127.0.0.1 \
    --port 3325 \
    --workers 20 \
    --entries 1000000 \
    --test write
```

#### Python 版本

```bash
cd official-benchmark/python
python stress_test.py \
    --host 127.0.0.1 \
    --port 3325 \
    --workers 20 \
    --entries 1000000 \
    --batch-size 100 \
    --test write
```

## 关键发现与结论

### 问题现象

在使用 `test_replicator_performance.py` 进行高并发写入测试时，即使只有 4 个并发线程，也会出现大量事务冲突错误：
- `tx read conflict`
- `tx write conflict`
- 失败率高达 10-30%

而使用 `official-benchmark` 中的优化脚本（Go 和 Python 版本），即使 20 个并发线程，也能实现 100% 成功率。

### 根本原因

**ID 自增导致进程间争夺主键产生冲突**

#### 1. AUTO_INCREMENT 主键竞争

`test_replicator_performance.py` 使用的表结构：
```sql
CREATE TABLE perf_test (
    id INTEGER AUTO_INCREMENT PRIMARY KEY,  -- 所有并发写入都在争夺这个自增计数器
    key_name VARCHAR(128),
    value_data VARCHAR(1000),
    ...
)
```

**问题分析：**
- 所有并发 worker 线程都在竞争同一个 `AUTO_INCREMENT` 计数器
- 每次插入都需要获取下一个自增 ID，成为热点资源
- immudb 的 AUTO_INCREMENT 实现可能在事务内维护计数器，需要更强的锁
- 高并发下，多个事务同时尝试获取自增 ID 时发生冲突

#### 2. 单条插入 vs 批量插入

**旧方案（高冲突）：**
```python
# 每条记录单独插入，每次提交事务
for i in range(count):
    tclient.insertToTable(table, fields, values, params)  # 每次都是新事务
```

**新方案（低冲突）：**
```python
# 批量插入，减少事务提交次数
batch_size = 100
for i in range(0, count, batch_size):
    # 一次插入 100 条记录，只提交一次事务
    query = "INSERT INTO table VALUES (...), (...), (...)"
    client.sqlExec(query, params)
```

#### 3. 显式主键 vs 自增主键

**旧方案（高冲突）：**
```python
# 使用 AUTO_INCREMENT，所有 worker 竞争同一个计数器
"id INTEGER AUTO_INCREMENT PRIMARY KEY"
```

**新方案（无冲突）：**
```python
# 显式主键，每个 worker 有独立的主键范围
start_id = worker_id * entries_per_worker + 1
for i in range(entries_per_worker):
    entry_id = start_id + i  # 每个 worker 的主键互不重叠
```

### 解决方案

1. **避免 AUTO_INCREMENT**：使用显式主键，按 worker 分段分配
2. **批量插入**：使用批量 INSERT 语句，减少事务提交次数
3. **独立连接**：每个 worker 使用独立的客户端连接
4. **最小化重试**：只在事务冲突时重试一次，避免无限重试

### 性能对比

| 方案 | 并发线程 | 批量大小 | 成功率 | 吞吐量 |
|------|---------|---------|--------|--------|
| 旧方案（AUTO_INCREMENT + 单条插入） | 4 | 1 | 70-90% | 低 |
| 新方案（显式主键 + 批量插入） | 20 | 100 | 100% | 高 |

### 与 PostgreSQL 的差异

**为什么 PostgreSQL 不会出现这个问题？**

1. **序列机制不同**：PostgreSQL 的 SERIAL 使用独立的 SEQUENCE 对象，获取序列值很快，几乎无锁
2. **冲突检测更宽松**：PostgreSQL 默认 READ COMMITTED，冲突检测相对宽松
3. **成熟的 MVCC**：PostgreSQL 的 MVCC 实现更成熟，优化了并发写入

**immudb 的特点：**
- AUTO_INCREMENT 可能在事务内维护，需要更强的锁
- 作为不可变数据库，需要维护更多元数据（Merkle tree、版本链等）
- 更严格的冲突检测机制

## 最佳实践

1. **避免使用 AUTO_INCREMENT**：在高并发场景下，使用显式主键或 UUID
2. **使用批量插入**：减少事务提交次数，降低冲突概率
3. **合理设置并发度**：根据实际情况调整 worker 数量
4. **监控冲突率**：如果冲突率过高，考虑降低并发或增大批量大小

## 参考资料

- [immudb 官方文档](https://docs.immudb.io/)
- [immudb GitHub](https://github.com/codenotary/immudb)

