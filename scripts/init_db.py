# 数据库初始化脚本
import sqlite3
import os
import sys

# 添加项目根目录到路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DATABASE_PATH, SCHEMA_PATH, init_directories


def init_database():
    """初始化数据库"""
    # 确保目录存在
    init_directories()
    
    # 检查数据库是否已存在
    if os.path.exists(DATABASE_PATH):
        print(f"数据库文件已存在: {DATABASE_PATH}")
        os.remove(DATABASE_PATH)
        print("已删除旧数据库")
    
    try:
        # 连接数据库
        conn = sqlite3.connect(DATABASE_PATH)
        cursor = conn.cursor()
        
        # 使用 executescript 执行完整脚本
        with open(SCHEMA_PATH, 'r', encoding='utf-8') as f:
            sql_script = f.read()
        
        conn.executescript(sql_script)
        print("数据库初始化完成")
        
        # 验证表结构
        verify_tables(conn)
        
    except Exception as e:
        print(f"数据库初始化失败: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if conn:
            conn.close()


def verify_tables(conn):
    """验证表结构"""
    cursor = conn.cursor()
    
    # 查询所有表
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row[0] for row in cursor.fetchall()]
    
    expected_tables = [
        'locations',
        'climate_normals',
        'yoy_reference',
        'daily_forecasts',
        'decisions',
        'calendar_risk_dates',
        'risk_controls'
    ]
    
    print("\n=== 表结构验证 ===")
    for table in expected_tables:
        if table in tables:
            # 查询表字段
            cursor.execute(f"PRAGMA table_info({table});")
            columns = [col[1] for col in cursor.fetchall()]
            print(f"✓ {table}: {len(columns)} 个字段")
        else:
            print(f"✗ {table}: 不存在")
    
    # 检查初始数据
    cursor.execute("SELECT COUNT(*) FROM locations;")
    count = cursor.fetchone()[0]
    print(f"\n初始站点数据: {count} 条")
    
    cursor.execute("SELECT station_id, station_name, role FROM locations;")
    for row in cursor.fetchall():
        print(f"  - {row[0]}: {row[1]} ({row[2]})")


if __name__ == '__main__':
    init_database()