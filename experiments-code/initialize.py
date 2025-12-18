"""
初始化 immudb 数据库和表格
为单点和集群部署分别创建数据库和表格
"""
from immudb.client import ImmudbClient
from immudbIO.client import toumingClient
from immudbIO.models import Worksheet, Cell

# 数据库名称
DB_NAME_SINGLE = "testdb_single"  # 单点数据库
DB_NAME_CLUSTER = "testdb_cluster"  # 集群数据库

# 工作表名称
WORKSHEET_NAME = "test_worksheet"
CELL_TABLE_NAME = "test_cell"

def init_database(port, db_name, worksheet_name, cell_table_name):
    """
    初始化数据库和表格
    
    Args:
        port: immudb 端口
        db_name: 数据库名称
        worksheet_name: 工作表名称
        cell_table_name: 单元格表名称
    """
    print(f"正在初始化端口 {port} 的数据库...")
    
    # 连接客户端
    immuUrl = f"localhost:{port}"
    client = ImmudbClient(immuUrl)
    client.login("immudb", "immudb")
    
    # 创建数据库（如果不存在）
    try:
        client.createDatabase(db_name)
        print(f"  ✓ 创建数据库: {db_name}")
    except Exception as e:
        # 数据库可能已存在，继续执行
        print(f"  ⚠ 数据库 {db_name} 可能已存在: {str(e)}")
    
    # 使用数据库
    try:
        client.useDatabase(db_name.encode('utf-8'))
        print(f"  ✓ 使用数据库: {db_name}")
    except Exception as e:
        print(f"  ✗ 使用数据库失败: {str(e)}")
        return False
    
    # 创建 toumingClient
    tclient = toumingClient(client)
    
    # 创建 Worksheet 表
    try:
        tclient.createTestTable(worksheet_name, *Worksheet)
        print(f"  ✓ 创建工作表: {worksheet_name}")
    except Exception as e:
        print(f"  ⚠ 工作表 {worksheet_name} 可能已存在: {str(e)}")
    
    # 创建 Cell 表
    try:
        tclient.createTestTable(cell_table_name, *Cell)
        print(f"  ✓ 创建单元格表: {cell_table_name}")
    except Exception as e:
        print(f"  ⚠ 单元格表 {cell_table_name} 可能已存在: {str(e)}")
    
    # 向 Worksheet 表中插入工作表信息
    # 注意：immudb 对主键字段的实际值有严格限制，始终使用短哈希 ID
    try:
        # 始终使用哈希值生成固定长度的短 ID（16 字符）
        # immudb 可能对主键的实际值有更严格的限制，即使字段定义是 VARCHAR(255)
        def get_worksheet_id(name):
            import hashlib
            hash_obj = hashlib.md5(name.encode())
            return "ws" + hash_obj.hexdigest()[:14]  # 生成 16 字符的 ID (ws + 14个hex字符)
        
        worksheet_id = get_worksheet_id(worksheet_name)
        
        tclient.insertToTable(
            worksheet_name,
            fields=["worksheet_id", "ykey", "xkey", "hide", "deleteFlag"],
            values=["@worksheet_id", "@ykey", "@xkey", "@hide", "@deleteFlag"],
            params={
                'worksheet_id': worksheet_id,
                'ykey': 24,
                'xkey': 30,
                'hide': False,
                'deleteFlag': False
            }
        )
        print(f"  ✓ 插入工作表信息到 {worksheet_name} (worksheet_id: {worksheet_id})")
    except Exception as e:
        print(f"  ⚠ 插入工作表信息可能失败: {str(e)}")
        # 注意：如果插入失败，表结构已创建，可以在后续操作中手动插入数据
        # 或者可以尝试使用更短的 worksheet_id，比如 "ws1"
    
    print(f"端口 {port} 初始化完成\n")
    return True

def initialize_all():
    """初始化单点和集群部署"""
    print("=" * 50)
    print("开始初始化 immudb 数据库和表格")
    print("=" * 50)
    
    # 初始化单点部署（端口 3322）
    init_database(3322, DB_NAME_SINGLE, WORKSHEET_NAME, CELL_TABLE_NAME)
    
    # 初始化集群部署（端口 3325）
    init_database(3325, DB_NAME_CLUSTER, WORKSHEET_NAME, CELL_TABLE_NAME)
    
    print("=" * 50)
    print("初始化完成")
    print("=" * 50)

if __name__ == "__main__":
    initialize_all()

