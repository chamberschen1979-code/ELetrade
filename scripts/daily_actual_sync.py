# 电力交易决策 Agent - 每日实测数据同步脚本
# 每日凌晨自动运行，抓取前一日的实测天气数据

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


def fetch_daily_actual(station_id: str, date_str: str) -> dict:
    """
    从 Open-Meteo Archive API 获取某日实测数据
    
    Args:
        station_id: 站点编码
        date_str: 日期字符串 (YYYY-MM-DD)
    
    Returns:
        包含实测温度、降水、辐射的字典
    """
    station = STATIONS.get(station_id)
    if not station:
        print(f"  ❌ 未知站点: {station_id}")
        return {}
    
    params = {
        'latitude': station['latitude'],
        'longitude': station['longitude'],
        'start_date': date_str,
        'end_date': date_str,
        'hourly': '',
        'daily': 'temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,shortwave_radiation_sum',
        'timezone': station['timezone']
    }
    
    try:
        response = requests.get(API_BASE_URL, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        if 'daily' in data and data['daily']['time']:
            daily = data['daily']
            return {
                'T_avg_actual': round(daily['temperature_2m_mean'][0], 1),
                'T_max_actual': round(daily['temperature_2m_max'][0], 1),
                'T_min_actual': round(daily['temperature_2m_min'][0], 1),
                'precip_actual': round(daily['precipitation_sum'][0], 1),
                'rad_actual': round(daily['shortwave_radiation_sum'][0], 1)  # MJ/m² (API直接返回)
            }
        print(f"  ❌ {station['name']}: 无数据")
        return {}
    except Exception as e:
        print(f"  ❌ {station['name']}: {str(e)[:50]}")
        return {}


def save_to_yoy_reference(station_id: str, date_str: str, data: dict):
    """保存实测数据到 yoy_reference 表（仅更新天气数据，保留价格数据）"""
    # 先尝试UPDATE，如果没有记录则INSERT
    update_query = """
        UPDATE yoy_reference
        SET T_avg_actual = ?, T_max_actual = ?, T_min_actual = ?,
            precip_actual = ?, rad_actual = ?, notes = ?
        WHERE station_id = ? AND ref_date = ?
    """
    
    insert_query = """
        INSERT INTO yoy_reference
        (station_id, ref_date, T_avg_actual, T_max_actual, T_min_actual,
         precip_actual, rad_actual, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            
            # 尝试UPDATE
            cursor.execute(update_query, (
                data.get('T_avg_actual'),
                data.get('T_max_actual'),
                data.get('T_min_actual'),
                data.get('precip_actual'),
                data.get('rad_actual'),
                '每日自动同步',
                station_id,
                date_str
            ))
            
            # 如果UPDATE没有影响任何行，则INSERT
            if cursor.rowcount == 0:
                cursor.execute(insert_query, (
                    station_id,
                    date_str,
                    data.get('T_avg_actual'),
                    data.get('T_max_actual'),
                    data.get('T_min_actual'),
                    data.get('precip_actual'),
                    data.get('rad_actual'),
                    '每日自动同步'
                ))
            
            conn.commit()
        return True
    except Exception as e:
        print(f"  ❌ 保存失败: {e}")
        return False


def sync_yesterday_data():
    """同步前一日的实测数据"""
    # 获取昨天的日期
    yesterday = datetime.now() - timedelta(days=1)
    date_str = yesterday.strftime('%Y-%m-%d')
    
    print("=" * 60)
    print("电力交易决策 Agent - 每日实测数据同步")
    print("=" * 60)
    print(f"同步日期: {date_str}")
    print("=" * 60)
    
    success_count = 0
    fail_count = 0
    
    for station_id, station_info in STATIONS.items():
        print(f"\n📡 {station_info['name']} ({station_id})")
        
        # 获取实测数据
        weather_data = fetch_daily_actual(station_id, date_str)
        
        if weather_data:
            print(f"  ✅ 获取成功: T_max={weather_data['T_max_actual']}°C, "
                  f"precip={weather_data['precip_actual']}mm, "
                  f"rad={weather_data['rad_actual']}MJ/m²")
            
            # 保存到数据库
            if save_to_yoy_reference(station_id, date_str, weather_data):
                print(f"  ✅ 保存成功")
                success_count += 1
            else:
                print(f"  ❌ 保存失败")
                fail_count += 1
        else:
            print(f"  ❌ 获取失败")
            fail_count += 1
    
    print("\n" + "=" * 60)
    print("同步完成")
    print(f"成功: {success_count} | 失败: {fail_count}")
    print("=" * 60)
    
    return success_count, fail_count


def sync_date_range(start_date: datetime, end_date: datetime):
    """同步指定日期范围的实测数据"""
    print("=" * 60)
    print("电力交易决策 Agent - 批量实测数据同步")
    print("=" * 60)
    print(f"日期范围: {start_date.strftime('%Y-%m-%d')} ~ {end_date.strftime('%Y-%m-%d')}")
    print("=" * 60)
    
    success_count = 0
    fail_count = 0
    current_date = start_date
    
    while current_date <= end_date:
        date_str = current_date.strftime('%Y-%m-%d')
        print(f"\n📅 {date_str}")
        
        for station_id, station_info in STATIONS.items():
            print(f"  📡 {station_info['name']}")
            
            weather_data = fetch_daily_actual(station_id, date_str)
            
            if weather_data:
                if save_to_yoy_reference(station_id, date_str, weather_data):
                    success_count += 1
                else:
                    fail_count += 1
            else:
                fail_count += 1
        
        current_date += timedelta(days=1)
    
    print("\n" + "=" * 60)
    print("批量同步完成")
    print(f"成功: {success_count} | 失败: {fail_count}")
    print("=" * 60)
    
    return success_count, fail_count


if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='每日实测数据同步脚本')
    parser.add_argument('--date', type=str, help='指定日期 (YYYY-MM-DD)')
    parser.add_argument('--start', type=str, help='开始日期 (YYYY-MM-DD)')
    parser.add_argument('--end', type=str, help='结束日期 (YYYY-MM-DD)')
    
    args = parser.parse_args()
    
    if args.start and args.end:
        # 批量同步
        start_date = datetime.strptime(args.start, '%Y-%m-%d')
        end_date = datetime.strptime(args.end, '%Y-%m-%d')
        sync_date_range(start_date, end_date)
    elif args.date:
        # 同步指定日期
        date_str = args.date
        print("=" * 60)
        print("电力交易决策 Agent - 指定日期同步")
        print("=" * 60)
        print(f"同步日期: {date_str}")
        print("=" * 60)
        
        for station_id, station_info in STATIONS.items():
            print(f"\n📡 {station_info['name']} ({station_id})")
            weather_data = fetch_daily_actual(station_id, date_str)
            if weather_data:
                if save_to_yoy_reference(station_id, date_str, weather_data):
                    print(f"  ✅ 成功")
                else:
                    print(f"  ❌ 保存失败")
            else:
                print(f"  ❌ 获取失败")
    else:
        # 默认同步昨天
        sync_yesterday_data()

# Crontab 配置示例（每日凌晨 2:00 运行）
# 0 2 * * * python3 /path/to/scripts/daily_actual_sync.py >> /var/log/power_trade_sync.log 2>&1