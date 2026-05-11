# 电力交易决策 Agent (模型 A) v24.0
# CSV 数据导入引擎 - 基于需求文档第 7 章

import csv
import codecs
import re
from typing import List, Dict, Any, Optional, Tuple
import sqlite3
from datetime import datetime
import os
from config import DATABASE_PATH, IMPORT_ARCHIVE_DIR


class ImportResult:
    """导入结果类"""
    
    def __init__(self):
        self.success_count = 0
        self.skip_count = 0
        self.error_count = 0
        self.errors = []
        self.warnings = []
    
    def add_success(self):
        self.success_count += 1
    
    def add_skip(self, reason: str):
        self.skip_count += 1
        self.warnings.append(reason)
    
    def add_error(self, row_num: int, original_data: str, reason: str):
        self.error_count += 1
        self.errors.append({
            'row_num': row_num,
            'original_data': original_data,
            'reason': reason
        })
    
    def __str__(self) -> str:
        return f"导入完成: 成功 {self.success_count} 行, 跳过 {self.skip_count} 行, 错误 {self.error_count} 行"


class ImportEngine:
    """
    CSV 数据导入引擎
    
    支持的导入类型:
    - climate_normals: 30年气候基准数据
    - yoy_reference: 去年同期参照数据
    - calendar_risk_dates: 日历风险日期配置
    """
    
    # 中英文列名映射
    COLUMN_MAPPINGS = {
        'climate_normals': {
            'station_id': ['station_id', '站点编码', '站点', 'station', 'id'],
            'month': ['month', '月份', '月', 'm'],
            'day': ['day', '日期', '日', 'd'],
            'T_avg_normal': ['T_avg_normal', '日均温', '平均气温', 'T_avg', 'avg_temp'],
            'T_max_normal': ['T_max_normal', '最高温', '日最高温', 'T_max', 'max_temp'],
            'T_min_normal': ['T_min_normal', '最低温', '日最低温', 'T_min', 'min_temp'],
            'precip_normal': ['precip_normal', '降水量', '降水', 'precip', 'rain'],
            'rad_normal': ['rad_normal', '辐射', '日辐射', 'rad', 'radiation']
        },
        'yoy_reference': {
            'station_id': ['station_id', '站点编码', '站点', 'station', 'id'],
            'ref_date': ['ref_date', '日期', 'date', '日期_2025', '去年日期'],
            'T_avg_actual': ['T_avg_actual', '日均温', '平均气温', 'T_avg', 'avg_temp'],
            'T_max_actual': ['T_max_actual', '最高温', '日最高温', 'T_max', 'max_temp'],
            'T_min_actual': ['T_min_actual', '最低温', '日最低温', 'T_min', 'min_temp'],
            'precip_actual': ['precip_actual', '降水量', '降水', 'precip', 'rain'],
            'rad_actual': ['rad_actual', '辐射', '日辐射', 'rad', 'radiation'],
            'DA_price': ['DA_price', '日前电价', '电价', 'day_ahead', 'da'],
            'D1_price_T_minus_2': ['D1_price_T_minus_2', 'D1合约价', 'D1_price', 'd1'],
            'spread': ['spread', '价差', '差价'],
            'decision_made': ['decision_made', '决策', '仓位', 'position'],
            'profit_loss': ['profit_loss', '盈亏', '收益', 'pl'],
            'notes': ['notes', '备注', '说明']
        },
        'calendar_risk_dates': {
            'risk_date': ['risk_date', '日期', 'date', '风险日期'],
            'risk_level': ['risk_level', '风险等级', '等级', 'level'],
            'risk_reason': ['risk_reason', '原因', '说明', 'reason'],
            'recurrence': ['recurrence', '重复', '周期', 'recur'],
            'is_active': ['is_active', '启用', '激活', 'active']
        }
    }
    
    def __init__(self):
        self.conn = None
    
    def _detect_encoding(self, file_path: str) -> str:
        """
        自动检测文件编码
        
        Args:
            file_path: 文件路径
            
        Returns:
            编码名称 (UTF-8, GBK, GB2312)
        """
        encodings = ['utf-8', 'gbk', 'gb2312']
        
        for encoding in encodings:
            try:
                with open(file_path, 'r', encoding=encoding) as f:
                    f.read(1024)
                    return encoding
            except (UnicodeDecodeError, LookupError):
                continue
        
        return 'utf-8'  # 默认返回 UTF-8
    
    def _strip_unit(self, value: str) -> str:
        """
        剥离数值中的单位字符
        
        Args:
            value: 原始字符串
            
        Returns:
            剥离单位后的纯数字字符串
        """
        if not isinstance(value, str):
            return str(value)
        
        # 移除常见单位
        unit_patterns = [
            r'°C', r'℃', r'度',
            r'mm', r'毫米',
            r'MJ/m²', r'MJ', r'辐射单位',
            r'元/kWh', r'元',
            r'%', r'仓位'
        ]
        
        result = value.strip()
        for pattern in unit_patterns:
            result = result.replace(pattern, '')
        
        # 移除空格和其他非数字字符（保留小数点和负号）
        result = re.sub(r'[^\d.\-]', '', result)
        return result.strip()
    
    def _parse_float(self, value: Any) -> Optional[float]:
        """
        安全解析浮点数值
        
        Args:
            value: 原始值
            
        Returns:
            浮点数值或 None
        """
        if value is None:
            return None
        
        if isinstance(value, float):
            return value
        
        if isinstance(value, int):
            return float(value)
        
        if isinstance(value, str):
            stripped = self._strip_unit(value)
            if stripped == '' or stripped == '-':
                return None
            try:
                return float(stripped)
            except ValueError:
                return None
        
        return None
    
    def _parse_int(self, value: Any) -> Optional[int]:
        """
        安全解析整数值
        
        Args:
            value: 原始值
            
        Returns:
            整数值或 None
        """
        float_val = self._parse_float(value)
        if float_val is None:
            return None
        return int(float_val)
    
    def _parse_date(self, value: Any) -> Optional[str]:
        """
        自适应解析日期
        
        Args:
            value: 原始值
            
        Returns:
            ISO 格式日期字符串 (YYYY-MM-DD) 或 None
        """
        if value is None:
            return None
        
        if isinstance(value, str):
            value = value.strip()
            
            # 尝试多种日期格式
            formats = [
                '%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d',
                '%Y年%m月%d日', '%m月%d日',
                '%d-%m-%Y', '%d/%m/%Y'
            ]
            
            for fmt in formats:
                try:
                    dt = datetime.strptime(value, fmt)
                    return dt.strftime('%Y-%m-%d')
                except ValueError:
                    continue
        
        # 尝试从 Excel 日期序列号解析
        float_val = self._parse_float(value)
        if float_val is not None:
            try:
                # Excel 日期起点是 1900-01-01
                dt = datetime(1899, 12, 30) + datetime.timedelta(days=float_val)
                return dt.strftime('%Y-%m-%d')
            except:
                pass
        
        return None
    
    def _parse_bool(self, value: Any) -> bool:
        """
        解析布尔值
        
        Args:
            value: 原始值
            
        Returns:
            布尔值
        """
        if value is None:
            return False
        
        if isinstance(value, bool):
            return value
        
        if isinstance(value, int):
            return value != 0
        
        if isinstance(value, str):
            val = value.strip().lower()
            return val in ['1', 'true', '是', '启用', 'active', 'yes']
        
        return False
    
    def _map_columns(self, headers: List[str], table_type: str) -> Dict[str, int]:
        """
        映射列名到标准字段名
        
        Args:
            headers: CSV 表头列表
            table_type: 目标表类型
            
        Returns:
            字段名到列索引的映射
        """
        mappings = self.COLUMN_MAPPINGS.get(table_type, {})
        result = {}
        
        for idx, header in enumerate(headers):
            header_lower = header.strip().lower()
            for field_name, aliases in mappings.items():
                if header_lower in [alias.lower() for alias in aliases]:
                    result[field_name] = idx
                    break
        
        return result
    
    def _validate_climate_normal(self, row: Dict[str, Any]) -> Tuple[bool, str]:
        """
        校验气候基准数据行
        
        Args:
            row: 数据行
            
        Returns:
            (是否通过, 错误原因)
        """
        # 必填字段检查
        required = ['station_id', 'month', 'day']
        for field in required:
            if field not in row or row[field] is None:
                return False, f"缺少必填字段: {field}"
        
        # 月份范围检查
        if row['month'] not in range(1, 13):
            return False, f"月份 {row['month']} 无效，必须在 1-12 之间"
        
        # 日期范围检查
        if row['day'] not in range(1, 32):
            return False, f"日期 {row['day']} 无效，必须在 1-31 之间"
        
        # 非法日期组合检查
        try:
            datetime(2024, row['month'], row['day'])
        except ValueError:
            return False, f"日期 {row['month']}/{row['day']} 不存在"
        
        # 温度范围检查 (-30°C ~ 50°C)
        temp_fields = ['T_avg_normal', 'T_max_normal', 'T_min_normal']
        for field in temp_fields:
            if row.get(field) is not None:
                if not (-30 <= row[field] <= 50):
                    return False, f"{field}={row[field]} 超出有效范围 [-30, 50]"
        
        # 辐射范围检查 (0 ~ 35 MJ/m²)
        if row.get('rad_normal') is not None:
            if not (0 <= row['rad_normal'] <= 35):
                return False, f"rad_normal={row['rad_normal']} 超出有效范围 [0, 35]"
        
        # 降水量非负检查
        if row.get('precip_normal') is not None and row['precip_normal'] < 0:
            return False, f"precip_normal={row['precip_normal']} 不能为负数"
        
        return True, ""
    
    def _validate_yoy_reference(self, row: Dict[str, Any]) -> Tuple[bool, str]:
        """
        校验去年同期数据行
        
        Args:
            row: 数据行
            
        Returns:
            (是否通过, 错误原因)
        """
        # 必填字段检查
        required = ['station_id', 'ref_date']
        for field in required:
            if field not in row or row[field] is None:
                return False, f"缺少必填字段: {field}"
        
        # 日期格式检查
        if not re.match(r'^\d{4}-\d{2}-\d{2}$', row['ref_date']):
            return False, f"日期格式无效: {row['ref_date']}"
        
        # 温度范围检查
        temp_fields = ['T_avg_actual', 'T_max_actual', 'T_min_actual']
        for field in temp_fields:
            if row.get(field) is not None:
                if not (-30 <= row[field] <= 50):
                    return False, f"{field}={row[field]} 超出有效范围 [-30, 50]"
        
        # 辐射范围检查
        if row.get('rad_actual') is not None:
            if not (0 <= row['rad_actual'] <= 35):
                return False, f"rad_actual={row['rad_actual']} 超出有效范围 [0, 35]"
        
        # 降水量非负检查
        if row.get('precip_actual') is not None and row['precip_actual'] < 0:
            return False, f"precip_actual={row['precip_actual']} 不能为负数"
        
        return True, ""
    
    def _validate_calendar_risk(self, row: Dict[str, Any]) -> Tuple[bool, str]:
        """
        校验日历风险配置行
        
        Args:
            row: 数据行
            
        Returns:
            (是否通过, 错误原因)
        """
        # 必填字段检查
        if 'risk_date' not in row or row['risk_date'] is None:
            return False, "缺少必填字段: risk_date"
        
        # 日期格式检查
        if not re.match(r'^\d{4}-\d{2}-\d{2}$', row['risk_date']):
            return False, f"日期格式无效: {row['risk_date']}"
        
        # 风险等级校验
        if 'risk_level' in row and row['risk_level'] is not None:
            valid_levels = ['FULL', 'WARNING']
            if row['risk_level'].upper() not in valid_levels:
                return False, f"risk_level={row['risk_level']} 必须是 FULL 或 WARNING"
        
        return True, ""
    
    def _insert_climate_normal(self, row: Dict[str, Any]) -> bool:
        """
        插入气候基准数据行
        
        Args:
            row: 数据行
            
        Returns:
            是否成功
        """
        query = """
            INSERT OR REPLACE INTO climate_normals
            (station_id, month, day, T_avg_normal, T_max_normal, 
             T_min_normal, precip_normal, rad_normal)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """
        
        try:
            cursor = self.conn.cursor()
            cursor.execute(query, (
                row['station_id'],
                row['month'],
                row['day'],
                row.get('T_avg_normal'),
                row.get('T_max_normal'),
                row.get('T_min_normal'),
                row.get('precip_normal'),
                row.get('rad_normal')
            ))
            return True
        except Exception as e:
            print(f"Insert error: {e}")
            return False
    
    def _insert_yoy_reference(self, row: Dict[str, Any]) -> bool:
        """
        插入去年同期数据行
        
        Args:
            row: 数据行
            
        Returns:
            是否成功
        """
        query = """
            INSERT OR REPLACE INTO yoy_reference
            (station_id, ref_date, T_avg_actual, T_max_actual, T_min_actual,
             precip_actual, rad_actual, DA_price, D1_price_T_minus_2,
             spread, decision_made, profit_loss, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        
        try:
            cursor = self.conn.cursor()
            cursor.execute(query, (
                row['station_id'],
                row['ref_date'],
                row.get('T_avg_actual'),
                row.get('T_max_actual'),
                row.get('T_min_actual'),
                row.get('precip_actual'),
                row.get('rad_actual'),
                row.get('DA_price'),
                row.get('D1_price_T_minus_2'),
                row.get('spread'),
                row.get('decision_made'),
                row.get('profit_loss'),
                row.get('notes')
            ))
            return True
        except Exception as e:
            print(f"Insert error: {e}")
            return False
    
    def _insert_calendar_risk(self, row: Dict[str, Any]) -> bool:
        """
        插入日历风险配置行
        
        Args:
            row: 数据行
            
        Returns:
            是否成功
        """
        query = """
            INSERT OR REPLACE INTO calendar_risk_dates
            (risk_date, risk_level, risk_reason, recurrence, is_active)
            VALUES (?, ?, ?, ?, ?)
        """
        
        try:
            cursor = self.conn.cursor()
            cursor.execute(query, (
                row['risk_date'],
                row.get('risk_level', 'FULL'),
                row.get('risk_reason'),
                row.get('recurrence', 'NONE'),
                row.get('is_active', True)
            ))
            return True
        except Exception as e:
            print(f"Insert error: {e}")
            return False
    
    def import_csv(self, file_path: str, table_type: str, 
                   on_duplicate: str = 'replace') -> ImportResult:
        """
        导入 CSV 文件
        
        Args:
            file_path: CSV 文件路径
            table_type: 目标表类型 (climate_normals, yoy_reference, calendar_risk_dates)
            on_duplicate: 重复处理策略 (replace/skip)
            
        Returns:
            ImportResult 对象
        """
        result = ImportResult()
        
        if table_type not in self.COLUMN_MAPPINGS:
            result.add_error(0, file_path, f"不支持的表类型: {table_type}")
            return result
        
        # 检测编码
        encoding = self._detect_encoding(file_path)
        
        try:
            # 连接数据库
            self.conn = sqlite3.connect(DATABASE_PATH)
            
            with open(file_path, 'r', encoding=encoding, newline='') as f:
                reader = csv.reader(f)
                headers = next(reader)
                
                # 映射列名
                column_map = self._map_columns(headers, table_type)
                
                if not column_map:
                    result.add_error(0, str(headers), "无法识别任何列名")
                    return result
                
                # 检查必填字段
                required_fields = {
                    'climate_normals': ['station_id', 'month', 'day'],
                    'yoy_reference': ['station_id', 'ref_date'],
                    'calendar_risk_dates': ['risk_date']
                }
                
                missing_required = [f for f in required_fields[table_type] 
                                   if f not in column_map]
                if missing_required:
                    result.add_error(0, str(headers), f"缺少必填字段: {', '.join(missing_required)}")
                    return result
                
                # 逐行解析
                row_num = 1
                batch_size = 500
                batch_count = 0
                
                for raw_row in reader:
                    row_num += 1
                    original_data = str(raw_row)
                    
                    try:
                        # 解析行数据
                        parsed_row = {}
                        has_data = False
                        
                        for field_name, idx in column_map.items():
                            if idx < len(raw_row):
                                value = raw_row[idx].strip()
                                if value == '':
                                    parsed_row[field_name] = None
                                else:
                                    # 根据字段类型解析
                                    if field_name in ['month', 'day']:
                                        parsed_row[field_name] = self._parse_int(value)
                                    elif field_name in ['T_avg_normal', 'T_max_normal', 'T_min_normal',
                                                       'precip_normal', 'rad_normal',
                                                       'T_avg_actual', 'T_max_actual', 'T_min_actual',
                                                       'precip_actual', 'rad_actual',
                                                       'DA_price', 'D1_price_T_minus_2', 'spread',
                                                       'profit_loss']:
                                        parsed_row[field_name] = self._parse_float(value)
                                    elif field_name in ['ref_date', 'risk_date']:
                                        parsed_row[field_name] = self._parse_date(value)
                                    elif field_name == 'is_active':
                                        parsed_row[field_name] = self._parse_bool(value)
                                    else:
                                        parsed_row[field_name] = value
                                    
                                    if parsed_row[field_name] is not None:
                                        has_data = True
                            else:
                                parsed_row[field_name] = None
                        
                        # 跳过空行
                        if not has_data:
                            result.add_skip(f"第 {row_num} 行: 空行跳过")
                            continue
                        
                        # 数据校验
                        validators = {
                            'climate_normals': self._validate_climate_normal,
                            'yoy_reference': self._validate_yoy_reference,
                            'calendar_risk_dates': self._validate_calendar_risk
                        }
                        
                        is_valid, error_msg = validators[table_type](parsed_row)
                        if not is_valid:
                            result.add_error(row_num, original_data, error_msg)
                            continue
                        
                        # 插入数据
                        inserters = {
                            'climate_normals': self._insert_climate_normal,
                            'yoy_reference': self._insert_yoy_reference,
                            'calendar_risk_dates': self._insert_calendar_risk
                        }
                        
                        if inserters[table_type](parsed_row):
                            result.add_success()
                            batch_count += 1
                            
                            # 每 batch_size 行提交一次
                            if batch_count >= batch_size:
                                self.conn.commit()
                                batch_count = 0
                        else:
                            result.add_error(row_num, original_data, "数据库插入失败")
                    
                    except Exception as e:
                        result.add_error(row_num, original_data, f"解析错误: {str(e)}")
                
                # 提交剩余数据
                if batch_count > 0:
                    self.conn.commit()
            
            # 归档导入文件
            self._archive_file(file_path)
            
        except Exception as e:
            result.add_error(0, file_path, f"文件处理失败: {str(e)}")
        finally:
            if self.conn:
                self.conn.close()
        
        return result
    
    def _archive_file(self, file_path: str):
        """
        归档导入文件
        
        Args:
            file_path: 原始文件路径
        """
        try:
            filename = os.path.basename(file_path)
            # 添加时间戳
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            archive_name = f"{os.path.splitext(filename)[0]}_{timestamp}{os.path.splitext(filename)[1]}"
            archive_path = os.path.join(IMPORT_ARCHIVE_DIR, archive_name)
            
            import shutil
            shutil.copy(file_path, archive_path)
        except Exception as e:
            print(f"归档失败: {e}")
    
    def import_climate_normals(self, file_path: str) -> ImportResult:
        """
        导入 30 年气候基准数据
        
        Args:
            file_path: CSV 文件路径
            
        Returns:
            ImportResult 对象
        """
        return self.import_csv(file_path, 'climate_normals')
    
    def import_yoy_reference(self, file_path: str) -> ImportResult:
        """
        导入去年同期参照数据
        
        Args:
            file_path: CSV 文件路径
            
        Returns:
            ImportResult 对象
        """
        return self.import_csv(file_path, 'yoy_reference')
    
    def import_calendar_risk(self, file_path: str) -> ImportResult:
        """
        导入日历风险日期配置
        
        Args:
            file_path: CSV 文件路径
            
        Returns:
            ImportResult 对象
        """
        return self.import_csv(file_path, 'calendar_risk_dates')