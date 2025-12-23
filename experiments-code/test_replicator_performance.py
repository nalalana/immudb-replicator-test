"""
replicator 性能测试脚本
测试 immudb replicator 工具的复制性能和正确性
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


class ReplicatorPerformanceTest:
    """Replicator 性能测试类"""
    
    def __init__(self, 
                 primary_host: str = "127.0.0.1",
                 primary_port: int = 3325,
                 replica_host: str = "127.0.0.1",
                 replica_port: int = 3323,
                 username: str = "immudb",
                 password: str = "240423",
                 database: str = "primarydb"):
        """
        初始化测试配置
        
        Args:
            primary_host: Primary 节点地址
            primary_port: Primary 节点端口
            replica_host: Replica 节点地址
            replica_port: Replica 节点端口
            username: 用户名
            password: 密码
            database: 数据库名
        """
        self.primary_host = primary_host
        self.primary_port = primary_port
        self.replica_host = replica_host
        self.replica_port = replica_port
        self.username = username
        self.password = password
        self.database = database
        
        self.primary_client = None
        self.replica_client = None
        self.primary_tclient = None
        self.replica_tclient = None
        
        # 日志文件
        self.log_file = None
        self.log_filename = None
    
    def _log(self, message: str, end: str = '\n'):
        """
        写入日志文件
        
        Args:
            message: 日志消息
            end: 行结束符
        """
        if self.log_file:
            self.log_file.write(str(message) + end)
            self.log_file.flush()  # 立即刷新到文件
    
    def open_log_file(self, filename: str = None):
        """
        打开日志文件
        
        Args:
            filename: 日志文件名，如果为 None 则自动生成
        """
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"replicator_test_log_{timestamp}.txt"
        
        self.log_filename = filename
        self.log_file = open(filename, 'w', encoding='utf-8')
        self._log(f"测试日志文件: {filename}")
        self._log(f"创建时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self._log("=" * 60)
    
    def close_log_file(self):
        """关闭日志文件"""
        if self.log_file:
            self._log("=" * 60)
            self._log(f"日志结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            self.log_file.close()
            self.log_file = None
        
    def connect(self):
        """连接到 Primary 和 Replica"""
        self._log("正在连接 Primary 和 Replica...")
        
        # 连接 Primary
        try:
            self.primary_client = ImmudbClient(f"{self.primary_host}:{self.primary_port}")
            self.primary_client.login(self.username, self.password)
            self.primary_client.useDatabase(self.database.encode('utf-8'))
            self.primary_tclient = toumingClient(self.primary_client)
            self._log(f"✓ Primary 连接成功 ({self.primary_host}:{self.primary_port})")
        except Exception as e:
            self._log(f"✗ Primary 连接失败: {e}")
            raise
        
        # 连接 Replica
        try:
            self.replica_client = ImmudbClient(f"{self.replica_host}:{self.replica_port}")
            self.replica_client.login(self.username, self.password)
            self.replica_client.useDatabase(self.database.encode('utf-8'))
            self.replica_tclient = toumingClient(self.replica_client)
            self._log(f"✓ Replica 连接成功 ({self.replica_host}:{self.replica_port})")
        except Exception as e:
            self._log(f"✗ Replica 连接失败: {e}")
            raise
    
    def close(self):
        """关闭连接"""
        if self.primary_client:
            try:
                self.primary_client.closeSession()
            except:
                pass
        if self.replica_client:
            try:
                self.replica_client.closeSession()
            except:
                pass
    
    def setup_test_table(self, table_name: str = "perf_test"):
        """创建测试表"""
        self._log(f"创建测试表: {table_name}")
        try:
            # 在 Primary 上创建表
            self.primary_tclient.createTestTable(
                table_name,
                "id INTEGER AUTO_INCREMENT PRIMARY KEY",
                "key_name VARCHAR(255)",
                "value_data VARCHAR(1000)",
                "timestamp INTEGER",
                "batch_id INTEGER"
            )
            self._log(f"✓ 测试表创建成功: {table_name}")
            return table_name
        except Exception as e:
            self._log(f"✗ 创建测试表失败: {e}")
            raise
    
    def write_single(self, table_name: str, key: str, value: str, batch_id: int = 0) -> float:
        """
        写入单条记录到 Primary
        
        Returns:
            写入耗时（秒）
        """
        start_time = time.time()
        try:
            self.primary_tclient.insertToTable(
                table_name,
                fields=["key_name", "value_data", "timestamp", "batch_id"],
                values=["@key_name", "@value_data", "@timestamp", "@batch_id"],
                params={
                    'key_name': key,
                    'value_data': value,
                    'timestamp': int(time.time()),
                    'batch_id': batch_id
                }
            )
            elapsed = time.time() - start_time
            return elapsed
        except Exception as e:
            self._log(f"写入失败: {e}")
            return -1
    
    def write_batch(self, table_name: str, count: int, batch_id: int = 0) -> List[float]:
        """
        批量写入记录到 Primary
        
        Args:
            table_name: 表名
            count: 写入数量
            batch_id: 批次ID
            
        Returns:
            每次写入的耗时列表
        """
        latencies = []
        for i in range(count):
            key = f"key_{batch_id}_{i}"
            value = f"value_{batch_id}_{i}_{'x' * 100}"  # 100字符的测试数据
            latency = self.write_single(table_name, key, value, batch_id)
            if latency > 0:
                latencies.append(latency)
        return latencies
    
    def verify_replication(self, table_name: str, expected_count: int, max_wait: int = 120, replicator_delay: int = 30) -> Tuple[bool, float]:
        """
        验证数据是否已复制到 Replica
        
        Args:
            table_name: 表名
            expected_count: 期望的记录数
            max_wait: 最大等待时间（秒）
            replicator_delay: Replicator 延迟时间（秒），如果设置了 DELAY 参数
            
        Returns:
            (是否成功, 等待时间)
        """
        # 如果设置了 replicator delay，先等待延迟时间
        if replicator_delay > 0:
            self._log(f"⚠ 注意: Replicator 设置了 DELAY={replicator_delay}，数据复制将在写入完成后延迟 {replicator_delay} 秒开始")
            time.sleep(replicator_delay)
        
        start_time = time.time()
        last_count = 0
        while time.time() - start_time < max_wait:
            try:
                count = self.replica_tclient.getTableCount(table_name)
                if count >= expected_count:
                    elapsed = time.time() - start_time
                    if replicator_delay > 0:
                        actual_replication_time = elapsed
                        self._log(f"  实际复制时间: {actual_replication_time:.2f}秒 (扣除 {replicator_delay} 秒延迟)")
                    return True, elapsed
                elif count != last_count:
                    # 显示进度
                    elapsed = time.time() - start_time
                    self._log(f"  等待中... (已等待 {elapsed:.0f} 秒, 当前记录数: {count}/{expected_count})")
                    last_count = count
            except Exception as e:
                # 表可能还不存在，继续等待
                pass
            time.sleep(1)
        
        elapsed = time.time() - start_time
        return False, elapsed
    
    def read_from_replica(self, table_name: str, key: str) -> bool:
        """从 Replica 读取数据"""
        try:
            result = self.replica_tclient.simpleSelect(
                table_name,
                ['*'],
                {},
                f"key_name = '{key}'"
            )
            return len(result) > 0
        except Exception as e:
            self._log(f"从 Replica 读取失败: {e}")
            return False
    
    def concurrent_write_test(self, 
                             table_name: str,
                             total_writes: int,
                             num_threads: int,
                             batch_size: int = 100) -> Dict:
        """
        并发写入测试
        
        Args:
            table_name: 表名
            total_writes: 总写入数
            num_threads: 线程数
            batch_size: 每批写入数
            
        Returns:
            测试结果字典
        """
        self._log(f"\n开始并发写入测试:")
        self._log(f"  总写入数: {total_writes}")
        self._log(f"  线程数: {num_threads}")
        self._log(f"  批大小: {batch_size}")
        
        all_latencies = []
        all_retries = []
        total_failures = 0
        start_time = time.time()
        
        def write_worker(worker_id: int, writes_per_worker: int):
            """
            工作线程 - 每个线程创建独立的客户端连接（避免事务冲突）
            参考官方 stress_tool_sql.go：虽然共享 engine，但每个操作使用独立的上下文
            """
            # 为每个线程创建独立的客户端连接
            try:
                worker_client = ImmudbClient(f"{self.primary_host}:{self.primary_port}")
                worker_client.login(self.username, self.password)
                worker_client.useDatabase(self.database.encode('utf-8'))
                worker_tclient = toumingClient(worker_client)
            except Exception as e:
                self._log(f"工作线程 {worker_id} 连接失败: {e}")
                return []
            
            worker_latencies = []
            worker_retries = 0
            worker_failures = 0
            try:
                for i in range(writes_per_worker):
                    key = f"key_{worker_id}_{i}"
                    value = f"value_{worker_id}_{i}_{'x' * 100}"
                    
                    # 使用独立连接的写入方法
                    start_time = time.time()
                    try:
                        worker_tclient.insertToTable(
                            table_name,
                            fields=["key_name", "value_data", "timestamp", "batch_id"],
                            values=["@key_name", "@value_data", "@timestamp", "@batch_id"],
                            params={
                                'key_name': key,
                                'value_data': value,
                                'timestamp': int(time.time()),
                                'batch_id': worker_id
                            }
                        )
                        elapsed = time.time() - start_time
                        worker_latencies.append(elapsed)
                    except Exception as e:
                        # 记录错误但不中断整个测试
                        error_str = str(e)
                        if "tx read conflict" in error_str or "tx write conflict" in error_str:
                            # 事务冲突：短暂等待后重试一次
                            time.sleep(0.01)
                            try:
                                start_time = time.time()
                                worker_tclient.insertToTable(
                                    table_name,
                                    fields=["key_name", "value_data", "timestamp", "batch_id"],
                                    values=["@key_name", "@value_data", "@timestamp", "@batch_id"],
                                    params={
                                        'key_name': key,
                                        'value_data': value,
                                        'timestamp': int(time.time()),
                                        'batch_id': worker_id
                                    }
                                )
                                elapsed = time.time() - start_time
                                worker_latencies.append(elapsed)
                                worker_retries += 1
                            except:
                                # 重试失败，记录失败
                                worker_failures += 1
                        else:
                            # 其他错误，记录失败
                            worker_failures += 1
                            if worker_id == 0 and i < 5:  # 只记录前几个错误，避免日志过多
                                self._log(f"工作线程 {worker_id} 写入失败: {error_str[:100]}")
            finally:
                # 关闭连接
                try:
                    worker_client.closeSession()
                except:
                    pass
            
            return worker_latencies, worker_retries, worker_failures
        
        # 使用线程池执行并发写入
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            writes_per_thread = total_writes // num_threads
            futures = []
            
            for i in range(num_threads):
                future = executor.submit(write_worker, i, writes_per_thread)
                futures.append(future)
            
            # 收集结果
            for future in as_completed(futures):
                latencies, retries, failures = future.result()
                all_latencies.extend(latencies)
                all_retries.append(retries)
                total_failures += failures
        
        total_time = time.time() - start_time
        successful_writes = len(all_latencies)
        total_retries = sum(all_retries)
        
        # 计算统计信息
        if all_latencies:
            avg_latency = statistics.mean(all_latencies)
            median_latency = statistics.median(all_latencies)
            p95_latency = statistics.quantiles(all_latencies, n=20)[18] if len(all_latencies) > 20 else max(all_latencies)
            p99_latency = statistics.quantiles(all_latencies, n=100)[98] if len(all_latencies) > 100 else max(all_latencies)
            min_latency = min(all_latencies)
            max_latency = max(all_latencies)
            throughput = successful_writes / total_time
        else:
            avg_latency = median_latency = p95_latency = p99_latency = min_latency = max_latency = 0
            throughput = 0
        
        result = {
            'total_writes': total_writes,
            'successful_writes': successful_writes,
            'failed_writes': total_failures,
            'retry_count': total_retries,
            'total_time': total_time,
            'throughput_ops_per_sec': throughput,
            'latency_avg_ms': avg_latency * 1000,
            'latency_median_ms': median_latency * 1000,
            'latency_p95_ms': p95_latency * 1000,
            'latency_p99_ms': p99_latency * 1000,
            'latency_min_ms': min_latency * 1000,
            'latency_max_ms': max_latency * 1000,
            'num_threads': num_threads
        }
        
        if total_retries > 0:
            self._log(f"  重试次数: {total_retries}")
        if total_failures > 0:
            self._log(f"  失败次数: {total_failures}")
        
        return result
    
    def run_full_test(self, 
                    table_name: str = "perf_test",
                    test_configs: List[Dict] = None) -> Dict:
        """
        运行完整性能测试套件
        
        Args:
            table_name: 测试表名
            test_configs: 测试配置列表，每个配置包含 total_writes, num_threads, batch_size
            
        Returns:
            完整测试结果
        """
        if test_configs is None:
            # 默认测试配置
            test_configs = [
                {'total_writes': 1000, 'num_threads': 1, 'batch_size': 100},
                {'total_writes': 1000, 'num_threads': 2, 'batch_size': 100},
                {'total_writes': 1000, 'num_threads': 4, 'batch_size': 100},
                {'total_writes': 1000, 'num_threads': 8, 'batch_size': 100},
            ]
        
        self._log("=" * 60)
        self._log("Replicator 性能测试套件")
        self._log("=" * 60)
        self._log(f"测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self._log(f"Primary: {self.primary_host}:{self.primary_port}")
        self._log(f"Replica: {self.replica_host}:{self.replica_port}")
        self._log("=" * 60)
        
        # 连接
        self.connect()
        all_results = []
        
        # 运行每个测试配置
        for i, config in enumerate(test_configs, 1):
            current_table_name = f"{table_name}_{i}_{int(time.time())}"
            self._log(f"\n{'=' * 60}")
            self._log(f"测试 {i}/{len(test_configs)}")
            self._log(f"{'=' * 60}")
            self._log(f"本轮测试表: {current_table_name}")
            
            # 为本轮创建独立测试表，避免历史数据影响
            self.setup_test_table(current_table_name)
            
            # 并发写入测试
            write_result = self.concurrent_write_test(
                current_table_name,
                config['total_writes'],
                config['num_threads'],
                config.get('batch_size', 100)
            )
            
            # 验证复制（考虑 replicator delay）
            self._log(f"\n验证数据复制...")
            replication_success, replication_time = self.verify_replication(
                current_table_name,
                config['total_writes'],
                max_wait=180,  # 最多等待3分钟（考虑 DELAY=30 的情况）
                replicator_delay=30  # 如果 replicator 设置了 DELAY=30
            )
            
            if replication_success:
                self._log(f"✓ 数据复制成功 (等待时间: {replication_time:.2f}秒)")
            else:
                self._log(f"✗ 数据复制超时 (等待时间: {replication_time:.2f}秒)")
                self._log(f"  提示: 如果 replicator 设置了 DELAY=30，数据复制可能需要更长时间")
                try:
                    current_count = self.replica_tclient.getTableCount(table_name)
                    self._log(f"  当前 Replica 记录数: {current_count}/{config['total_writes']}")
                except:
                    pass
            
            # 验证数据正确性（随机采样）
            self._log(f"验证数据正确性...")
            sample_keys = [f"key_{j}_0" for j in range(min(10, config['num_threads']))]
            correct_count = 0
            for key in sample_keys:
                if self.read_from_replica(current_table_name, key):
                    correct_count += 1
            
            self._log(f"✓ 数据正确性: {correct_count}/{len(sample_keys)} 个样本验证通过")
            
            # 合并结果
            test_result = {
                **write_result,
                'replication_success': replication_success,
                'replication_time_sec': replication_time,
                'data_correctness': f"{correct_count}/{len(sample_keys)}",
                'table_name': current_table_name,
                'test_config': config
            }
            all_results.append(test_result)
            
            # 打印结果摘要
            self._log(f"\n测试结果摘要:")
            self._log(f"  吞吐量: {write_result['throughput_ops_per_sec']:.2f} ops/sec")
            self._log(f"  平均延迟: {write_result['latency_avg_ms']:.2f} ms")
            self._log(f"  P95延迟: {write_result['latency_p95_ms']:.2f} ms")
            self._log(f"  复制时间: {replication_time:.2f} sec")
            
            # 等待一段时间再进行下一个测试
            if i < len(test_configs):
                self._log(f"\n等待 5 秒后进行下一个测试...")
                time.sleep(5)
        
        # 关闭连接
        self.close()
        
        # 生成最终报告
        final_report = {
            'test_timestamp': datetime.now().isoformat(),
            'primary': f"{self.primary_host}:{self.primary_port}",
            'replica': f"{self.replica_host}:{self.replica_port}",
            'database': self.database,
            'test_results': all_results,
            'summary': {
                'total_tests': len(all_results),
                'avg_throughput': statistics.mean([r['throughput_ops_per_sec'] for r in all_results]),
                'avg_latency': statistics.mean([r['latency_avg_ms'] for r in all_results]),
                'replication_success_rate': sum(1 for r in all_results if r['replication_success']) / len(all_results) * 100
            }
        }
        
        return final_report
    
    def save_report(self, report: Dict, filename: str = None):
        """保存测试报告到文件"""
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"replicator_performance_report_{timestamp}.json"
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        
        self._log(f"\n测试报告已保存: {filename}")
        return filename
    
    def print_report(self, report: Dict):
        """打印测试报告到日志文件"""
        self._log("\n" + "=" * 60)
        self._log("最终测试报告")
        self._log("=" * 60)
        self._log(f"测试时间: {report['test_timestamp']}")
        self._log(f"Primary: {report['primary']}")
        self._log(f"Replica: {report['replica']}")
        self._log(f"数据库: {report['database']}")
        self._log("\n汇总统计:")
        summary = report['summary']
        self._log(f"  总测试数: {summary['total_tests']}")
        self._log(f"  平均吞吐量: {summary['avg_throughput']:.2f} ops/sec")
        self._log(f"  平均延迟: {summary['avg_latency']:.2f} ms")
        self._log(f"  复制成功率: {summary['replication_success_rate']:.1f}%")
        
        self._log("\n详细结果:")
        for i, result in enumerate(report['test_results'], 1):
            self._log(f"\n测试 {i}:")
            self._log(f"  配置: {result['test_config']}")
            self._log(f"  吞吐量: {result['throughput_ops_per_sec']:.2f} ops/sec")
            self._log(f"  平均延迟: {result['latency_avg_ms']:.2f} ms")
            self._log(f"  P95延迟: {result['latency_p95_ms']:.2f} ms")
            self._log(f"  复制状态: {'✓ 成功' if result['replication_success'] else '✗ 失败'}")
            self._log(f"  复制时间: {result['replication_time_sec']:.2f} sec")
            self._log(f"  数据正确性: {result['data_correctness']}")


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Replicator 性能测试工具')
    parser.add_argument('--primary-host', default='127.0.0.1', help='Primary 节点地址')
    parser.add_argument('--primary-port', type=int, default=3325, help='Primary 节点端口')
    parser.add_argument('--replica-host', default='127.0.0.1', help='Replica 节点地址')
    parser.add_argument('--replica-port', type=int, default=3323, help='Replica 节点端口')
    parser.add_argument('--username', default='immudb', help='用户名')
    parser.add_argument('--password', default='240423', help='密码')
    parser.add_argument('--database', default='primarydb', help='数据库名')
    parser.add_argument('--writes', type=int, default=1000, help='总写入数')
    parser.add_argument('--threads', type=int, default=10, help='并发线程数')
    parser.add_argument('--output', help='输出报告文件名')
    parser.add_argument('--log-file', help='日志文件名（默认自动生成）')
    
    args = parser.parse_args()
    
    # 创建测试实例
    tester = ReplicatorPerformanceTest(
        primary_host=args.primary_host,
        primary_port=args.primary_port,
        replica_host=args.replica_host,
        replica_port=args.replica_port,
        username=args.username,
        password=args.password,
        database=args.database
    )
    
    # 打开日志文件
    tester.open_log_file(args.log_file)
    
    # 运行测试
    try:
        report = tester.run_full_test()
        tester.print_report(report)
        tester.save_report(report, args.output)
        # 在日志中记录报告文件位置
        if args.output:
            tester._log(f"\n测试报告 JSON 文件: {args.output}")
        else:
            tester._log(f"\n测试报告 JSON 文件: replicator_performance_report_*.json")
    except KeyboardInterrupt:
        tester._log("\n测试被用户中断")
    except Exception as e:
        tester._log(f"\n测试失败: {e}")
        import traceback
        tester._log(traceback.format_exc())
    finally:
        tester.close()
        tester.close_log_file()
        # 只在最后输出日志文件位置到命令行
        if tester.log_filename:
            print(f"测试日志已保存到: {tester.log_filename}")


if __name__ == '__main__':
    main()

