package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"math/rand"
	"strings"
	"sync"
	"time"

	immudb "github.com/codenotary/immudb/pkg/client"
)

// 测试配置
type Config struct {
	Host     string
	Port     int
	Username string
	Password string
	Database string
	Workers  int
	Entries  int
	ValueLen int
	BatchSize int
}

// 测试结果
type Result struct {
	TotalTime    time.Duration
	SuccessCount int64
	FailureCount int64
	Throughput   float64
	Latencies    []time.Duration
}

// 创建客户端连接
func createClient(host string, port int, username, password, database string) (immudb.ImmuClient, error) {
	opts := immudb.DefaultOptions().
		WithAddress(host).
		WithPort(port)

	client := immudb.NewClient().WithOptions(opts)
	
	ctx := context.Background()
	err := client.OpenSession(ctx, []byte(username), []byte(password), database)
	if err != nil {
		return nil, fmt.Errorf("failed to open session: %w", err)
	}

	return client, nil
}

// 创建测试表
func setupTable(client immudb.ImmuClient, tableName string) error {
	ctx := context.Background()
	
	// 创建表：id INTEGER PRIMARY KEY, value BLOB, ts INTEGER
	query := fmt.Sprintf(`
		CREATE TABLE IF NOT EXISTS %s (
			id INTEGER PRIMARY KEY,
			value BLOB,
			ts INTEGER
		)
	`, tableName)

	_, err := client.SQLExec(ctx, query, nil)
	return err
}

// 批量插入数据（关键：使用批量插入避免事务冲突）
func batchInsert(client immudb.ImmuClient, tableName string, startID, count, valueLen int) (int, error) {
	ctx := context.Background()
	
	// 生成批量插入的 SQL
	// 使用 VALUES 子句批量插入，避免多次事务提交
	batchSize := 100 // 每批插入100条
	successCount := 0
	
	for i := 0; i < count; i += batchSize {
		currentBatch := batchSize
		if i+batchSize > count {
			currentBatch = count - i
		}
		
		// 构建批量插入语句
		values := ""
		params := make(map[string]interface{})
		
		for j := 0; j < currentBatch; j++ {
			id := startID + i + j
			ts := int(time.Now().Unix())
			
			// 生成随机值
			value := make([]byte, valueLen)
			rand.Read(value)
			
			if j > 0 {
				values += ", "
			}
			values += fmt.Sprintf("(@id%d, @value%d, @ts%d)", j, j, j)
			
			params[fmt.Sprintf("id%d", j)] = id
			params[fmt.Sprintf("value%d", j)] = value
			params[fmt.Sprintf("ts%d", j)] = ts
		}
		
		query := fmt.Sprintf("INSERT INTO %s (id, value, ts) VALUES %s", tableName, values)
		
		_, err := client.SQLExec(ctx, query, params)
		if err != nil {
			return successCount, fmt.Errorf("batch insert failed: %w", err)
		}
		
		successCount += currentBatch
	}
	
	return successCount, nil
}

// Worker 函数：每个 worker 使用独立连接
func worker(workerID int, config Config, tableName string, entriesPerWorker int, resultChan chan<- Result) {
	// 为每个 worker 创建独立连接
	client, err := createClient(config.Host, config.Port, config.Username, config.Password, config.Database)
	if err != nil {
		log.Printf("Worker %d: failed to create client: %v", workerID, err)
		resultChan <- Result{FailureCount: int64(entriesPerWorker)}
		return
	}
	defer client.CloseSession(context.Background())

	startID := workerID * entriesPerWorker + 1
	startTime := time.Now()
	
	// 使用批量插入
	successCount, err := batchInsert(client, tableName, startID, entriesPerWorker, config.ValueLen)
	
	elapsed := time.Since(startTime)
	
	if err != nil {
		log.Printf("Worker %d: batch insert failed: %v", workerID, err)
		resultChan <- Result{
			TotalTime:    elapsed,
			SuccessCount: int64(successCount),
			FailureCount: int64(entriesPerWorker - successCount),
		}
		return
	}

	resultChan <- Result{
		TotalTime:    elapsed,
		SuccessCount: int64(successCount),
		FailureCount: 0,
	}
}

// 读取测试
func readWorker(workerID int, config Config, tableName string, readsPerWorker, maxID int, resultChan chan<- Result) {
	client, err := createClient(config.Host, config.Port, config.Username, config.Password, config.Database)
	if err != nil {
		log.Printf("Read worker %d: failed to create client: %v", workerID, err)
		resultChan <- Result{FailureCount: int64(readsPerWorker)}
		return
	}
	defer client.CloseSession(context.Background())

	ctx := context.Background()
	latencies := make([]time.Duration, 0, readsPerWorker)
	successCount := int64(0)
	
	for i := 0; i < readsPerWorker; i++ {
		// 随机读取一个 ID
		readID := rand.Intn(maxID) + 1
		
		startTime := time.Now()
		query := fmt.Sprintf("SELECT * FROM %s WHERE id = @id", tableName)
		params := map[string]interface{}{"id": readID}
		
		_, err := client.SQLQuery(ctx, query, params, true)
		elapsed := time.Since(startTime)
		
		if err == nil {
			latencies = append(latencies, elapsed)
			successCount++
		}
	}

	resultChan <- Result{
		SuccessCount: successCount,
		FailureCount: int64(readsPerWorker) - successCount,
		Latencies:    latencies,
	}
}

// 写入基准测试
func benchmarkWrite(config Config) Result {
	tableName := fmt.Sprintf("benchmark_entries_%d", time.Now().Unix())
	
	// 创建表
	client, err := createClient(config.Host, config.Port, config.Username, config.Password, config.Database)
	if err != nil {
		log.Fatalf("Failed to create client: %v", err)
	}
	defer client.CloseSession(context.Background())

	err = setupTable(client, tableName)
	if err != nil {
		log.Fatalf("Failed to setup table: %v", err)
	}
	log.Printf("✓ Table created: %s", tableName)

	entriesPerWorker := config.Entries / config.Workers
	resultChan := make(chan Result, config.Workers)
	
	startTime := time.Now()
	
	// 启动 workers
	var wg sync.WaitGroup
	for i := 0; i < config.Workers; i++ {
		wg.Add(1)
		go func(workerID int) {
			defer wg.Done()
			worker(workerID, config, tableName, entriesPerWorker, resultChan)
		}(i)
	}
	
	// 等待所有 workers 完成
	go func() {
		wg.Wait()
		close(resultChan)
	}()
	
	// 收集结果
	var totalResult Result
	for result := range resultChan {
		totalResult.SuccessCount += result.SuccessCount
		totalResult.FailureCount += result.FailureCount
		if result.TotalTime > totalResult.TotalTime {
			totalResult.TotalTime = result.TotalTime
		}
	}
	
	totalResult.TotalTime = time.Since(startTime)
	totalResult.Throughput = float64(totalResult.SuccessCount) / totalResult.TotalTime.Seconds()
	
	return totalResult
}

// 读取基准测试
func benchmarkRead(config Config, maxID int) Result {
	tableName := fmt.Sprintf("benchmark_entries_%d", time.Now().Unix())
	readsPerWorker := config.Entries / config.Workers
	resultChan := make(chan Result, config.Workers)
	
	startTime := time.Now()
	
	var wg sync.WaitGroup
	for i := 0; i < config.Workers; i++ {
		wg.Add(1)
		go func(workerID int) {
			defer wg.Done()
			readWorker(workerID, config, tableName, readsPerWorker, maxID, resultChan)
		}(i)
	}
	
	go func() {
		wg.Wait()
		close(resultChan)
	}()
	
	var totalResult Result
	allLatencies := []time.Duration{}
	
	for result := range resultChan {
		totalResult.SuccessCount += result.SuccessCount
		totalResult.FailureCount += result.FailureCount
		allLatencies = append(allLatencies, result.Latencies...)
	}
	
	totalResult.TotalTime = time.Since(startTime)
	totalResult.Throughput = float64(totalResult.SuccessCount) / totalResult.TotalTime.Seconds()
	totalResult.Latencies = allLatencies
	
	return totalResult
}

func main() {
	host := flag.String("host", "127.0.0.1", "immudb host")
	port := flag.Int("port", 3325, "immudb port")
	username := flag.String("username", "immudb", "username")
	password := flag.String("password", "immudb", "password")
	database := flag.String("database", "defaultdb", "database name")
	workers := flag.Int("workers", 20, "number of concurrent workers")
	entries := flag.Int("entries", 1000000, "total number of entries")
	valueLen := flag.Int("value-len", 32, "value length in bytes")
	testType := flag.String("test", "write", "test type: write, read, or both")
	
	flag.Parse()

	config := Config{
		Host:     *host,
		Port:     *port,
		Username: *username,
		Password: *password,
		Database: *database,
		Workers:  *workers,
		Entries:  *entries,
		ValueLen: *valueLen,
		BatchSize: 100,
	}

	fmt.Println(strings.Repeat("=", 60))
	fmt.Println("immudb Official Benchmark Test")
	fmt.Println(strings.Repeat("=", 60))
	fmt.Printf("Host: %s:%d\n", config.Host, config.Port)
	fmt.Printf("Database: %s\n", config.Database)
	fmt.Printf("Workers: %d\n", config.Workers)
	fmt.Printf("Entries: %d\n", config.Entries)
	fmt.Println("=" * 60)

	if *testType == "write" || *testType == "both" {
		fmt.Println("\n[Write Benchmark]")
		writeResult := benchmarkWrite(config)
		fmt.Printf("Total Time: %.2f seconds\n", writeResult.TotalTime.Seconds())
		fmt.Printf("Success: %d\n", writeResult.SuccessCount)
		fmt.Printf("Failure: %d\n", writeResult.FailureCount)
		fmt.Printf("Throughput: %.2f entries/sec\n", writeResult.Throughput)
		fmt.Printf("Throughput: %.3f M entries/sec\n", writeResult.Throughput/1_000_000)
	}

	if *testType == "read" || *testType == "both" {
		fmt.Println("\n[Read Benchmark]")
		readResult := benchmarkRead(config, config.Entries)
		fmt.Printf("Total Time: %.2f seconds\n", readResult.TotalTime.Seconds())
		fmt.Printf("Success: %d\n", readResult.SuccessCount)
		fmt.Printf("Failure: %d\n", readResult.FailureCount)
		fmt.Printf("Throughput: %.2f entries/sec\n", readResult.Throughput)
		fmt.Printf("Throughput: %.3f M entries/sec\n", readResult.Throughput/1_000_000)
		
		if len(readResult.Latencies) > 0 {
			// 计算延迟统计
			var sum time.Duration
			for _, lat := range readResult.Latencies {
				sum += lat
			}
			avgLatency := sum / time.Duration(len(readResult.Latencies))
			fmt.Printf("Average Latency: %.2f ms\n", float64(avgLatency.Nanoseconds())/1e6)
		}
	}
}

