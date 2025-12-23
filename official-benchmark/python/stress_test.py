"""
优化的 immudb 性能测试工具
解决并发写入冲突问题，复现官方性能数据

关键优化：
1. 使用批量插入（batch insert）减少事务冲突
2. 每个 worker 使用独立连接
3. 避免长事务
4. 优化错误处理和重试策略
"""
import time
import statistics
import random
from typing import List, Dict, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from immudb.client import ImmudbClient
from immudbIO.client import toumingClient
import json
from datetime import datetime
import argparse


class OptimizedBenchmark:
    """优化的性能测试类 - 解决并发冲突问题"""
    
    def __init__(self, 
                 host: str = "127.0.0.1",
                 port: int = 3325,
                 username: str = "immudb",
                 password: str = "immudb",
                 database: str = "defaultdb"):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.database = database
    
    def create_client(self):
        """创建客户端连接"""
        client = ImmudbClient(f"{self.host}:{self.port}")
        client.login(self.username, self.password)
        client.useDatabase(self.database.encode('utf-8'))
        return client
    
    def setup_table(self, table_name: str):
        """创建测试表"""
        client = self.create_client()
        tclient = toumingClient(client)
        
        tclient.createTestTable(
            table_name,
            "id INTEGER PRIMARY KEY",
            "value BLOB",
            "ts INTEGER"
        )
        
        try:
            client.closeSession()
        except:
            pass
        
        return table_name
    
    def batch_insert(self, tclient: toumingClient, table_name: str, 
                     start_id: int, count: int, value_length: int, batch_size: int = 100):
        """
        批量插入数据 - 关键优化：使用批量插入减少事务冲突
        
        Args:
            tclient: toumingClient 实例
            table_name: 表名
            start_id: 起始 ID
            count: 插入数量
            value_length: 值长度
            batch_size: 每批插入数量
            
        Returns:
            (成功数量, 失败数量)
        """
        success_count = 0
        failure_count = 0
        
        for i in range(0, count, batch_size):
            current_batch = min(batch_size, count - i)
            
            # 构建批量插入的参数
            fields = []
            values_list = []
            params = {}
            
            for j in range(current_batch):
                entry_id = start_id + i + j
                value_bytes = bytes([random.randint(0, 255) for _ in range(value_length)])
                ts = int(time.time())
                
                fields.append(f"@id{j}")
                fields.append(f"@value{j}")
                fields.append(f"@ts{j}")
                values_list.append(f"(@id{j}, @value{j}, @ts{j})")
                
                params[f'id{j}'] = entry_id
                params[f'value{j}'] = value_bytes
                params[f'ts{j}'] = ts
            
            # 构建批量插入 SQL - 使用 VALUES 子句批量插入
            values_str = ", ".join(values_list)
            query = f"INSERT INTO {table_name} (id, value, ts) VALUES {values_str}"
            
            try:
                # 直接执行 SQL，不使用事务包装
                tclient.client.sqlExec(query, params)
                success_count += current_batch
            except Exception as e:
                error_str = str(e)
                # 如果是事务冲突，短暂等待后重试一次
                if "tx read conflict" in error_str or "tx write conflict" in error_str:
                    time.sleep(0.01)  # 短暂等待
                    try:
                        tclient.client.sqlExec(query, params)
                        success_count += current_batch
                    except:
                        failure_count += current_batch
                else:
                    failure_count += current_batch
        
        return success_count, failure_count
    
    def write_worker(self, worker_id: int, entries_per_worker: int, 
                    value_length: int, table_name: str, batch_size: int = 100):
        """
        写入工作线程 - 每个线程使用独立连接
        
        关键优化：
        1. 每个 worker 创建独立连接，避免连接竞争
        2. 使用批量插入减少事务提交次数
        3. 最小化重试，快速失败
        """
        try:
            client = self.create_client()
            tclient = toumingClient(client)
        except Exception as e:
            print(f"Worker {worker_id}: 连接失败: {e}")
            return [], entries_per_worker
        
        start_id = worker_id * entries_per_worker + 1
        latencies = []
        
        try:
            # 使用批量插入
            start_time = time.time()
            success_count, failure_count = self.batch_insert(
                tclient, table_name, start_id, entries_per_worker, value_length, batch_size
            )
            elapsed = time.time() - start_time
            
            # 计算平均延迟（批量插入的总时间除以批次数量）
            batch_count = (entries_per_worker + batch_size - 1) // batch_size
            avg_latency_per_batch = elapsed / batch_count if batch_count > 0 else 0
            avg_latency_per_entry = avg_latency_per_batch / batch_size if batch_size > 0 else 0
            
            # 为每个成功插入记录延迟（估算）
            latencies = [avg_latency_per_entry] * success_count
            
        except Exception as e:
            print(f"Worker {worker_id}: 写入失败: {e}")
            failure_count = entries_per_worker
        finally:
            try:
                client.closeSession()
            except:
                pass
        
        return latencies, failure_count
    
    def read_worker(self, worker_id: int, reads_per_worker: int, 
                   max_id: int, table_name: str):
        """读取工作线程"""
        try:
            client = self.create_client()
            tclient = toumingClient(client)
        except Exception as e:
            print(f"Read worker {worker_id}: 连接失败: {e}")
            return [], reads_per_worker
        
        latencies = []
        failure_count = 0
        
        try:
            for i in range(reads_per_worker):
                read_id = random.randint(1, max_id)
                
                start_time = time.time()
                try:
                    result = tclient.simpleSelect(
                        table_name,
                        ['*'],
                        {},
                        f"id = {read_id}"
                    )
                    elapsed = time.time() - start_time
                    latencies.append(elapsed)
                except:
                    failure_count += 1
        finally:
            try:
                client.closeSession()
            except:
                pass
        
        return latencies, failure_count
    
    def benchmark_write(self, total_entries: int = 1_000_000,
                       num_workers: int = 20,
                       value_length: int = 32,
                       batch_size: int = 100) -> Dict:
        """写入基准测试"""
        table_name = f"benchmark_entries_{int(time.time())}"
        print(f"创建测试表: {table_name}")
        self.setup_table(table_name)
        print(f"✓ 测试表创建成功")
        
        entries_per_worker = total_entries // num_workers
        
        print(f"\n开始写入测试:")
        print(f"  总记录数: {total_entries:,}")
        print(f"  并发线程数: {num_workers}")
        print(f"  每线程记录数: {entries_per_worker:,}")
        print(f"  批量大小: {batch_size}")
        print(f"  值长度: {value_length} 字节")
        
        all_latencies = []
        total_failures = 0
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = []
            for i in range(num_workers):
                future = executor.submit(
                    self.write_worker,
                    i, entries_per_worker, value_length, table_name, batch_size
                )
                futures.append(future)
            
            completed = 0
            for future in as_completed(futures):
                latencies, failures = future.result()
                all_latencies.extend(latencies)
                total_failures += failures
                completed += 1
                if completed % 5 == 0:
                    print(f"  进度: {completed}/{num_workers} 线程完成")
        
        total_time = time.time() - start_time
        total_successes = len(all_latencies)
        
        # 计算统计信息
        if all_latencies:
            throughput = total_successes / total_time
            avg_latency = statistics.mean(all_latencies) * 1000
            p95_latency = statistics.quantiles(all_latencies, n=20)[18] * 1000 if len(all_latencies) > 20 else max(all_latencies) * 1000
            p99_latency = statistics.quantiles(all_latencies, n=100)[98] * 1000 if len(all_latencies) > 100 else max(all_latencies) * 1000
        else:
            throughput = avg_latency = p95_latency = p99_latency = 0
        
        result = {
            'test_type': 'write',
            'total_entries': total_entries,
            'successful_entries': total_successes,
            'failed_entries': total_failures,
            'total_time_sec': total_time,
            'throughput_entries_per_sec': throughput,
            'throughput_million_per_sec': throughput / 1_000_000,
            'latency_avg_ms': avg_latency,
            'latency_p95_ms': p95_latency,
            'latency_p99_ms': p99_latency,
        }
        
        print(f"\n测试结果:")
        print(f"  总耗时: {total_time:.2f} 秒")
        print(f"  成功写入: {total_successes:,}")
        print(f"  失败写入: {total_failures:,}")
        print(f"  吞吐量: {throughput:,.2f} entries/sec")
        print(f"  吞吐量: {throughput / 1_000_000:.3f} M entries/sec")
        print(f"  平均延迟: {avg_latency:.2f} ms")
        print(f"  P95延迟: {p95_latency:.2f} ms")
        print(f"  P99延迟: {p99_latency:.2f} ms")
        
        # 与官方数据对比
        official_write = 1_200_000
        if throughput > 0:
            ratio = (throughput / official_write) * 100
            print(f"\n与官方数据对比:")
            print(f"  官方单节点写入: 1.2M entries/s")
            print(f"  本次测试结果: {throughput / 1_000_000:.3f}M entries/s")
            print(f"  性能比例: {ratio:.1f}%")
        
        return result
    
    def benchmark_read(self, total_reads: int = 1_000_000,
                      num_workers: int = 20,
                      max_id: int = 1_000_000) -> Dict:
        """读取基准测试"""
        table_name = f"benchmark_entries_{int(time.time())}"
        reads_per_worker = total_reads // num_workers
        
        print(f"\n开始读取测试:")
        print(f"  总读取数: {total_reads:,}")
        print(f"  并发线程数: {num_workers}")
        
        all_latencies = []
        total_failures = 0
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = []
            for i in range(num_workers):
                future = executor.submit(
                    self.read_worker,
                    i, reads_per_worker, max_id, table_name
                )
                futures.append(future)
            
            for future in as_completed(futures):
                latencies, failures = future.result()
                all_latencies.extend(latencies)
                total_failures += failures
        
        total_time = time.time() - start_time
        total_successes = len(all_latencies)
        
        if all_latencies:
            throughput = total_successes / total_time
            avg_latency = statistics.mean(all_latencies) * 1000
            p95_latency = statistics.quantiles(all_latencies, n=20)[18] * 1000 if len(all_latencies) > 20 else max(all_latencies) * 1000
        else:
            throughput = avg_latency = p95_latency = 0
        
        result = {
            'test_type': 'read',
            'total_reads': total_reads,
            'successful_reads': total_successes,
            'failed_reads': total_failures,
            'total_time_sec': total_time,
            'throughput_entries_per_sec': throughput,
            'throughput_million_per_sec': throughput / 1_000_000,
            'latency_avg_ms': avg_latency,
            'latency_p95_ms': p95_latency,
        }
        
        print(f"\n测试结果:")
        print(f"  总耗时: {total_time:.2f} 秒")
        print(f"  成功读取: {total_successes:,}")
        print(f"  失败读取: {total_failures:,}")
        print(f"  吞吐量: {throughput:,.2f} entries/sec")
        print(f"  吞吐量: {throughput / 1_000_000:.3f} M entries/sec")
        print(f"  平均延迟: {avg_latency:.2f} ms")
        
        return result


def main():
    parser = argparse.ArgumentParser(description='优化的 immudb 性能测试工具')
    parser.add_argument('--host', default='127.0.0.1', help='immudb 地址')
    parser.add_argument('--port', type=int, default=3325, help='immudb 端口')
    parser.add_argument('--username', default='immudb', help='用户名')
    parser.add_argument('--password', default='immudb', help='密码')
    parser.add_argument('--database', default='defaultdb', help='数据库名')
    parser.add_argument('--workers', type=int, default=20, help='并发线程数')
    parser.add_argument('--entries', type=int, default=1_000_000, help='总记录数')
    parser.add_argument('--value-length', type=int, default=32, help='值长度（字节）')
    parser.add_argument('--batch-size', type=int, default=100, help='批量插入大小')
    parser.add_argument('--test', choices=['write', 'read', 'both'], default='write', help='测试类型')
    
    args = parser.parse_args()
    
    benchmark = OptimizedBenchmark(
        host=args.host,
        port=args.port,
        username=args.username,
        password=args.password,
        database=args.database
    )
    
    print("=" * 60)
    print("immudb 优化性能测试")
    print("=" * 60)
    print(f"Host: {args.host}:{args.port}")
    print(f"Database: {args.database}")
    print(f"Workers: {args.workers}")
    print(f"Entries: {args.entries:,}")
    print("=" * 60)
    
    results = {}
    
    if args.test in ['write', 'both']:
        results['write'] = benchmark.benchmark_write(
            total_entries=args.entries,
            num_workers=args.workers,
            value_length=args.value_length,
            batch_size=args.batch_size
        )
    
    if args.test in ['read', 'both']:
        results['read'] = benchmark.benchmark_read(
            total_reads=args.entries,
            num_workers=args.workers,
            max_id=args.entries
        )
    
    # 保存结果
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"benchmark_result_{timestamp}.json"
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n测试结果已保存: {filename}")


if __name__ == '__main__':
    main()

