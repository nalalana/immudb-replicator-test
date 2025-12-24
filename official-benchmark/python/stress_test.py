"""
优化的 immudb 性能测试脚本（Python 版）
目标：通过批量写入降低事务冲突，复现官方高并发性能。

关键策略：
- 批量写入：批量 INSERT，减少事务提交次数，降低冲突概率
- 独立连接：每个 worker 独立连接，避免会话竞争
- 最小化重试：仅在读/写冲突时短暂等待后重试一次
"""
import argparse
import json
import random
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Dict, List, Tuple

from immudb.client import ImmudbClient


class OptimizedBenchmark:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 3325,
        username: str = "immudb",
        password: str = "immudb",
        database: str = "primarydb",
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.database = database

    # -------------------- 基础连接与建表 --------------------
    def create_client(self) -> ImmudbClient:
        client = ImmudbClient(f"{self.host}:{self.port}")
        client.login(self.username, self.password)
        client.useDatabase(self.database.encode("utf-8"))
        return client

    def setup_table(self, table_name: str) -> str:
        client = self.create_client()
        query = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY,
            value BLOB,
            ts INTEGER
        );
        """
        client.sqlExec(query)
        try:
            client.closeSession()
        except Exception:
            pass
        return table_name

    # -------------------- 写入路径（批量插入） --------------------
    def batch_insert(
        self,
        client: ImmudbClient,
        table_name: str,
        start_id: int,
        count: int,
        value_length: int,
        batch_size: int = 100,
    ) -> Tuple[int, int]:
        """
        批量插入，减少事务提交次数。
        Returns: (success_count, failure_count)
        """
        success = 0
        failure = 0

        for i in range(0, count, batch_size):
            current_batch = min(batch_size, count - i)
            values_sql = []
            params = {}

            for j in range(current_batch):
                entry_id = start_id + i + j
                value_bytes = bytes(random.getrandbits(8) for _ in range(value_length))
                ts = int(time.time())

                values_sql.append(f"(@id{j}, @value{j}, @ts{j})")
                params[f"id{j}"] = entry_id
                params[f"value{j}"] = value_bytes
                params[f"ts{j}"] = ts

            sql = f"INSERT INTO {table_name} (id, value, ts) VALUES {', '.join(values_sql)}"
            try:
                client.sqlExec(sql, params)
                success += current_batch
            except Exception as e:
                err = str(e)
                # 针对事务冲突重试一次
                if "tx read conflict" in err or "tx write conflict" in err:
                    time.sleep(0.01)
                    try:
                        client.sqlExec(sql, params)
                        success += current_batch
                        continue
                    except Exception:
                        failure += current_batch
                else:
                    failure += current_batch

        return success, failure

    def write_worker(
        self,
        worker_id: int,
        entries_per_worker: int,
        value_length: int,
        table_name: str,
        batch_size: int,
    ) -> Tuple[List[float], int]:
        try:
            client = self.create_client()
        except Exception as e:
            print(f"Worker {worker_id}: 连接失败: {e}")
            return [], entries_per_worker

        start_id = worker_id * entries_per_worker + 1
        latencies = []
        failure = 0

        try:
            start_time = time.time()
            success, failure = self.batch_insert(
                client, table_name, start_id, entries_per_worker, value_length, batch_size
            )
            elapsed = time.time() - start_time
            # 估算每条的平均延迟
            if success > 0:
                avg_latency = elapsed / success
                latencies = [avg_latency] * success
        finally:
            try:
                client.closeSession()
            except Exception:
                pass

        return latencies, failure

    # -------------------- 读取路径 --------------------
    def read_worker(
        self, worker_id: int, reads_per_worker: int, max_id: int, table_name: str
    ) -> Tuple[List[float], int]:
        try:
            client = self.create_client()
        except Exception as e:
            print(f"Read worker {worker_id}: 连接失败: {e}")
            return [], reads_per_worker

        latencies = []
        failure = 0

        try:
            for _ in range(reads_per_worker):
                read_id = random.randint(1, max_id)
                sql = f"SELECT * FROM {table_name} WHERE id = @id"
                params = {"id": read_id}
                start = time.time()
                try:
                    client.sqlQuery(sql, params)
                    latencies.append(time.time() - start)
                except Exception:
                    failure += 1
        finally:
            try:
                client.closeSession()
            except Exception:
                pass

        return latencies, failure

    # -------------------- 基准测试：写 --------------------
    def benchmark_write(
        self,
        total_entries: int = 1_000_000,
        num_workers: int = 20,
        value_length: int = 32,
        batch_size: int = 100,
    ) -> Dict:
        table_name = f"benchmark_entries_{int(time.time())}"
        print(f"创建测试表: {table_name}")
        self.setup_table(table_name)
        print("✓ 表创建完成")

        entries_per_worker = total_entries // num_workers
        all_latencies: List[float] = []
        total_failures = 0

        print("\n开始写入测试...")
        print(f"  总记录数: {total_entries:,}")
        print(f"  并发线程: {num_workers}")
        print(f"  每线程记录: {entries_per_worker:,}")
        print(f"  批量大小: {batch_size}")

        start = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as ex:
            futures = [
                ex.submit(
                    self.write_worker,
                    i,
                    entries_per_worker,
                    value_length,
                    table_name,
                    batch_size,
                )
                for i in range(num_workers)
            ]
            for idx, fut in enumerate(as_completed(futures), 1):
                latencies, failures = fut.result()
                all_latencies.extend(latencies)
                total_failures += failures
                if idx % 5 == 0:
                    print(f"  进度: {idx}/{num_workers}")

        total_time = time.time() - start
        total_success = len(all_latencies)
        throughput = total_success / total_time if total_time > 0 else 0

        stats = {
            "test_type": "write",
            "total_entries": total_entries,
            "successful_entries": total_success,
            "failed_entries": total_failures,
            "total_time_sec": total_time,
            "throughput_entries_per_sec": throughput,
            "throughput_million_per_sec": throughput / 1_000_000,
        }

        if all_latencies:
            stats["latency_avg_ms"] = statistics.mean(all_latencies) * 1000
            stats["latency_p95_ms"] = (
                statistics.quantiles(all_latencies, n=20)[18] * 1000
                if len(all_latencies) > 20
                else max(all_latencies) * 1000
            )
            stats["latency_p99_ms"] = (
                statistics.quantiles(all_latencies, n=100)[98] * 1000
                if len(all_latencies) > 100
                else max(all_latencies) * 1000
            )
        else:
            stats["latency_avg_ms"] = 0
            stats["latency_p95_ms"] = 0
            stats["latency_p99_ms"] = 0

        print("\n写入结果：")
        print(f"  成功: {total_success:,}")
        print(f"  失败: {total_failures:,}")
        print(f"  总耗时: {total_time:.2f}s")
        print(f"  吞吐量: {throughput:,.2f} entries/s")
        print(f"  吞吐量: {throughput / 1_000_000:.3f} M entries/s")
        print(f"  平均延迟: {stats['latency_avg_ms']:.2f} ms")
        print(f"  P95延迟: {stats['latency_p95_ms']:.2f} ms")
        print(f"  P99延迟: {stats['latency_p99_ms']:.2f} ms")

        return stats

    # -------------------- 基准测试：读 --------------------
    def benchmark_read(
        self,
        total_reads: int = 1_000_000,
        num_workers: int = 20,
        max_id: int = 1_000_000,
    ) -> Dict:
        # 默认读取已有表；如需提前建表，可复用写入流程
        table_name = f"benchmark_entries_{int(time.time())}"
        reads_per_worker = total_reads // num_workers

        all_latencies: List[float] = []
        total_failures = 0

        print("\n开始读取测试...")
        print(f"  总读取数: {total_reads:,}")
        print(f"  并发线程: {num_workers}")

        start = time.time()
        with ThreadPoolExecutor(max_workers=num_workers) as ex:
            futures = [
                ex.submit(self.read_worker, i, reads_per_worker, max_id, table_name)
                for i in range(num_workers)
            ]
            for fut in as_completed(futures):
                latencies, failures = fut.result()
                all_latencies.extend(latencies)
                total_failures += failures

        total_time = time.time() - start
        total_success = len(all_latencies)
        throughput = total_success / total_time if total_time > 0 else 0

        stats = {
            "test_type": "read",
            "total_reads": total_reads,
            "successful_reads": total_success,
            "failed_reads": total_failures,
            "total_time_sec": total_time,
            "throughput_entries_per_sec": throughput,
            "throughput_million_per_sec": throughput / 1_000_000,
        }

        if all_latencies:
            stats["latency_avg_ms"] = statistics.mean(all_latencies) * 1000
            stats["latency_p95_ms"] = (
                statistics.quantiles(all_latencies, n=20)[18] * 1000
                if len(all_latencies) > 20
                else max(all_latencies) * 1000
            )
        else:
            stats["latency_avg_ms"] = 0
            stats["latency_p95_ms"] = 0

        print("\n读取结果：")
        print(f"  成功: {total_success:,}")
        print(f"  失败: {total_failures:,}")
        print(f"  总耗时: {total_time:.2f}s")
        print(f"  吞吐量: {throughput:,.2f} entries/s")
        print(f"  吞吐量: {throughput / 1_000_000:.3f} M entries/s")
        print(f"  平均延迟: {stats['latency_avg_ms']:.2f} ms")

        return stats


def main():
    parser = argparse.ArgumentParser(description="优化的 immudb 性能测试脚本")
    parser.add_argument("--host", default="127.0.0.1", help="immudb 地址")
    parser.add_argument("--port", type=int, default=3325, help="immudb 端口")
    parser.add_argument("--username", default="immudb", help="用户名")
    parser.add_argument("--password", default="immudb", help="密码")
    parser.add_argument("--database", default="primarydb", help="数据库名")
    parser.add_argument("--workers", type=int, default=20, help="并发线程数")
    parser.add_argument("--entries", type=int, default=1_000_000, help="写入总记录数")
    parser.add_argument("--value-length", type=int, default=32, help="值长度（字节）")
    parser.add_argument("--batch-size", type=int, default=100, help="批量插入大小")
    parser.add_argument("--test", choices=["write", "read", "both"], default="write", help="测试类型")

    args = parser.parse_args()

    bench = OptimizedBenchmark(
        host=args.host,
        port=args.port,
        username=args.username,
        password=args.password,
        database=args.database,
    )

    print("=" * 60)
    print("immudb Python Benchmark (Optimized)")
    print("=" * 60)
    print(f"Host: {args.host}:{args.port}")
    print(f"DB:   {args.database}")
    print(f"Workers: {args.workers}")
    print(f"Entries: {args.entries:,}")
    print(f"Batch: {args.batch_size}")
    print("=" * 60)

    results: Dict = {}

    if args.test in ("write", "both"):
        results["write"] = bench.benchmark_write(
            total_entries=args.entries,
            num_workers=args.workers,
            value_length=args.value_length,
            batch_size=args.batch_size,
        )

    if args.test in ("read", "both"):
        results["read"] = bench.benchmark_read(
            total_reads=args.entries,
            num_workers=args.workers,
            max_id=args.entries,
        )

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    outfile = f"python_benchmark_result_{ts}.json"
    with open(outfile, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n结果已保存: {outfile}")


if __name__ == "__main__":
    main()

