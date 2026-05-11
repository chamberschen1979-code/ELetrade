# 电力交易决策 Agent (模型 A) v24.0
# 配置存储模块 - 持久化存储用户自定义参数

import json
import os
from typing import Dict, Any, Optional
from config import DATA_DIR

CONFIG_FILE_PATH = os.path.join(DATA_DIR, 'model_config.json')

# 标准模型参数（默认值）
STANDARD_CONFIG = {
    # 模型模式: 'standard' 或 'custom'
    'model_mode': 'standard',
    
    # 受端参数
    'delta_t_threshold': 2.0,       # ΔT 熔断阈值 (°C)
    't_max_threshold': 30.0,        # T_max 熔断阈值 (°C)
    
    # 送端参数
    'ssi_effective_rain': 2.0,      # SSI 有效雨量阈值 (mm)
    'ssi_days_window': 3,           # 判定天数窗口
    
    # 光伏参数
    'rad_threshold_weak': 18.0,     # 辐射弱区上限 (MJ/m²)
    'rad_threshold_strong': 20.0,   # 辐射强势区下限 (MJ/m²)
}


def load_config() -> Dict[str, Any]:
    """加载配置文件，若不存在则创建默认配置"""
    if os.path.exists(CONFIG_FILE_PATH):
        try:
            with open(CONFIG_FILE_PATH, 'r', encoding='utf-8') as f:
                config = json.load(f)
            # 合并缺失的默认值
            for key, value in STANDARD_CONFIG.items():
                if key not in config:
                    config[key] = value
            return config
        except Exception as e:
            print(f"加载配置失败，使用默认配置: {e}")
            return STANDARD_CONFIG.copy()
    else:
        # 创建默认配置文件
        save_config(STANDARD_CONFIG)
        return STANDARD_CONFIG.copy()


def save_config(config: Dict[str, Any]) -> bool:
    """保存配置到文件"""
    try:
        with open(CONFIG_FILE_PATH, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"保存配置失败: {e}")
        return False


def get_model_mode() -> str:
    """获取当前模型模式"""
    config = load_config()
    return config.get('model_mode', 'standard')


def set_model_mode(mode: str) -> bool:
    """设置模型模式"""
    if mode not in ['standard', 'custom']:
        return False
    config = load_config()
    config['model_mode'] = mode
    return save_config(config)


def get_custom_params() -> Dict[str, Any]:
    """获取自定义参数"""
    config = load_config()
    return {
        'delta_t_threshold': config.get('delta_t_threshold', STANDARD_CONFIG['delta_t_threshold']),
        't_max_threshold': config.get('t_max_threshold', STANDARD_CONFIG['t_max_threshold']),
        'ssi_effective_rain': config.get('ssi_effective_rain', STANDARD_CONFIG['ssi_effective_rain']),
        'ssi_days_window': config.get('ssi_days_window', STANDARD_CONFIG['ssi_days_window']),
        'rad_threshold_weak': config.get('rad_threshold_weak', STANDARD_CONFIG['rad_threshold_weak']),
        'rad_threshold_strong': config.get('rad_threshold_strong', STANDARD_CONFIG['rad_threshold_strong']),
    }


def save_custom_params(params: Dict[str, Any]) -> bool:
    """保存自定义参数"""
    config = load_config()
    config['model_mode'] = 'custom'
    
    # 验证并保存参数
    if 'delta_t_threshold' in params:
        config['delta_t_threshold'] = float(params['delta_t_threshold'])
    if 't_max_threshold' in params:
        config['t_max_threshold'] = float(params['t_max_threshold'])
    if 'ssi_effective_rain' in params:
        config['ssi_effective_rain'] = float(params['ssi_effective_rain'])
    if 'ssi_days_window' in params:
        config['ssi_days_window'] = int(params['ssi_days_window'])
    if 'rad_threshold_weak' in params:
        config['rad_threshold_weak'] = float(params['rad_threshold_weak'])
    if 'rad_threshold_strong' in params:
        config['rad_threshold_strong'] = float(params['rad_threshold_strong'])
    
    return save_config(config)


def reset_to_standard() -> bool:
    """重置为标准模型配置"""
    return save_config(STANDARD_CONFIG.copy())


def is_custom_mode() -> bool:
    """检查是否为自定义模式"""
    return get_model_mode() == 'custom'