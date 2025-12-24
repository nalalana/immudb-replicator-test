"""
immudb 高性能基准测试脚本
用于复现官方性能数据（1.2M entries/s）
参考官方 stress_tool_sql.go 的实现方式
"""
import time
import statistics
from typing import List, Dict, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from immudb.client import ImmudbClient
from immudbIO.client import toumingClient
import json
from datetime import datetime
import sys


class HighPerformanceBenchmark:
    """高性能基准测试类 - 模拟官方 stress_tool"""
    
    def __init__(self, 
                 host: str = "127.0.0.1",
                 port: int = 3325,
                 username: str = "immudb",
                 password: str = "immudb",
                 password: str = "immudb",
                 database: str = "defaultdb"):
        """
        初始化测试配置
        
        Args:
            host: immudb 地址
            port: immudb 端口
            username: 用户名
            password: 密码
            database: 数据库名
        """
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.database = database
        
        self.log_file = None
        self.log_filename = None
    
    def _log(self, message: str, end: str = '\n'):
        """写入日志文件"""
        if self.log_file:
            self.log_file.write(str(message) + end)
            self.log_file.flush()
        print(message)  # 同时输出到控制台
    
    def open_log_file(self, filename: str = None):
        """打开日志文件"""
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"benchmark_high_performance_{timestamp}.txt"
        
        self.log_filename = filename
        self.log_file = open(filename, 'w', encoding='utf-8')
        self._log(f"高性能基准测试日志: {filename}")
        self._log(f"创建时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self._log("=" * 60)
    
    def close_log_file(self):
        """关闭日志文件"""
        if self.log_file:
            self._log("=" * 60)
            self._log(f"日志结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            self.log_file.close()
            self.log_file = None
    
    def setup_test_table(self, table_name: str = "benchmark_entries"):
        """创建测试表（参考官方 stress_tool_sql.go）"""
        table_name = "benchmark_entries_" + str(int(time.time()))
        self._log(f"创建测试表: {table_name}")
        try:
            client = ImmudbClient(f"{self.host}:{self.port}")
            client.login(self.username, self.password)
            client.useDatabase(self.database.encode('utf-8'))
            tclient = toumingClient(client)
            
            # 参考官方：CREATE TABLE entries (id INTEGER, value BLOB, ts INTEGER, PRIMARY KEY id)
            tclient.createTestTable(
                table_name,
                "id INTEGER PRIMARY KEY",
                "value BLOB",
                "ts INTEGER"
            )
            # 尝试关闭会话，如果失败则忽略（连接会在方法结束时自动关闭）
            try:
                client.closeSession()
            except:
                pass
            self._log(f"✓ 测试表创建成功: {table_name}")
            return table_name
        except Exception as e:
            self._log(f"✗ 创建测试表失败: {e}")
            raise
    
    def write_worker_kv(self, 
                       worker_id: int, 
                       entries_per_worker: int,
                       value_length: int = 32,
                       table_name: str = "benchmark_entries") -> Tuple[List[float], int, int]:
        """
        工作线程 - Key-Value 写入（参考官方 stress_tool）
        
        Args:
            worker_id: 工作线程ID
            entries_per_worker: 每个线程写入的记录数
            value_length: 值长度（字节）
            table_name: 表名
            
        Returns:
            (延迟列表, 成功数, 失败数)
        """
        # 为每个线程创建独立连接
        try:
            client = ImmudbClient(f"{self.host}:{self.port}")
            client.login(self.username, self.password)
            client.useDatabase(self.database.encode('utf-8'))
            tclient = toumingClient(client)
        except Exception as e:
            self._log(f"工作线程 {worker_id} 连接失败: {e}")
            return [], 0, entries_per_worker
        
        latencies = []
        successes = 0
        failures = 0
        start_id = worker_id * entries_per_worker + 1
        
        try:
            for i in range(entries_per_worker):
                entry_id = start_id + i
                # 生成随机值（参考官方：rand.Read(v)）
                import random
                value_bytes = bytes([random.randint(0, 255) for _ in range(value_length)])
                
                start_time = time.time()
                try:
                    # 使用 Key-Value 方式写入（更高效）
                    # 参考官方：INSERT INTO entries (id, value, ts) VALUES (@id, @value, now())
                    tclient.insertToTable(
                        table_name,
                        fields=["id", "value", "ts"],
                        values=["@id", "@value", "@ts"],
                        params={
                            'id': entry_id,
                            'value': value_bytes,
                            'ts': int(time.time())
                        }
                    )
                    elapsed = time.time() - start_time
                    latencies.append(elapsed)
                    successes += 1
                except Exception as e:
                    failures += 1
                    # 不记录每个错误，避免日志过多
                    if failures <= 3:
                        self._log(f"工作线程 {worker_id} 写入失败 (entry {entry_id}): {str(e)[:100]}")
        finally:
            try:
                client.closeSession()
            except:
                pass
        
        return latencies, successes, failures
    
    def benchmark_write(self,
                       total_entries: int = 1_000_000,
                       num_workers: int = 20,
                       value_length: int = 32,
                       table_name: str = "benchmark_entries") -> Dict:
        """
        写入性能基准测试
        
        参考官方 stress_tool_sql.go 的参数：
        - committers: 并发写入线程数
        - kvCount: 每个线程写入的记录数
        - vLen: 值长度
        
        Args:
            total_entries: 总写入记录数
            num_workers: 并发工作线程数
            value_length: 值长度（字节）
            table_name: 表名
            
        Returns:
            测试结果字典
        """
        self._log("\n" + "=" * 60)
        self._log("高性能写入基准测试")
        self._log("=" * 60)
        self._log(f"总记录数: {total_entries:,}")
        self._log(f"并发线程数: {num_workers}")
        self._log(f"每线程记录数: {total_entries // num_workers:,}")
        self._log(f"值长度: {value_length} 字节")
        self._log(f"目标性能: 参考官方 1.2M entries/s")
        self._log("=" * 60)
        
        entries_per_worker = total_entries // num_workers
        all_latencies = []
        total_successes = 0
        total_failures = 0
        
        start_time = time.time()
        
        # 使用线程池执行并发写入
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = []
            for i in range(num_workers):
                future = executor.submit(
                    self.write_worker_kv,
                    i,
                    entries_per_worker,
                    value_length,
                    table_name
                )
                futures.append(future)
            
            # 收集结果
            completed = 0
            for future in as_completed(futures):
                latencies, successes, failures = future.result()
                all_latencies.extend(latencies)
                total_successes += successes
                total_failures += failures
                completed += 1
                if completed % 5 == 0:
                    self._log(f"  进度: {completed}/{num_workers} 线程完成")
        
        total_time = time.time() - start_time
        
        # 计算统计信息
        if all_latencies:
            throughput = total_successes / total_time
            avg_latency = statistics.mean(all_latencies)
            median_latency = statistics.median(all_latencies)
            p95_latency = statistics.quantiles(all_latencies, n=20)[18] if len(all_latencies) > 20 else max(all_latencies)
            p99_latency = statistics.quantiles(all_latencies, n=100)[98] if len(all_latencies) > 100 else max(all_latencies)
            min_latency = min(all_latencies)
            max_latency = max(all_latencies)
        else:
            throughput = avg_latency = median_latency = p95_latency = p99_latency = min_latency = max_latency = 0
        
        result = {
            'test_type': 'write_benchmark',
            'total_entries': total_entries,
            'successful_entries': total_successes,
            'failed_entries': total_failures,
            'success_rate': (total_successes / total_entries * 100) if total_entries > 0 else 0,
            'total_time_sec': total_time,
            'throughput_entries_per_sec': throughput,
            'throughput_million_per_sec': throughput / 1_000_000,
            'num_workers': num_workers,
            'value_length_bytes': value_length,
            'latency_avg_ms': avg_latency * 1000,
            'latency_median_ms': median_latency * 1000,
            'latency_p95_ms': p95_latency * 1000,
            'latency_p99_ms': p99_latency * 1000,
            'latency_min_ms': min_latency * 1000,
            'latency_max_ms': max_latency * 1000
        }
        
        # 输出结果
        self._log("\n" + "=" * 60)
        self._log("测试结果")
        self._log("=" * 60)
        self._log(f"总记录数: {total_entries:,}")
        self._log(f"成功写入: {total_successes:,}")
        self._log(f"失败写入: {total_failures:,}")
        self._log(f"成功率: {result['success_rate']:.2f}%")
        self._log(f"总耗时: {total_time:.2f} 秒")
        self._log(f"吞吐量: {throughput:,.2f} entries/sec")
        self._log(f"吞吐量: {throughput / 1_000_000:.3f} M entries/sec")
        self._log(f"平均延迟: {avg_latency * 1000:.2f} ms")
        self._log(f"P95延迟: {p95_latency * 1000:.2f} ms")
        self._log(f"P99延迟: {p99_latency * 1000:.2f} ms")
        
        # 与官方数据对比
        self._log("\n" + "=" * 60)
        self._log("与官方数据对比")
        self._log("=" * 60)
        official_write = 1_200_000  # 1.2M entries/s
        if throughput > 0:
            ratio = (throughput / official_write) * 100
            self._log(f"官方单节点写入: 1.2M entries/s")
            self._log(f"本次测试结果: {throughput / 1_000_000:.3f}M entries/s")
            self._log(f"性能比例: {ratio:.1f}%")
            if ratio >= 80:
                self._log("✓ 性能接近官方数据")
            elif ratio >= 50:
                self._log("⚠ 性能约为官方数据的 50-80%")
            else:
                self._log("✗ 性能低于官方数据，可能原因：")
                self._log("  - 硬件配置不同（CPU、内存、磁盘）")
                self._log("  - 网络延迟（Docker 环境）")
                self._log("  - 测试方式不同（批量 vs 单条）")
                self._log("  - immudb 配置参数未优化")
        
        return result
    
    def read_worker(self,
                   worker_id: int,
                   reads_per_worker: int,
                   max_id: int,
                   table_name: str = "benchmark_entries") -> Tuple[List[float], int, int]:
        """
        工作线程 - 读取测试
        
        Args:
            worker_id: 工作线程ID
            reads_per_worker: 每个线程读取次数
            max_id: 最大ID（用于随机读取）
            table_name: 表名
            
        Returns:
            (延迟列表, 成功数, 失败数)
        """
        try:
            client = ImmudbClient(f"{self.host}:{self.port}")
            client.login(self.username, self.password)
            client.useDatabase(self.database.encode('utf-8'))
            tclient = toumingClient(client)
        except Exception as e:
            self._log(f"工作线程 {worker_id} 连接失败: {e}")
            return [], 0, reads_per_worker
        
        latencies = []
        successes = 0
        failures = 0
        import random
        
        try:
            for i in range(reads_per_worker):
                # 随机读取一个ID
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
                    successes += 1
                except Exception as e:
                    failures += 1
        finally:
            try:
                client.closeSession()
            except:
                pass
        
        return latencies, successes, failures
    
    def benchmark_read(self,
                     total_reads: int = 1_000_000,
                     num_workers: int = 20,
                     max_id: int = 1_000_000,
                     table_name: str = "benchmark_entries") -> Dict:
        """
        读取性能基准测试
        
        Args:
            total_reads: 总读取次数
            num_workers: 并发工作线程数
            max_id: 最大ID（用于随机读取）
            table_name: 表名
            
        Returns:
            测试结果字典
        """
        self._log("\n" + "=" * 60)
        self._log("高性能读取基准测试")
        self._log("=" * 60)
        self._log(f"总读取数: {total_reads:,}")
        self._log(f"并发线程数: {num_workers}")
        self._log(f"目标性能: 参考官方 2.5M entries/s")
        self._log("=" * 60)
        
        reads_per_worker = total_reads // num_workers
        all_latencies = []
        total_successes = 0
        total_failures = 0
        
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = []
            for i in range(num_workers):
                future = executor.submit(
                    self.read_worker,
                    i,
                    reads_per_worker,
                    max_id,
                    table_name
                )
                futures.append(future)
            
            completed = 0
            for future in as_completed(futures):
                latencies, successes, failures = future.result()
                all_latencies.extend(latencies)
                total_successes += successes
                total_failures += failures
                completed += 1
                if completed % 5 == 0:
                    self._log(f"  进度: {completed}/{num_workers} 线程完成")
        
        total_time = time.time() - start_time
        
        # 计算统计信息
        if all_latencies:
            throughput = total_successes / total_time
            avg_latency = statistics.mean(all_latencies)
            median_latency = statistics.median(all_latencies)
            p95_latency = statistics.quantiles(all_latencies, n=20)[18] if len(all_latencies) > 20 else max(all_latencies)
            p99_latency = statistics.quantiles(all_latencies, n=100)[98] if len(all_latencies) > 100 else max(all_latencies)
        else:
            throughput = avg_latency = median_latency = p95_latency = p99_latency = 0
        
        result = {
            'test_type': 'read_benchmark',
            'total_reads': total_reads,
            'successful_reads': total_successes,
            'failed_reads': total_failures,
            'success_rate': (total_successes / total_reads * 100) if total_reads > 0 else 0,
            'total_time_sec': total_time,
            'throughput_entries_per_sec': throughput,
            'throughput_million_per_sec': throughput / 1_000_000,
            'num_workers': num_workers,
            'latency_avg_ms': avg_latency * 1000,
            'latency_p95_ms': p95_latency * 1000,
            'latency_p99_ms': p99_latency * 1000
        }
        
        # 输出结果
        self._log("\n" + "=" * 60)
        self._log("测试结果")
        self._log("=" * 60)
        self._log(f"总读取数: {total_reads:,}")
        self._log(f"成功读取: {total_successes:,}")
        self._log(f"失败读取: {total_failures:,}")
        self._log(f"成功率: {result['success_rate']:.2f}%")
        self._log(f"总耗时: {total_time:.2f} 秒")
        self._log(f"吞吐量: {throughput:,.2f} entries/sec")
        self._log(f"吞吐量: {throughput / 1_000_000:.3f} M entries/s")
        self._log(f"平均延迟: {avg_latency * 1000:.2f} ms")
        
        # 与官方数据对比
        self._log("\n" + "=" * 60)
        self._log("与官方数据对比")
        self._log("=" * 60)
        official_read = 2_500_000  # 2.5M entries/s
        if throughput > 0:
            ratio = (throughput / official_read) * 100
            self._log(f"官方单节点读取: 2.5M entries/s")
            self._log(f"本次测试结果: {throughput / 1_000_000:.3f}M entries/s")
            self._log(f"性能比例: {ratio:.1f}%")
        
        return result
    
    def run_full_benchmark(self,
                          write_entries: int = 1_000_000,
                          read_entries: int = 1_000_000,
                          num_workers: int = 20,
                          value_length: int = 32,
                          table_name: str = "benchmark_entries") -> Dict:
        """
        运行完整基准测试（写入 + 读取）
        
        Args:
            write_entries: 写入记录数
            read_entries: 读取次数
            num_workers: 并发线程数
            value_length: 值长度（字节）
            table_name: 表名
            
        Returns:
            完整测试结果
        """
        self._log("=" * 60)
        self._log("immudb 高性能基准测试")
        self._log("=" * 60)
        self._log(f"测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self._log(f"immudb: {self.host}:{self.port}")
        self._log(f"数据库: {self.database}")
        self._log("=" * 60)
        
        # 创建测试表
        self.setup_test_table(table_name)
        
        results = {}
        
        # 写入测试
        if write_entries > 0:
            write_result = self.benchmark_write(
                total_entries=write_entries,
                num_workers=num_workers,
                value_length=value_length,
                table_name=table_name
            )
            results['write'] = write_result
        
        # 读取测试
        if read_entries > 0 and write_entries > 0:
            # 等待写入完成
            self._log("\n等待 2 秒后开始读取测试...")
            time.sleep(2)
            
            read_result = self.benchmark_read(
                total_reads=read_entries,
                num_workers=num_workers,
                max_id=write_entries,
                table_name=table_name
            )
            results['read'] = read_result
        
        return results
    
    def save_report(self, results: Dict, filename: str = None):
        """保存测试报告"""
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"benchmark_report_{timestamp}.json"
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        
        self._log(f"\n测试报告已保存: {filename}")
        return filename


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='immudb 高性能基准测试工具')
    parser.add_argument('--host', default='127.0.0.1', help='immudb 地址')
    parser.add_argument('--port', type=int, default=3325, help='immudb 端口')
    parser.add_argument('--username', default='immudb', help='用户名')
    parser.add_argument('--password', default='immudb', help='密码')
    parser.add_argument('--database', default='primarydb', help='数据库名')
    parser.add_argument('--write-entries', type=int, default=1_000_000, help='写入记录数（默认 100万）')
    parser.add_argument('--read-entries', type=int, default=1_000_000, help='读取次数（默认 100万）')
    parser.add_argument('--workers', type=int, default=20, help='并发线程数（默认 20）')
    parser.add_argument('--value-length', type=int, default=32, help='值长度（字节，默认 32）')
    parser.add_argument('--output', help='输出报告文件名')
    parser.add_argument('--log-file', help='日志文件名')
    
    args = parser.parse_args()
    
    # 创建测试实例
    benchmark = HighPerformanceBenchmark(
        host=args.host,
        port=args.port,
        username=args.username,
        password=args.password,
        database=args.database
    )
    
    # 打开日志文件
    benchmark.open_log_file(args.log_file)
    
    # 运行测试
    try:
        results = benchmark.run_full_benchmark(
            write_entries=args.write_entries,
            read_entries=args.read_entries,
            num_workers=args.workers,
            value_length=args.value_length
        )
        benchmark.save_report(results, args.output)
    except KeyboardInterrupt:
        benchmark._log("\n测试被用户中断")
    except Exception as e:
        benchmark._log(f"\n测试失败: {e}")
        import traceback
        benchmark._log(traceback.format_exc())
    finally:
        benchmark.close_log_file()
        if benchmark.log_filename:
            print(f"\n测试日志已保存到: {benchmark.log_filename}")


if __name__ == '__main__':
    main()

