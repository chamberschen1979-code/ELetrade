# 电力交易决策 Agent (模型 A) v24.0
# fetch_normals.py - 利用 Open-Meteo Climate API 获取 30 年气候基准数据

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
import sqlite3
import time
from datetime import datetime, timedelta
from config import DATABASE_PATH

# Open-Meteo Climate API 配置
API_BASE_URL = "https://climate.open-meteo.com/v1/climate"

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

# 30年基准期 (1996-2025)
BASE_PERIOD_START = 1996
BASE_PERIOD_END = 2025


def fetch_climate_normals(station_id: str) -> dict:
    """
    使用 Open-Meteo Climate API 获取气候基准数据
    
    Args:
        station_id: 站点编码
        
    Returns:
        包含日均温、最高温、辐射、降水的字典
    """
    station = STATIONS.get(station_id)
    if not station:
        print(f"未知站点: {station_id}")
        return {}
    
    params = {
        'latitude': station['latitude'],
        'longitude': station['longitude'],
        'start_date': f"{BASE_PERIOD_START}-01-01",
        'end_date': f"{BASE_PERIOD_END}-12-31",
        'models': 'CMCC_CM2_VHR4',
        'daily': 'temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,shortwave_radiation_sum',
        'timezone': station['timezone']
    }
    
    try:
        print(f"  请求 API: {station['name']} ({station['latitude']}, {station['longitude']})")
        response = requests.get(API_BASE_URL, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()
        
        if 'daily' in data:
            return {
                'dates': data['daily']['time'],
                't_avg': data['daily']['temperature_2m_mean'],
                't_max': data['daily']['temperature_2m_max'],
                't_min': data['daily']['temperature_2m_min'],
                'precip': data['daily']['precipitation_sum'],
                'rad': data['daily']['shortwave_radiation_sum']
            }
        return {}
    except Exception as e:
        print(f"  获取数据失败: {e}")
        return {}


def calculate_30year_normals(station_id: str) -> dict:
    """
    计算 30 年气候均值，确保包含 366 天（含闰年 2 月 29 日）
    
    Args:
        station_id: 站点编码
        
    Returns:
        按月日索引的均值字典，包含 366 天
    """
    print(f"\n正在计算 {STATIONS[station_id]['name']} ({station_id}) 的 30 年均值...")
    
    # 获取数据
    data = fetch_climate_normals(station_id)
    if not data:
        print("  无法获取数据")
        return {}
    
    # 初始化累积字典 - 包含所有 366 天（包括 2/29）
    normals = {}
    
    # 生成所有 366 个可能的日期（包含 2/29）
    # 从 2024 年（闰年）获取所有日期
    start_date = datetime(2024, 1, 1)
    for day_offset in range(366):
        date = start_date + timedelta(days=day_offset)
        key = (date.month, date.day)
        normals[key] = {
            't_avg_sum': 0.0,
            't_max_sum': 0.0,
            't_min_sum': 0.0,
            'precip_sum': 0.0,
            'rad_sum': 0.0,
            'count': 0
        }
    
    # 累积数据
    total_days = len(data['dates'])
    print(f"  处理 {total_days} 天数据...")
    
    for i, date_str in enumerate(data['dates']):
        date = datetime.strptime(date_str, '%Y-%m-%d')
        key = (date.month, date.day)
        
        if key in normals:
            t_avg = data['t_avg'][i]
            t_max = data['t_max'][i]
            t_min = data['t_min'][i]
            precip = data['precip'][i]
            rad = data['rad'][i]
            
            # 跳过无效值（Open-Meteo 使用 -9999 表示缺失）
            valid = True
            if t_avg is not None and t_avg > -999:
                normals[key]['t_avg_sum'] += t_avg
            else:
                valid = False
                
            if t_max is not None and t_max > -999:
                normals[key]['t_max_sum'] += t_max
            else:
                valid = False
                
            if t_min is not None and t_min > -999:
                normals[key]['t_min_sum'] += t_min
            else:
                valid = False
                
            if precip is not None and precip >= 0:
                normals[key]['precip_sum'] += precip
            else:
                valid = False
                
            if rad is not None and rad >= 0:
                normals[key]['rad_sum'] += rad
            else:
                valid = False
            
            if valid:
                normals[key]['count'] += 1
    
    # 计算均值
    result = {}
    valid_days = 0
    leap_days = 0
    
    for (month, day), values in normals.items():
        count = values['count']
        if count > 0:
            result[(month, day)] = {
                'T_avg_normal': round(values['t_avg_sum'] / count, 1),
                'T_max_normal': round(values['t_max_sum'] / count, 1),
                'T_min_normal': round(values['t_min_sum'] / count, 1),
                'precip_normal': round(values['precip_sum'] / count, 1),
                'rad_normal': round(values['rad_sum'] / count / 1000, 1)  # J/m² -> MJ/m²
            }
            valid_days += 1
            if month == 2 and day == 29:
                leap_days += 1
    
    print(f"  完成！有效天数: {valid_days}/366 (含闰年2月29日: {leap_days}天)")
    return result


def save_normals_to_db(station_id: str, normals: dict):
    """
    将计算好的均值保存到数据库，确保包含 366 天
    
    Args:
        station_id: 站点编码
        normals: 均值字典
    """
    print(f"\n正在保存 {STATIONS[station_id]['name']} 的数据到数据库...")
    
    query = """
        INSERT OR REPLACE INTO climate_normals
        (station_id, month, day, T_avg_normal, T_max_normal, 
         T_min_normal, precip_normal, rad_normal)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            count = 0
            leap_count = 0
            
            # 按月份和日期排序插入
            for (month, day) in sorted(normals.keys()):
                values = normals[(month, day)]
                cursor.execute(query, (
                    station_id,
                    month,
                    day,
                    values['T_avg_normal'],
                    values['T_max_normal'],
                    values['T_min_normal'],
                    values['precip_normal'],
                    values['rad_normal']
                ))
                count += 1
                if month == 2 and day == 29:
                    leap_count += 1
            
            conn.commit()
            print(f"  成功保存 {count} 条记录 (含闰年2月29日: {leap_count}条)")
    except Exception as e:
        print(f"  保存失败: {e}")


def verify_database():
    """验证数据库中气候基准数据完整性"""
    print("\n" + "=" * 60)
    print("验证数据库数据完整性")
    print("=" * 60)
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            
            for station_id, station_info in STATIONS.items():
                cursor.execute(
                    "SELECT COUNT(*) FROM climate_normals WHERE station_id = ?",
                    (station_id,)
                )
                total = cursor.fetchone()[0]
                
                cursor.execute(
                    "SELECT COUNT(*) FROM climate_normals WHERE station_id = ? AND month = 2 AND day = 29",
                    (station_id,)
                )
                leap_day = cursor.fetchone()[0]
                
                print(f"{station_info['name']} ({station_id}): {total} 条记录 (含2/29: {'是' if leap_day else '否'})")
                
                if total == 366 and leap_day == 1:
                    print("  ✓ 数据完整")
                else:
                    print(f"  ✗ 数据不完整 (期望: 366条, 实际: {total}条)")
                    
    except Exception as e:
        print(f"验证失败: {e}")


def fetch_all_stations():
    """获取所有站点的 30 年均值"""
    print("=" * 60)
    print("电力交易决策 Agent - 30 年气候基准数据获取工具")
    print("=" * 60)
    print(f"基准期: {BASE_PERIOD_START}-{BASE_PERIOD_END}")
    print(f"站点数: {len(STATIONS)}")
    print("=" * 60)
    
    for station_id in STATIONS:
        normals = calculate_30year_normals(station_id)
        if normals:
            save_normals_to_db(station_id, normals)
            # API 请求间隔
            time.sleep(2)
    
    # 验证数据
    verify_database()
    
    print("\n" + "=" * 60)
    print("所有站点数据获取完成！")
    print("=" * 60)


if __name__ == '__main__':
    fetch_all_stations()