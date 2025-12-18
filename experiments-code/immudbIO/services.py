"""
/backend/common/immudbIO/services.py
封装上层逻辑
"""
from immudb import ImmudbClient
from immudbIO.models import Worksheet, Cell
from immudbIO.serializers import WriteDataSerializer
from immudbIO.client import toumingClient
from properties import db_local_base_url, db_local_base_port, USER, PASSWORD


class ImmudbService:
    def __init__(self):
        self.immudb_client = ImmudbClient(db_local_base_url + ':' + str(db_local_base_port))
        self.immudb_client.login(USER, PASSWORD)

    def create_db(self, gid: str):
        from immudbIO.serializers import CreateProjectSerializer

        # 序列化器验证
        serializer = CreateProjectSerializer(data={'gid': gid})
        if not serializer.is_valid():
            return False, serializer.errors
        
        # 创建数据库
        try:
            self.immudb_client.createDatabase(gid)
        except Exception as e:
            return False, f'创建失败: {str(e)}'

        # 创建项目表格
        try:
            tclient = toumingClient(self.immudb_client)
            tclient.createTestTable(gid, *Worksheet)
            return True, '创建成功'
        except Exception as e:
            return False, f'创建失败: {str(e)}' 

    def create_table(self, gid: str, tid: str, column: int):
        from immudbIO.serializers import CreateTableSerializer

        # 连接数据库
        try:
            self.immudb_client.useDatabase(gid.encode('utf-8'))
        except Exception as e:
            return False, f'数据库不存在: {str(e)}'
        
        # 序列化器验证
        serializer = CreateTableSerializer(data={'gid': gid, 'tid': tid, 'column': column})
        if not serializer.is_valid():
            return False, serializer.errors
        
        # 创建表格
        tclient = toumingClient(self.immudb_client)
        try:
            tclient.createTestTable(tid, *Cell)
        except Exception as e:
            return False, f'创建失败: {str(e)}'

        #向项目表格中添加表格信息
        tclient.insertToTable(
            tid, 
            fields=["worksheet_id", "ykey"], 
            values=["@worksheet_id", "@ykey"], 
            params={'worksheet_id': tid, 'ykey': column}
        )

        return True, '创建成功'

    def get_data(self, gid: str, tid: str, limit: int, offset: int):
        from immudbIO.serializers import GetDataSerializer

        # 序列化器验证
        serializer = GetDataSerializer(data={'gid': gid, 'tid': tid, 'limit': limit, 'offset': offset})
        if not serializer.is_valid():
            return False, serializer.errors
        
        # 连接数据库
        try:
            self.immudb_client.useDatabase(gid.encode('utf-8'))
        except Exception as e:
            return False, f'数据库不存在: {str(e)}'
        
        tclient = toumingClient(self.immudb_client)
        raw_result = tclient.simpleSelect(tid, ['*'], {}, *[f"r > {offset * limit} and r < {offset * limit + limit + 1}"])
        
        # 获取总数
        total = tclient.getTableCount(tid)
        has_more = (offset + limit) < total
        
        return True, {
            'data': raw_result,
            'total': total,
            'has_more': has_more
        }

    def upsert_data(self, gid: str, tid: str, data: dict):
        from immudbIO.serializers import WriteDataSerializer
        serializer = WriteDataSerializer(data=data)
        if not serializer.is_valid():
            return False, serializer.errors

        try:
            self.immudb_client.useDatabase(gid.encode('utf-8'))
        except Exception as e:
            return False, f'数据库不存在: {str(e)}'
        
        tclient = toumingClient(self.immudb_client)

        # 查看该单元格是否已经存在数据
        cell_id = serializer.validated_data['cell_id']
        cell_data = tclient.simpleSelect(tid, ['*'], {}, *[f"r = {serializer.validated_data['r']} and c = {serializer.validated_data['c']}"])
        if cell_data:
            cell_id = cell_data[0]['cell_id']
        

        tclient.upsertToTable(tid, 
            fields=["id", "cell_id", "worksheet_id", "r", "c", "ctfa", "ctt", "cts", "bg", "ff", "fc", "fs", "bl", "it", "cl", "un", "vt", "ht", "tb", "tr"], 
            values=["@id", "@cell_id", "@worksheet_id", "@r", "@c", "@ctfa", "@ctt", "@cts", "@bg", "@ff", "@fc", "@fs", "@bl", "@it", "@cl", "@un", "@vt", "@ht", "@tb", "@tr"], 
            params={
                'id': id,
                'cell_id': cell_id, 
                'worksheet_id': tid, 
                'r': serializer.validated_data['r'], 
                'c': serializer.validated_data['c'], 
                'ctfa': serializer.validated_data['ctfa'], 
                'ctt': serializer.validated_data['ctt'], 
                'cts': serializer.validated_data['cts'], 
                'bg': serializer.validated_data['bg'], 
                'ff': serializer.validated_data['ff'], 
                'fc': serializer.validated_data['fc'], 
                'fs': serializer.validated_data['fs'], 
                'bl': serializer.validated_data['bl'], 
                'it': serializer.validated_data['it'], 
                'cl': serializer.validated_data['cl'], 
                'un': serializer.validated_data['un'], 
                'vt': serializer.validated_data['vt'], 
                'ht': serializer.validated_data['ht'], 
                'tb': serializer.validated_data['tb'], 
                'tr': serializer.validated_data['tr']}
        )
        return True, '写入成功'

def insert_data(self, gid: str, tid: str, data: dict):
        from immudbIO.serializers import WriteDataSerializer
        serializer = WriteDataSerializer(data=data)
        if not serializer.is_valid():
            return False, serializer.errors

        try:
            self.immudb_client.useDatabase(gid.encode('utf-8'))
        except Exception as e:
            return False, f'数据库不存在: {str(e)}'
        
        tclient = toumingClient(self.immudb_client)

        # 查看该单元格是否已经存在数据
        cell_id = serializer.validated_data['cell_id']
        cell_data = tclient.simpleSelect(tid, ['*'], {}, *[f"r = {serializer.validated_data['r']} and c = {serializer.validated_data['c']}"])
        if cell_data:
            cell_id = cell_data[0]['cell_id']
        

        tclient.insertToTable(tid, 
            fields=["cell_id", "worksheet_id", "r", "c", "ctfa", "ctt", "cts", "bg", "ff", "fc", "fs", "bl", "it", "cl", "un", "vt", "ht", "tb", "tr"], 
            values=["@cell_id", "@worksheet_id", "@r", "@c", "@ctfa", "@ctt", "@cts", "@bg", "@ff", "@fc", "@fs", "@bl", "@it", "@cl", "@un", "@vt", "@ht", "@tb", "@tr"], 
            params={
                'cell_id': cell_id, 
                'worksheet_id': tid, 
                'r': serializer.validated_data['r'], 
                'c': serializer.validated_data['c'], 
                'ctfa': serializer.validated_data['ctfa'], 
                'ctt': serializer.validated_data['ctt'], 
                'cts': serializer.validated_data['cts'], 
                'bg': serializer.validated_data['bg'], 
                'ff': serializer.validated_data['ff'], 
                'fc': serializer.validated_data['fc'], 
                'fs': serializer.validated_data['fs'], 
                'bl': serializer.validated_data['bl'], 
                'it': serializer.validated_data['it'], 
                'cl': serializer.validated_data['cl'], 
                'un': serializer.validated_data['un'], 
                'vt': serializer.validated_data['vt'], 
                'ht': serializer.validated_data['ht'], 
                'tb': serializer.validated_data['tb'], 
                'tr': serializer.validated_data['tr']}
        )
        return True, '写入成功'

