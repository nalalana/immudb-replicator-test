from concurrent.futures.thread import ThreadPoolExecutor
import time
from immudb.client import ImmudbClient
from immudbIO.client import toumingClient
from immudbIO.models import CellCtfaChoices, CellCttChoices

# 数据库名称
DB_NAME_SINGLE = "testdb_single"  # 单点数据库
DB_NAME_CLUSTER = "testdb_cluster"  # 集群数据库

# 表名
WORKSHEET_NAME = "test_worksheet"
CELL_TABLE_NAME = "test_cell"

# 查询条件
TOTAL = 100

def get_worksheet_id(worksheet_name):
    """生成固定长度的短 worksheet_id，避免超过 immudb 的键长度限制"""
    import hashlib
    hash_obj = hashlib.md5(worksheet_name.encode())
    return "ws" + hash_obj.hexdigest()[:14]  # 生成 16 字符的 ID (ws + 14个hex字符)

def connect(port):
    """连接 immudb 并返回 toumingClient"""
    immuUrl = f"localhost:{port}"
    client = ImmudbClient(immuUrl)
    client.login("immudb", "immudb")
    
    # 根据端口选择数据库
    if port == 3322:
        db_name = DB_NAME_SINGLE
    elif port == 3325:
        db_name = DB_NAME_CLUSTER
    else:
        db_name = DB_NAME_SINGLE  # 默认使用单点数据库
    
    # 使用数据库
    client.useDatabase(db_name.encode('utf-8'))
    
    # 返回 toumingClient
    return toumingClient(client)

def write_data(tclient, key, value, row_idx):
    """使用 immudbIO 写入数据到 Cell 表"""
    tclient.insertToTable(
        CELL_TABLE_NAME,
        fields=["cell_id", "worksheet_id", "r", "c", "ctfa", "ctt", "cts"],
        values=["@cell_id", "@worksheet_id", "@r", "@c", "@ctfa", "@ctt", "@cts"],
        params={
            'cell_id': key,
            'worksheet_id': get_worksheet_id(WORKSHEET_NAME),  # 使用短哈希 ID
            'r': row_idx,
            'c': 0,  # 固定列索引
            'ctfa': CellCtfaChoices.GENERAL,
            'ctt': CellCttChoices.STRING,
            'cts': value
        }
    )

def read_data(tclient):
    """使用 immudbIO 从 Cell 表读取数据"""
    # 使用主键 cell_id 查询，这样可以利用主键索引，查询速度会快很多
    # key 就是 cell_id，在写入时已经设置为 f"key_{i}" 或 f"ckey_{idx}"
    # 注意：使用参数化查询避免 SQL 注入，但 prepareSelectQuery 使用字符串拼接
    # 为了性能，直接使用主键查询（key 是受控的值，不会有 SQL 注入风险）
    result = tclient.simpleSelect(
        CELL_TABLE_NAME,
    )
    if result and len(result) > 0:
        # 处理返回结果，根据 services.py 的用法，返回的是字典列表
        if isinstance(result[0], dict):
            return result[0].get('cts', None)
        elif isinstance(result[0], (list, tuple)):
            return result[0][0] if len(result[0]) > 0 else None
        else:
            return result[0]
    return None

def single_client_write(port, total=10000):
    tclient = connect(port)

    start = time.time()
    for i in range(total):
        key = f"key_{i}"
        value = f"value_{i}"
        write_data(tclient, key, value, i)
    end = time.time()

    tps = total / (end - start)
    print(f"[Single Write] port={port}, TPS={tps:.2f}")

def single_client_read(port, total=10000):
    tclient = connect(port)

    start = time.time()
    for i in range(total):
        key = f"key_{i}"
        read_data(tclient, key, i)
    end = time.time()

    qps = total / (end - start)
    print(f"[Single Read] port={port}, QPS={qps:.2f}")

def worker_write(port, start_idx, count):
    tclient = connect(port)
    for i in range(count):
        idx = start_idx + i
        key = f"ckey_{idx}"
        value = f"value_{idx}"
        write_data(tclient, key, value, idx)

def multi_client_write(port, clients=4, per_client=5000):
    start = time.time()

    with ThreadPoolExecutor(max_workers=clients) as executor:
        for c in range(clients):
            executor.submit(worker_write, port, c * per_client, per_client)

    end = time.time()
    total = clients * per_client
    tps = total / (end - start)

    print(f"[Multi Write] port={port}, clients={clients}, TPS={tps:.2f}")

def worker_read(port, start_idx, count):
    tclient = connect(port)
    for i in range(count):
        idx = start_idx + i
        key = f"ckey_{idx}"
        read_data(tclient, key, idx)

def multi_client_read(port, clients=4, per_client=5000):
    start = time.time()

    with ThreadPoolExecutor(max_workers=clients) as executor:
        for c in range(clients):
            executor.submit(worker_read, port, c * per_client, per_client)

    end = time.time()
    total = clients * per_client
    qps = total / (end - start)

    print(f"[Multi Read] port={port}, QPS={qps:.2f}")



if __name__ == "__main__":
    single_client_write(3322) # single client write 单客户端写入单节点
    single_client_write(3325) # single client write 单客户端写入多节点
    single_client_read(3322, TOTAL) # single client read 单客户端读取单节点
    single_client_read(3325, TOTAL) # single client read 单客户端读取多节点
    multi_client_write(3322, clients=4) # multi client write 多客户端写入单节点
    multi_client_write(3325, clients=4) # multi client write 多客户端写入多节点
    multi_client_read(3322, clients=4, per_client=TOTAL/4) # multi client read 多客户端读取单节点
    multi_client_read(3325, clients=4, per_client=TOTAL/4) # multi client read 多客户端读取多节点
