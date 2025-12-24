# Replicator 性能测试工具

用于测试 immudb replicator 工具的复制性能和正确性的 Python 脚本。

## 功能特性

- ✅ **并发写入测试**：支持多线程并发写入，测试不同并发度下的性能
- ✅ **复制验证**：自动验证数据是否成功复制到 replica 节点
- ✅ **数据正确性检查**：随机采样验证复制数据的正确性
- ✅ **性能指标收集**：
  - 吞吐量 (ops/sec)
  - 延迟统计 (平均、中位数、P95、P99、最小、最大)
  - 复制延迟
- ✅ **详细报告**：生成 JSON 格式的测试报告

## 前置要求

1. **Python 依赖**：
   ```bash
   pip install immudb
   ```

2. **运行环境**：
   - immudb primary 和 replica 节点已启动
   - replicator 容器已启动并运行
   - 网络连接正常

## 使用方法

### 基本用法

```bash
# 使用默认配置运行测试
python test_replicator_performance.py
```

### 自定义配置

```bash
# 指定 Primary 和 Replica 地址
python test_replicator_performance.py \
    --primary-host 127.0.0.1 \
    --primary-port 3325 \
    --replica-host 127.0.0.1 \
    --replica-port 3323 \
    --username immudb \
    --password immudb \
    --database defaultdb
```

### 命令行参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--primary-host` | `127.0.0.1` | Primary 节点地址 |
| `--primary-port` | `3325` | Primary 节点端口 |
| `--replica-host` | `127.0.0.1` | Replica 节点地址 |
| `--replica-port` | `3323` | Replica 节点端口 |
| `--username` | `immudb` | 用户名 |
| `--password` | `immudb` | 密码 |
| `--database` | `defaultdb` | 数据库名 |
| `--writes` | `1000` | 总写入数（单次测试） |
| `--threads` | `10` | 并发线程数 |
| `--output` | 自动生成 | 输出报告文件名 |

## 测试配置

脚本默认运行以下测试场景：

1. **单线程测试**：1000 条记录，1 个线程
2. **低并发测试**：1000 条记录，10 个线程
3. **中并发测试**：1000 条记录，20 个线程
4. **高负载测试**：5000 条记录，10 个线程

每个测试都会：
- 执行并发写入到 Primary
- 等待数据复制到 Replica
- 验证数据正确性
- 收集性能指标

## 输出报告

测试完成后会生成 JSON 格式的报告，包含：

```json
{
  "test_timestamp": "2025-01-XX...",
  "primary": "127.0.0.1:3325",
  "replica": "127.0.0.1:3323",
  "database": "defaultdb",
  "test_results": [
    {
      "total_writes": 1000,
      "successful_writes": 1000,
      "throughput_ops_per_sec": 1234.56,
      "latency_avg_ms": 8.10,
      "latency_p95_ms": 12.50,
      "replication_success": true,
      "replication_time_sec": 2.34,
      "data_correctness": "10/10"
    }
  ],
  "summary": {
    "avg_throughput": 1234.56,
    "avg_latency": 8.10,
    "replication_success_rate": 100.0
  }
}
```

## 示例输出

### 正常执行示例

```bash
$ python test_replicator_performance.py --primary-port 3325 --replica-port 3323 --password immudb

============================================================
Replicator 性能测试套件
============================================================
测试时间: 2025-01-15 14:30:25
Primary: 127.0.0.1:3325
Replica: 127.0.0.1:3323
============================================================

正在连接 Primary 和 Replica...
✓ Primary 连接成功 (127.0.0.1:3325)
✓ Replica 连接成功 (127.0.0.1:3323)

创建测试表: perf_test
✓ 测试表创建成功: perf_test

============================================================
测试 1/4
============================================================

开始并发写入测试:
  总写入数: 1000
  线程数: 1
  批大小: 100

验证数据复制...
✓ 数据复制成功 (等待时间: 35.23秒)

验证数据正确性...
✓ 数据正确性: 10/10 个样本验证通过

测试结果摘要:
  吞吐量: 1234.56 ops/sec
  平均延迟: 8.10 ms
  P95延迟: 12.50 ms
  复制时间: 35.23 sec

等待 5 秒后进行下一个测试...

============================================================
测试 2/4
============================================================

开始并发写入测试:
  总写入数: 1000
  线程数: 10
  批大小: 100

验证数据复制...
✓ 数据复制成功 (等待时间: 32.15秒)

验证数据正确性...
✓ 数据正确性: 10/10 个样本验证通过

测试结果摘要:
  吞吐量: 2156.78 ops/sec
  平均延迟: 4.63 ms
  P95延迟: 8.92 ms
  复制时间: 32.15 sec
```

### 包含错误的输出示例

```bash
$ python test_replicator_performance.py --primary-port 3325 --replica-port 3323 --password immudb

============================================================
Replicator 性能测试套件
============================================================
测试时间: 2025-01-15 14:30:25
Primary: 127.0.0.1:3325
Replica: 127.0.0.1:3323
============================================================

正在连接 Primary 和 Replica...
✓ Primary 连接成功 (127.0.0.1:3325)
✗ Replica 连接失败: Connection refused
Traceback (most recent call last):
  File "test_replicator_performance.py", line 85, in connect
    self.replica_client.login(self.username, self.password)
  File ".../immudb/client.py", line 123, in login
    raise ConnectionError("Failed to connect")
immudb.exceptions.ConnectionError: Failed to connect

# 或者连接成功但写入失败的情况：

正在连接 Primary 和 Replica...
✓ Primary 连接成功 (127.0.0.1:3325)
✓ Replica 连接成功 (127.0.0.1:3323)

创建测试表: perf_test
✓ 测试表创建成功: perf_test

============================================================
测试 1/4
============================================================

开始并发写入测试:
  总写入数: 1000
  线程数: 1
  批大小: 100

写入失败: Database 'defaultdb' does not exist
写入失败: Table 'perf_test' not found
写入失败: Connection timeout
写入失败: Transaction conflict

验证数据复制...
✗ 数据复制超时 (等待时间: 120.00秒)

验证数据正确性...
✓ 数据正确性: 0/10 个样本验证通过

测试结果摘要:
  吞吐量: 856.23 ops/sec
  成功写入: 856
  失败写入: 144
  平均延迟: 11.68 ms
  P95延迟: 18.45 ms
  复制时间: 120.00 sec (超时)

# 或者复制验证失败的情况：

验证数据复制...
✗ 数据复制超时 (等待时间: 120.00秒)
  提示: 如果 replicator 设置了 DELAY=30，数据复制可能需要更长时间
  当前 Replica 记录数: 856/1000

验证数据正确性...
⚠ 数据正确性: 5/10 个样本验证通过
  警告: 部分数据可能尚未复制完成
```

### 关于 Replicator DELAY 参数

如果你的 `docker-compose.yml` 中设置了 `DELAY=30`（30秒延迟），这会影响测试结果：

**影响说明：**
- Replicator 会延迟 30 秒后才开始复制数据
- 测试脚本的默认等待时间是 120 秒（2分钟）
- 对于设置了 `DELAY=30` 的情况，建议：
  1. 写入完成后等待至少 30 秒再开始验证
  2. 增加验证等待时间（脚本默认 120 秒，对于大量数据可能需要更长时间）

**示例输出（带 DELAY=30）：**

```bash
开始并发写入测试:
  总写入数: 5000
  线程数: 10
  批大小: 100

验证数据复制...
⚠ 注意: Replicator 设置了 DELAY=30，数据复制将在写入完成后延迟 30 秒开始
  等待中... (已等待 15 秒)
  等待中... (已等待 30 秒)
  等待中... (已等待 35 秒)
✓ 数据复制成功 (等待时间: 42.15秒)
  实际复制时间: 12.15秒 (扣除 30 秒延迟)
```

## 性能指标说明

- **吞吐量 (ops/sec)**：每秒操作数，越高越好
- **平均延迟 (ms)**：平均响应时间，越低越好
- **P95 延迟 (ms)**：95% 的请求在此时间内完成
- **P99 延迟 (ms)**：99% 的请求在此时间内完成
- **复制时间 (sec)**：数据从 Primary 复制到 Replica 的时间

## 故障排查

### 连接失败

如果出现连接错误，检查：
1. immudb 容器是否正在运行：`docker ps`
2. 端口是否正确映射
3. 用户名和密码是否正确

### 复制验证失败

如果数据复制验证失败：

**常见原因：**

1. **Replicator DELAY 参数影响**
   - 如果设置了 `DELAY=30`，数据会在写入完成后延迟 30 秒才开始复制
   - 解决方案：增加等待时间，或修改脚本中的 `max_wait` 参数

2. **写入失败导致数据不完整**
   - 检查 Primary 节点日志：`docker logs immudb-primary`
   - 检查是否有连接超时、事务冲突等错误
   - 解决方案：减少并发数或增加重试机制

3. **Replicator 容器问题**
   - 检查 replicator 容器状态：`docker ps | grep replicator`
   - 查看 replicator 日志：`docker logs immudb-replicator`
   - 检查环境变量是否正确：`docker inspect immudb-replicator`

4. **网络连接问题**
   - 检查容器网络：`docker network inspect immudb-network`
   - 确认 Primary 和 Replica 在同一网络中

**调试命令：**

```bash
# 检查 replicator 容器状态
docker ps | grep replicator

# 查看 replicator 日志
docker logs immudb-replicator

# 查看 Primary 日志
docker logs immudb-primary

# 查看 Replica 日志
docker logs immudb-replica1

# 检查网络连接
docker network inspect immudb-network
```

### 性能异常

如果性能指标异常：
1. 检查系统资源（CPU、内存、磁盘）
2. 检查网络延迟
3. 调整并发线程数

## 与内置同步复制对比

这个工具可以用来对比：
- **内置同步复制**（通过 `immuadmin database create ... --replication-is-replica`）
- **外部 replicator 工具**（通过 replicator 容器）

建议分别运行测试，对比性能指标。

## 注意事项

1. **测试表管理**
   - 测试会在 `defaultdb` 数据库中创建 `perf_test` 表
   - 每次运行测试会追加数据，不会清空旧数据
   - 如需清理，可以手动删除表或重建数据库

2. **Replicator DELAY 参数**
   - 如果 replicator 设置了 `DELAY=30`（30秒延迟），数据复制会有延迟
   - 脚本会自动等待数据复制，但可能需要更长时间
   - 建议在测试前确认 replicator 的 DELAY 设置
   - 对于大量数据写入，可能需要增加等待时间

3. **系统资源**
   - 测试过程中会占用一定的系统资源（CPU、内存、网络）
   - 建议在测试环境运行，避免影响生产环境
   - 高并发测试时注意系统负载

4. **Docker 端口映射**
   - 从宿主机运行脚本时，使用 `127.0.0.1` 和宿主机映射端口
   - Primary: `127.0.0.1:3325`（对应容器内 3322）
   - Replica: `127.0.0.1:3323`（对应容器内 3322）
   - 容器间通信使用容器名和容器内端口（如 `immudb-primary:3322`）

5. **错误处理**
   - 脚本会捕获并报告写入失败
   - 部分写入失败不会中断整个测试
   - 建议检查错误日志以了解失败原因

