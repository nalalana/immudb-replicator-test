# Go 语言版本的官方性能测试工具

这是使用 Go 语言实现的 immudb 性能测试工具，完全复刻官方 `stress_tool_sql.go` 的实现方式。

## 关键特性

1. **批量插入**：使用批量 INSERT 语句减少事务提交次数
2. **独立连接**：每个 worker 使用独立的客户端连接，避免连接竞争
3. **无长事务**：避免使用长事务导致的事务冲突
4. **连接池**：合理使用连接池管理连接

## 安装依赖

```bash
go mod init official-benchmark
go get github.com/codenotary/immudb/pkg/client
go get github.com/codenotary/immudb/pkg/api/schema
```

## 使用方法

### 写入测试

```bash
go run stress_test.go \
    --host 127.0.0.1 \
    --port 3325 \
    --username immudb \
    --password immudb \
    --database defaultdb \
    --workers 20 \
    --entries 1000000 \
    --value-len 32 \
    --test write
```

### 读取测试

```bash
go run stress_test.go \
    --host 127.0.0.1 \
    --port 3325 \
    --username immudb \
    --password immudb \
    --database defaultdb \
    --workers 20 \
    --entries 1000000 \
    --test read
```

### 同时测试读写

```bash
go run stress_test.go \
    --host 127.0.0.1 \
    --port 3325 \
    --workers 20 \
    --entries 1000000 \
    --test both
```

## 参数说明

- `--host`: immudb 服务器地址（默认: 127.0.0.1）
- `--port`: immudb 服务器端口（默认: 3325）
- `--username`: 用户名（默认: immudb）
- `--password`: 密码（默认: immudb）
- `--database`: 数据库名（默认: defaultdb）
- `--workers`: 并发 worker 数量（默认: 20）
- `--entries`: 总记录数（默认: 1000000）
- `--value-len`: 值长度（字节，默认: 32）
- `--test`: 测试类型，可选 write/read/both（默认: write）

## 性能目标

- **单节点模式**：1.2M entries/s 写入，2.5M entries/s 读取
- **集群模式**：性能应显著提升（2-3倍）

## 与 Python 版本的区别

Go 版本的优势：
1. 更接近官方实现，使用官方 Go SDK
2. 更好的并发性能（goroutine vs thread）
3. 更低的延迟和更高的吞吐量
4. 更好的内存管理

