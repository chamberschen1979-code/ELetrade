# 电力交易决策 Agent (模型 A) v24.0
# generate_test_data.py - 生成测试数据

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sqlite3
import random
from datetime import datetime, timedelta
from config import DATABASE_PATH


def generate_yoy_data():
    """生成去年同期测试数据"""
    print("正在生成测试数据...")
    
    # 站点列表
    stations = ['GZ', 'LC', 'PE']
    station_names = {'GZ': '广州', 'LC': '临沧', 'PE': '普洱'}
    
    # 从气候基准数据获取均值
    normals_cache = {}
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            for station in stations:
                cursor.execute("""
                    SELECT month, day, T_avg_normal, T_max_normal, T_min_normal, 
                           precip_normal, rad_normal
                    FROM climate_normals WHERE station_id = ?
                """, (station,))
                for row in cursor.fetchall():
                    month, day, t_avg, t_max, t_min, precip, rad = row
                    normals_cache[(station, month, day)] = {
                        'T_avg': t_avg,
                        'T_max': t_max,
                        'T_min': t_min,
                        'precip': precip,
                        'rad': rad
                    }
    except Exception as e:
        print(f"读取基准数据失败: {e}")
        return
    
    # 生成 2025 年全年数据
    start_date = datetime(2025, 1, 1)
    end_date = datetime(2025, 12, 31)
    
    # 价格范围（根据季节调整）
    def get_price_range(month):
        # 枯水期价格较高，丰水期价格较低
        if month in [1, 2, 3, 4, 12]:  # 枯水期
            return (0.35, 0.6)
        elif month in [6, 7, 8, 9, 10]:  # 丰水期
            return (0.25, 0.45)
        else:  # 平水期
            return (0.3, 0.5)
    
    # 生成数据
    records = []
    current_date = start_date
    
    while current_date <= end_date:
        month = current_date.month
        day = current_date.day
        date_str = current_date.strftime('%Y-%m-%d')
        
        for station in stations:
            key = (station, month, day)
            if key in normals_cache:
                normal = normals_cache[key]
                
                # 温度在基准值附近波动 (-3°C ~ +3°C)
                t_avg = round(normal['T_avg'] + random.uniform(-3, 3), 1)
                t_max = round(normal['T_max'] + random.uniform(-3, 3), 1)
                t_min = round(normal['T_min'] + random.uniform(-3, 3), 1)
                
                # 降水（基于基准值，50%概率有降水）
                precip = round(normal['precip'] * random.uniform(0, 2), 1) if random.random() > 0.5 else 0
                
                # 辐射（基于基准值波动）
                rad = round(normal['rad'] * random.uniform(0.7, 1.3), 1)
                
                # 价格
                price_min, price_max = get_price_range(month)
                da_price = round(random.uniform(price_min, price_max), 4)
                d1_price = round(random.uniform(price_min, price_max), 4)
                spread = round(da_price - d1_price, 4)
                
                # 决策仓位（随机选择）
                decision = random.choice(['0%', '50%', '100%', '150%', '200%'])
                
                # 盈亏（随机）
                profit_loss = round(random.uniform(-10000, 20000), 2)
                
                records.append({
                    'station_id': station,
                    'ref_date': date_str,
                    'T_avg_actual': t_avg,
                    'T_max_actual': t_max,
                    'T_min_actual': t_min,
                    'precip_actual': precip,
                    'rad_actual': rad,
                    'DA_price': da_price,
                    'D1_price_T_minus_2': d1_price,
                    'spread': spread,
                    'decision_made': decision,
                    'profit_loss': profit_loss,
                    'notes': f'测试数据 - {station_names[station]}'
                })
        
        current_date += timedelta(days=1)
    
    # 插入数据库
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            query = """
                INSERT OR REPLACE INTO yoy_reference
                (station_id, ref_date, T_avg_actual, T_max_actual, T_min_actual,
                 precip_actual, rad_actual, DA_price, D1_price_T_minus_2,
                 spread, decision_made, profit_loss, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            
            count = 0
            for record in records:
                cursor.execute(query, (
                    record['station_id'],
                    record['ref_date'],
                    record['T_avg_actual'],
                    record['T_max_actual'],
                    record['T_min_actual'],
                    record['precip_actual'],
                    record['rad_actual'],
                    record['DA_price'],
                    record['D1_price_T_minus_2'],
                    record['spread'],
                    record['decision_made'],
                    record['profit_loss'],
                    record['notes']
                ))
                count += 1
            
            conn.commit()
            print(f"成功插入 {count} 条测试数据")
            
    except Exception as e:
        print(f"插入数据失败: {e}")


def generate_price_bounds():
    """生成价格边界测试数据"""
    print("正在生成价格边界数据...")
    
    stations = ['GZ', 'LC', 'PE']
    
    # 每月价格边界（根据季节调整）
    month_bounds = {
        1: (0.6, 0.3),   # 枯水期
        2: (0.65, 0.32),
        3: (0.62, 0.31),
        4: (0.55, 0.28),
        5: (0.45, 0.25),  # 平水期
        6: (0.4, 0.22),   # 丰水期
        7: (0.38, 0.2),
        8: (0.38, 0.2),
        9: (0.42, 0.23),
        10: (0.45, 0.25),
        11: (0.5, 0.27),   # 平水期
        12: (0.58, 0.3)    # 枯水期
    }
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            query = """
                INSERT OR REPLACE INTO price_bounds
                (station_id, month, price_upper, price_lower, warning_threshold)
                VALUES (?, ?, ?, ?, ?)
            """
            
            count = 0
            for station in stations:
                for month in range(1, 13):
                    upper, lower = month_bounds[month]
                    cursor.execute(query, (station, month, upper, lower, 0.95))
                    count += 1
            
            conn.commit()
            print(f"成功插入 {count} 条价格边界数据")
            
    except Exception as e:
        print(f"插入价格边界失败: {e}")


if __name__ == '__main__':
    print("=" * 60)
    print("电力交易决策 Agent - 测试数据生成工具")
    print("=" * 60)
    
    generate_yoy_data()
    generate_price_bounds()
    
    print("\n测试数据生成完成！")
    print("=" * 60)