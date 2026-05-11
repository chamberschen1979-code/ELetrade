# 电力交易决策 Agent (模型 A) v24.0
# Location 类实现 - 基于需求文档第 6.3 节

from dataclasses import dataclass
from typing import Tuple, Optional
import sqlite3
from config import DATABASE_PATH


@dataclass
class ClimateNormal:
    """30 年气候基准数据类"""
    station_id: str
    month: int
    day: int
    T_avg_normal: Optional[float] = None    # 30 年均日均温 (°C)
    T_max_normal: Optional[float] = None    # 30 年均日最高温 (°C)
    T_min_normal: Optional[float] = None    # 30 年均日最低温 (°C)
    precip_normal: Optional[float] = None   # 30 年均日降水量 (mm)
    rad_normal: Optional[float] = None      # 30 年均日辐射 (MJ/m²)


@dataclass
class YoYReference:
    """去年同期参照数据类"""
    station_id: str
    ref_date: str
    T_avg_actual: Optional[float] = None    # 实测日均温
    T_max_actual: Optional[float] = None    # 实测日最高温
    T_min_actual: Optional[float] = None    # 实测日最低温
    precip_actual: Optional[float] = None   # 实测日降水量
    rad_actual: Optional[float] = None      # 实测日辐射
    DA_price: Optional[float] = None        # 日前电价 (元/kWh)
    D1_price_T_minus_2: Optional[float] = None  # T-2 日的 D1 合约价
    spread: Optional[float] = None          # D1 - 日前价差
    decision_made: Optional[str] = None     # 当时的仓位决策
    profit_loss: Optional[float] = None     # 当日盈亏
    notes: Optional[str] = None


@dataclass
class Forecast:
    """预报数据类"""
    station_id: str
    forecast_date: str      # T-2 日 (预报发布日期)
    target_date: str        # T 日 (预报针对日期)
    T_avg_forecast: Optional[float] = None   # 预报日均温
    T_max_forecast: Optional[float] = None   # 预报日最高温
    T_min_forecast: Optional[float] = None   # 预报日最低温
    precip_forecast: Optional[float] = None  # 预报日降水量
    rad_forecast: Optional[float] = None     # 预报日辐射
    precip_T_minus_3: Optional[float] = None  # T-3 日实测降雨
    precip_T_minus_2: Optional[float] = None  # T-2 日实测降雨
    precip_T_minus_1: Optional[float] = None  # T-1 日实测降雨


class Location:
    """
    站点对象：封装一个交易站点的所有静态属性和基准数据访问
    
    Attributes:
        station_id:     "LC" (临沧), "PE" (普洱), "GZ" (广州)
        station_name:   "临沧", "普洱", "广州"
        role:           "supply" | "demand"
        latitude:       纬度
        longitude:      经度
    """
    
    def __init__(self, station_id: str, station_name: str, role: str = 'supply',
                 province: str = None, latitude: float = None, longitude: float = None):
        self.station_id = station_id
        self.station_name = station_name
        self.role = role
        self.province = province
        self.latitude = latitude
        self.longitude = longitude
    
    def get_normal(self, month: int, day: int) -> Optional[ClimateNormal]:
        """
        获取该站点某日的 30 年气候均值
        
        Args:
            month: 月份 (1-12)
            day: 日期 (1-31)
            
        Returns:
            ClimateNormal 对象或 None
        """
        query = """
            SELECT station_id, month, day, T_avg_normal, T_max_normal, 
                   T_min_normal, precip_normal, rad_normal
            FROM climate_normals
            WHERE station_id = ? AND month = ? AND day = ?
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (self.station_id, month, day))
                row = cursor.fetchone()
                
                if row:
                    return ClimateNormal(
                        station_id=row[0],
                        month=row[1],
                        day=row[2],
                        T_avg_normal=row[3],
                        T_max_normal=row[4],
                        T_min_normal=row[5],
                        precip_normal=row[6],
                        rad_normal=row[7]
                    )
                return None
        except Exception as e:
            print(f"Error fetching climate normal: {e}")
            return None
    
    def get_yoy_data(self, month: int, day: int) -> Optional[YoYReference]:
        """
        获取去年同期实测数据
        
        Args:
            month: 月份 (1-12)
            day: 日期 (1-31)
            
        Returns:
            YoYReference 对象或 None
        """
        from datetime import datetime
        current_year = datetime.now().year
        last_year = current_year - 1
        
        # 构建去年同期日期
        try:
            ref_date = f"{last_year}-{month:02d}-{day:02d}"
        except ValueError:
            return None
        
        query = """
            SELECT station_id, ref_date, T_avg_actual, T_max_actual, T_min_actual,
                   precip_actual, rad_actual, DA_price, D1_price_T_minus_2,
                   spread, decision_made, profit_loss, notes
            FROM yoy_reference
            WHERE station_id = ? AND ref_date = ?
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (self.station_id, ref_date))
                row = cursor.fetchone()
                
                if row:
                    return YoYReference(
                        station_id=row[0],
                        ref_date=row[1],
                        T_avg_actual=row[2],
                        T_max_actual=row[3],
                        T_min_actual=row[4],
                        precip_actual=row[5],
                        rad_actual=row[6],
                        DA_price=row[7],
                        D1_price_T_minus_2=row[8],
                        spread=row[9],
                        decision_made=row[10],
                        profit_loss=row[11],
                        notes=row[12]
                    )
                return None
        except Exception as e:
            print(f"Error fetching YoY data: {e}")
            return None
    
    def calculate_delta_T(self, forecast: Forecast) -> Tuple[Optional[float], Optional[float]]:
        """
        计算 ΔT_max 和 ΔT_avg
        
        ΔT_max = T_max_forecast - T_max_normal_30yr
        ΔT_avg = T_avg_forecast - T_avg_normal_30yr
        
        Args:
            forecast: Forecast 对象，包含预报数据
            
        Returns:
            (ΔT_max, ΔT_avg) 元组
        """
        # 从目标日期提取月日
        from datetime import datetime
        try:
            target_date = datetime.strptime(forecast.target_date, '%Y-%m-%d')
            month = target_date.month
            day = target_date.day
        except ValueError:
            return (None, None)
        
        # 获取 30 年气候均值
        normal = self.get_normal(month, day)
        if normal is None:
            return (None, None)
        
        # 计算偏差
        delta_T_max = None
        delta_T_avg = None
        
        if forecast.T_max_forecast is not None and normal.T_max_normal is not None:
            delta_T_max = round(forecast.T_max_forecast - normal.T_max_normal, 1)
        
        if forecast.T_avg_forecast is not None and normal.T_avg_normal is not None:
            delta_T_avg = round(forecast.T_avg_forecast - normal.T_avg_normal, 1)
        
        return (delta_T_max, delta_T_avg)
    
    def is_supply(self) -> bool:
        """判断是否为送端站点"""
        return self.role == 'supply'
    
    def is_demand(self) -> bool:
        """判断是否为受端站点"""
        return self.role == 'demand'
    
    def __repr__(self) -> str:
        return f"Location(station_id='{self.station_id}', station_name='{self.station_name}', role='{self.role}')"
    
    def __str__(self) -> str:
        return f"{self.station_name} ({self.station_id})"
    
    @classmethod
    def from_db(cls, station_id: str) -> Optional['Location']:
        """
        从数据库加载站点信息
        
        Args:
            station_id: 站点编码
            
        Returns:
            Location 对象或 None
        """
        query = """
            SELECT station_id, station_name, province, latitude, longitude, role
            FROM locations
            WHERE station_id = ? AND is_active = 1
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (station_id,))
                row = cursor.fetchone()
                
                if row:
                    return cls(
                        station_id=row[0],
                        station_name=row[1],
                        province=row[2],
                        latitude=row[3],
                        longitude=row[4],
                        role=row[5]
                    )
                return None
        except Exception as e:
            print(f"Error loading location from DB: {e}")
            return None
    
    @classmethod
    def get_all_active(cls) -> list['Location']:
        """获取所有活跃站点"""
        query = """
            SELECT station_id, station_name, province, latitude, longitude, role
            FROM locations
            WHERE is_active = 1
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query)
                rows = cursor.fetchall()
                
                return [cls(
                    station_id=row[0],
                    station_name=row[1],
                    province=row[2],
                    latitude=row[3],
                    longitude=row[4],
                    role=row[5]
                ) for row in rows]
        except Exception as e:
            print(f"Error fetching all locations: {e}")
            return []