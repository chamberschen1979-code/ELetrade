# 电力交易决策 Agent (模型 A) v24.0
# PriceConfig 类 - 季节逻辑与价格边界配置

from dataclasses import dataclass
from typing import Optional
import sqlite3
from config import DATABASE_PATH


@dataclass
class SeasonInfo:
    """季节信息类"""
    season_type: str        # 'wet' (丰水期), 'dry' (枯水期), 'normal' (平水期)
    season_name: str        # 中文名称
    multiplier: float       # 季节乘数
    description: str        # 描述


@dataclass
class PriceBound:
    """价格边界配置类"""
    station_id: str
    month: int
    price_upper: float      # D1 价格上限 (元/kWh)
    price_lower: float      # D1 价格下限 (元/kWh)
    warning_threshold: float = 0.95  # 警示阈值 (上限的百分比)


class PriceConfig:
    """
    价格配置类：管理季节逻辑和价格边界
    
    季节划分（参考云南水电特性）：
    - 丰水期 (wet): 6-10月，水量充沛，电价较低，multiplier < 1
    - 枯水期 (dry): 12-次年4月，水量较少，电价较高，multiplier > 1
    - 平水期 (normal): 5月、11月，过渡阶段，multiplier ≈ 1
    """
    
    # 季节配置
    SEASON_CONFIG = {
        1: {'type': 'dry', 'name': '枯水期', 'multiplier': 1.2, 'desc': '冬季枯水，电价偏高'},
        2: {'type': 'dry', 'name': '枯水期', 'multiplier': 1.2, 'desc': '冬季枯水，电价偏高'},
        3: {'type': 'dry', 'name': '枯水期', 'multiplier': 1.15, 'desc': '春季枯水末期，电价偏高'},
        4: {'type': 'dry', 'name': '枯水期', 'multiplier': 1.1, 'desc': '春末枯水，电价偏高'},
        5: {'type': 'normal', 'name': '平水期', 'multiplier': 1.0, 'desc': '雨季来临前，电价正常'},
        6: {'type': 'wet', 'name': '丰水期', 'multiplier': 0.85, 'desc': '主汛期，电价偏低'},
        7: {'type': 'wet', 'name': '丰水期', 'multiplier': 0.8, 'desc': '主汛期，电价偏低'},
        8: {'type': 'wet', 'name': '丰水期', 'multiplier': 0.8, 'desc': '主汛期，电价偏低'},
        9: {'type': 'wet', 'name': '丰水期', 'multiplier': 0.85, 'desc': '汛期末期，电价偏低'},
        10: {'type': 'wet', 'name': '丰水期', 'multiplier': 0.9, 'desc': '秋汛，电价略低'},
        11: {'type': 'normal', 'name': '平水期', 'multiplier': 1.0, 'desc': '枯水期来临前，电价正常'},
        12: {'type': 'dry', 'name': '枯水期', 'multiplier': 1.15, 'desc': '冬季枯水开始，电价偏高'}
    }
    
    @classmethod
    def get_season_info(cls, month: int) -> SeasonInfo:
        """
        获取指定月份的季节信息
        
        Args:
            month: 月份 (1-12)
            
        Returns:
            SeasonInfo 对象
        """
        config = cls.SEASON_CONFIG.get(month, {'type': 'normal', 'name': '平水期', 'multiplier': 1.0, 'desc': '未知季节'})
        
        return SeasonInfo(
            season_type=config['type'],
            season_name=config['name'],
            multiplier=config['multiplier'],
            description=config['desc']
        )
    
    @classmethod
    def get_season_multiplier(cls, month: int) -> float:
        """
        获取指定月份的季节乘数
        
        Args:
            month: 月份 (1-12)
            
        Returns:
            季节乘数
        """
        return cls.get_season_info(month).multiplier
    
    @classmethod
    def is_wet_season(cls, month: int) -> bool:
        """判断是否为丰水期"""
        return cls.get_season_info(month).season_type == 'wet'
    
    @classmethod
    def is_dry_season(cls, month: int) -> bool:
        """判断是否为枯水期"""
        return cls.get_season_info(month).season_type == 'dry'
    
    @classmethod
    def is_normal_season(cls, month: int) -> bool:
        """判断是否为平水期"""
        return cls.get_season_info(month).season_type == 'normal'
    
    # ===== 价格边界配置 =====
    
    @classmethod
    def get_price_bound(cls, station_id: str, month: int) -> Optional[PriceBound]:
        """
        获取指定站点和月份的价格边界配置
        
        Args:
            station_id: 站点编码
            month: 月份 (1-12)
            
        Returns:
            PriceBound 对象或 None
        """
        query = """
            SELECT station_id, month, price_upper, price_lower, warning_threshold
            FROM price_bounds
            WHERE station_id = ? AND month = ?
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (station_id, month))
                row = cursor.fetchone()
                
                if row:
                    return PriceBound(
                        station_id=row[0],
                        month=row[1],
                        price_upper=row[2],
                        price_lower=row[3],
                        warning_threshold=row[4] if row[4] else 0.95
                    )
                return None
        except Exception as e:
            print(f"Error fetching price bound: {e}")
            return None
    
    @classmethod
    def check_price_warning(cls, station_id: str, month: int, d1_price: float) -> tuple[bool, float, float]:
        """
        检查 D1 价格是否超过警示阈值
        
        Args:
            station_id: 站点编码
            month: 月份 (1-12)
            d1_price: 当前 D1 价格
            
        Returns:
            (是否需要警示, 上限价格, 当前价格)
        """
        bound = cls.get_price_bound(station_id, month)
        if bound is None:
            return (False, 0.0, d1_price)
        
        warning_price = bound.price_upper * bound.warning_threshold
        return (d1_price >= warning_price, bound.price_upper, d1_price)
    
    @classmethod
    def save_price_bound(cls, bound: PriceBound) -> bool:
        """
        保存价格边界配置
        
        Args:
            bound: PriceBound 对象
            
        Returns:
            是否成功
        """
        query = """
            INSERT OR REPLACE INTO price_bounds
            (station_id, month, price_upper, price_lower, warning_threshold)
            VALUES (?, ?, ?, ?, ?)
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (
                    bound.station_id,
                    bound.month,
                    bound.price_upper,
                    bound.price_lower,
                    bound.warning_threshold
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error saving price bound: {e}")
            return False
    
    @classmethod
    def get_all_price_bounds(cls) -> list[PriceBound]:
        """获取所有价格边界配置"""
        query = """
            SELECT station_id, month, price_upper, price_lower, warning_threshold
            FROM price_bounds
            ORDER BY station_id, month
        """
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query)
                rows = cursor.fetchall()
                
                return [PriceBound(
                    station_id=row[0],
                    month=row[1],
                    price_upper=row[2],
                    price_lower=row[3],
                    warning_threshold=row[4] if row[4] else 0.95
                ) for row in rows]
        except Exception as e:
            print(f"Error fetching all price bounds: {e}")
            return []
    
    @classmethod
    def delete_price_bound(cls, station_id: str, month: int) -> bool:
        """
        删除价格边界配置
        
        Args:
            station_id: 站点编码
            month: 月份
            
        Returns:
            是否成功
        """
        query = "DELETE FROM price_bounds WHERE station_id = ? AND month = ?"
        
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (station_id, month))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting price bound: {e}")
            return False