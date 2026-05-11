# 批量更新辐射数据脚本
# 只更新辐射数据为0或NULL的记录

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
import sqlite3
from datetime import datetime, timedelta
from config import DATABASE_PATH

# Open-Meteo Archive API 配置
API_BASE_URL = "https://archive-api.open-meteo.com/v1/archive"

# 站点配置
STATIONS = {
    'GZ': {'name': '广州', 'latitude': 23.13, 'longitude': 113.27},
    'LC': {'name': '临沧', 'latitude': 23.88, 'longitude': 100.08},
    'PE': {'name': '普洱', 'latitude': 22.79, 'longitude': 100.97}
}

# API调用间隔（避免请求过快）
import time
API_DELAY = 1  # 秒


def fetch_radiation(station_id: str, date_str: str) -> float:
    """获取某日的辐射数据"""
    station = STATIONS.get(station_id)
    if not station:
        return None
    
    params = {
        'latitude': station['latitude'],
        'longitude': station['longitude'],
        'start_date': date_str,
        'end_date': date_str,
        'hourly': '',
        'daily': 'shortwave_radiation_sum',
        'timezone': 'Asia/Shanghai'
    }
    
    try:
        response = requests.get(API_BASE_URL, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        if 'daily' in data and data['daily']['time']:
            return round(data['daily']['shortwave_radiation_sum'][0], 1)
        return None
    except Exception as e:
        print(f"  ❌ {station['name']} {date_str}: {str(e)[:30]}")
        return None


def get_dates_to_update(station_id: str, start_date: str = '2025-01-01'):
    """获取需要更新辐射数据的日期列表（2025年1月1日至今）"""
    query = """
        SELECT ref_date 
        FROM yoy_reference 
        WHERE station_id = ? AND ref_date >= ? AND (rad_actual = 0 OR rad_actual IS NULL)
        ORDER BY ref_date
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (station_id, start_date))
            return [row[0] for row in cursor.fetchall()]
    except Exception as e:
        print(f"获取待更新日期失败: {e}")
        return []


def update_radiation(station_id: str, date_str: str, rad_value: float):
    """更新单条记录的辐射数据"""
    query = """
        UPDATE yoy_reference
        SET rad_actual = ?, notes = ?
        WHERE station_id = ? AND ref_date = ?
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (rad_value, '辐射数据补全', station_id, date_str))
            conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        print(f"  ❌ 更新失败: {e}")
        return False


def batch_update(station_id: str, batch_size: int = 30):
    """批量更新辐射数据"""
    dates = get_dates_to_update(station_id)
    total_dates = len(dates)
    
    if total_dates == 0:
        print(f"✅ {STATIONS[station_id]['name']} 没有需要更新的记录")
        return 0, 0
    
    print(f"📡 {STATIONS[station_id]['name']} 需要更新 {total_dates} 条记录")
    
    success_count = 0
    fail_count = 0
    processed = 0
    
    # 分批处理
    for i in range(0, total_dates, batch_size):
        batch = dates[i:i+batch_size]
        print(f"\n--- 批次 {i//batch_size + 1}/{(total_dates-1)//batch_size + 1} ---")
        
        for date_str in batch:
            processed += 1
            print(f"  [{processed}/{total_dates}] {date_str}", end=' ')
            
            rad_value = fetch_radiation(station_id, date_str)
            
            if rad_value is not None:
                if update_radiation(station_id, date_str, rad_value):
                    print(f"✅ {rad_value} MJ/m²")
                    success_count += 1
                else:
                    print(f"❌ 更新失败")
                    fail_count += 1
            else:
                print(f"❌ 获取失败")
                fail_count += 1
            
            # API请求间隔
            time.sleep(API_DELAY)
    
    return success_count, fail_count


def main():
    print("=" * 60)
    print("批量更新辐射数据脚本")
    print("=" * 60)
    
    for station_id in STATIONS:
        print(f"\n{'='*60}")
        print(f"处理站点: {STATIONS[station_id]['name']} ({station_id})")
        print("=" * 60)
        
        success, fail = batch_update(station_id)
        
        print(f"\n{'='*60}")
        print(f"完成: 成功 {success} | 失败 {fail}")
        print("=" * 60)


if __name__ == '__main__':
    main()