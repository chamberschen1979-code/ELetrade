# 电力交易决策 Agent (模型 A) v24.0 - 配置文件
# 基于需求文档附录 B 的阈值参数配置表

import os

# ==================== 路径配置 ====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
SQL_DIR = os.path.join(BASE_DIR, 'sql')
LOGS_DIR = os.path.join(BASE_DIR, 'logs')

# 数据库路径
DATABASE_PATH = os.path.join(DATA_DIR, 'trading_model_a.db')
SCHEMA_PATH = os.path.join(SQL_DIR, 'schema.sql')

# 导入文件归档路径
IMPORT_ARCHIVE_DIR = os.path.join(DATA_DIR, 'imports')

# ==================== 阈值参数配置 ====================

# 辐射阈值 (MJ/m²)
RAD_THRESHOLD_WEAK = 18      # 辐射弱区上限
RAD_THRESHOLD_STRONG = 20    # 辐射强势区下限

# 土壤饱和指数 (SSI) 参数
SSI_CONSECUTIVE_DAYS = 2     # 触发饱和的连续降雨天数
SSI_DURATION_DAYS = 3        # 饱和状态持续时间

# 受端需求熔断阈值 (°C)
DELTA_T_YELLOW_MIN = 2.0     # 黄色警戒 ΔT 下限
DELTA_T_RED_MIN = 4.0        # 红色熔断 ΔT 下限
T_MAX_RED_ABSOLUTE = 31.0    # 红色熔断绝对温阈值

# YoY 同比微调阈值 (°C)
YOY_COLDER_THRESHOLD = -2.0  # "今年更冷"判定阈值
YOY_HOTTER_THRESHOLD = 2.0   # "今年更热"判定阈值

# 仓位配置
MAX_POSITION = 200           # 仓位上限
POSITION_LEVELS = ['0%', '50%', '100%', '150%', '200%']  # 五档仓位

# 风控参数
STOP_LOSS_RATIO = 0.05       # 单日止损比例
CONSECUTIVE_LOSS_HALT = 2    # 连亏熔断天数

# ==================== 决策优先级 ====================
PRIORITY_P0 = "P0 - 受端需求熔断"  # 安全规则，一票否决
PRIORITY_P1 = "P1 - 送端供应逻辑"  # 盈利规则
PRIORITY_P2 = "P2 - YoY 趋势微调"  # 增强规则
PRIORITY_P3 = "P3 - 风险管理覆盖"  # 风控规则

# ==================== 熔断等级 ====================
MELTDOWN_GREEN = "GREEN"     # 常态，正常放行
MELTDOWN_YELLOW = "YELLOW"   # 警戒，仓位减半
MELTDOWN_RED = "RED"         # 熔断，强制空仓

# ==================== YoY 信号类型 ====================
YOY_COLDER = "COLDER"        # 今年更冷
YOY_SAME = "SAME"            # 与去年持平
YOY_HOTTER = "HOTTER"        # 今年更热

# ==================== 系统版本 ====================
VERSION = "V0"
SYSTEM_NAME = "云南电力期货交易决策模型"

# ==================== 初始化目录 ====================
def init_directories():
    """确保所有必要目录存在"""
    for dir_path in [DATA_DIR, SQL_DIR, LOGS_DIR, IMPORT_ARCHIVE_DIR]:
        os.makedirs(dir_path, exist_ok=True)