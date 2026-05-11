# 电力交易决策 Agent (模型 A) v24.0
# fetch_real_history.py - 使用 Open-Meteo Archive API 获取真实历史数据

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
import sqlite3
import time
from datetime import datetime
from config import DATABASE_PATH

# Open-Meteo Archive API 配置
API_BASE_URL = "https://archive-api.open-meteo.com/v1/archive"

# 站点配置
STATIONS = {
    'GZ': {
        'name': '广州',
        'latitude': 23.13,
        'longitude': 113.27,
        'timezone': 'Asia/Shanghai'
    },
    'LC': {
        'name': '临沧',
        'latitude': 23.88,
        'longitude': 100.08,
        'timezone': 'Asia/Shanghai'
    },
    'PE': {
        'name': '普洱',
        'latitude': 22.79,
        'longitude': 100.97,
        'timezone': 'Asia/Shanghai'
    }
}

# 获取年份范围
START_YEAR = 2000
END_YEAR = 2025


def fetch_year_data(station_id: str, year: int) -> dict:
    """
    获取单一年份的历史数据
    
    Args:
        station_id: 站点编码
        year: 年份
        
    Returns:
        包含日均温、最高温、最低温、降水、辐射的字典
    """
    station = STATIONS.get(station_id)
    if not station:
        print(f"未知站点: {station_id}")
        return {}
    
    params = {
        'latitude': station['latitude'],
        'longitude': station['longitude'],
        'start_date': f"{year}-01-01",
        'end_date': f"{year}-12-31",
        'hourly': '',
        'daily': 'temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,shortwave_radiation_sum',
        'timezone': station['timezone']
    }
    
    try:
        print(f"    获取 {year} 年数据...", end=' ')
        response = requests.get(API_BASE_URL, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()
        
        if 'daily' in data:
            print("成功")
            return {
                'dates': data['daily']['time'],
                't_avg': data['daily']['temperature_2m_mean'],
                't_max': data['daily']['temperature_2m_max'],
                't_min': data['daily']['temperature_2m_min'],
                'precip': data['daily']['precipitation_sum'],
                'rad': data['daily']['shortwave_radiation_sum']
            }
        print("失败 (无数据)")
        return {}
    except Exception as e:
        print(f"失败: {str(e)[:50]}")
        return {}


def fetch_station_history(station_id: str):
    """获取单个站点的完整历史数据"""
    print(f"\n正在获取 {STATIONS[station_id]['name']} ({station_id}) 的历史数据...")
    
    records = []
    
    for year in range(START_YEAR, END_YEAR + 1):
        data = fetch_year_data(station_id, year)
        
        if data:
            for i, date_str in enumerate(data['dates']):
                t_avg = data['t_avg'][i]
                t_max = data['t_max'][i]
                t_min = data['t_min'][i]
                precip = data['precip'][i]
                rad = data['rad'][i]
                
                # 跳过无效值
                if t_avg is None or t_avg < -999:
                    continue
                
                records.append({
                    'station_id': station_id,
                    'ref_date': date_str,
                    'T_avg_actual': round(t_avg, 1),
                    'T_max_actual': round(t_max, 1),
                    'T_min_actual': round(t_min, 1),
                    'precip_actual': round(precip, 1) if precip is not None else 0,
                    'rad_actual': round(rad / 1000, 1) if rad is not None else 0,  # J/m² -> MJ/m²
                    'DA_price': None,
                    'D1_price_T_minus_2': None,
                    'spread': None,
                    'decision_made': None,
                    'profit_loss': None,
                    'notes': f'Open-Meteo Archive API 数据'
                })
        
        # API 请求间隔
        time.sleep(1)
    
    print(f"  共获取 {len(records)} 条记录")
    return records


def save_history_to_db(records: list):
    """保存历史数据到数据库"""
    if not records:
        return 0
    
    query = """
        INSERT OR REPLACE INTO yoy_reference
        (station_id, ref_date, T_avg_actual, T_max_actual, T_min_actual,
         precip_actual, rad_actual, DA_price, D1_price_T_minus_2,
         spread, decision_made, profit_loss, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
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
            print(f"  成功保存 {count} 条记录")
            return count
    except Exception as e:
        print(f"  保存失败: {e}")
        return 0


def fetch_all_stations():
    """获取所有站点的历史数据"""
    print("=" * 60)
    print("电力交易决策 Agent - 真实历史数据获取工具")
    print("=" * 60)
    print(f"时间范围: {START_YEAR}-{END_YEAR}")
    print(f"站点数: {len(STATIONS)}")
    print("=" * 60)
    
    total_records = 0
    
    for station_id in STATIONS:
        records = fetch_station_history(station_id)
        if records:
            saved = save_history_to_db(records)
            total_records += saved
    
    # 验证数据
    print("\n" + "=" * 60)
    print("验证数据库数据")
    print("=" * 60)
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            
            for station_id, station_info in STATIONS.items():
                cursor.execute(
                    "SELECT COUNT(*) FROM yoy_reference WHERE station_id = ?",
                    (station_id,)
                )
                count = cursor.fetchone()[0]
                print(f"{station_info['name']} ({station_id}): {count} 条记录")
    
    except Exception as e:
        print(f"验证失败: {e}")
    
    print("\n" + "=" * 60)
    print(f"历史数据获取完成！共 {total_records} 条记录")
    print("=" * 60)


if __name__ == '__main__':
    fetch_all_stations()