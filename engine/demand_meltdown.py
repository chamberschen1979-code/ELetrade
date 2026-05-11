# 电力交易决策 Agent (模型 A) v24.0
# demand_meltdown.py - 需求端熔断引擎
# 实现季节性动态熔断机制

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class MeltdownResult:
    """熔断结果类"""
    veto: bool = False              # 是否一票否决
    level: str = 'GREEN'           # 熔断级别: GREEN/YELLOW/RED
    delta_T_max: float = 0.0       # 温度偏离度
    T_max_forecast: float = 0.0    # 预报最高温
    threshold_delta_T: float = 0.0  # 当前阈值 (ΔT)
    threshold_T_max: float = 0.0   # 当前阈值 (T_max)
    season_type: str = ''          # 季节类型
    season_name: str = ''          # 季节名称
    season_description: str = ''   # 季节描述
    confidence_penalty: int = 0    # 置信度惩罚
    message: str = ''              # 决策话术


class DemandMeltdownEngine:
    """
    需求端熔断引擎 - 实现季节性动态熔断机制
    
    云南的季节划分：
    - 平水变温期 (4-5月): 不确定性高，需求熔断，控制仓位
    - 丰水高温期 (6-10月): 水量充沛，供给主导，需求确定性高
    - 枯水低温期 (11-3月): 冬季枯水，供给主导，需求确定性高
    
    核心逻辑：
    - 丰水高温、枯水低温期：供给主导，需求确定性高，无需求熔断
    - 平水变温期：不确定性高，需求熔断机制生效
    """
    
    # 季节配置
    # 4-5月：平水变温期 - 不确定性高，需求熔断
    # 6-10月：丰水高温期 - 供给主导，需求确定性高
    # 11-3月：枯水低温期 - 供给主导，需求确定性高
    SEASON_CONFIG = {
        1: {'type': 'dry', 'name': '枯水低温期', 'desc': '冬季枯水', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        2: {'type': 'dry', 'name': '枯水低温期', 'desc': '冬季枯水', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        3: {'type': 'dry', 'name': '枯水低温期', 'desc': '枯水期末期', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        4: {'type': 'transition', 'name': '平水变温期', 'desc': '枯丰交界·气温突变期', 'delta_T_threshold': 2.0, 'T_max_threshold': 30.0, 'veto_mode': True, 'confidence_penalty': 20},
        5: {'type': 'transition', 'name': '平水变温期', 'desc': '枯丰交界·气温突变期', 'delta_T_threshold': 2.0, 'T_max_threshold': 30.0, 'veto_mode': True, 'confidence_penalty': 20},
        6: {'type': 'wet', 'name': '丰水高温期', 'desc': '主汛期', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        7: {'type': 'wet', 'name': '丰水高温期', 'desc': '主汛期', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        8: {'type': 'wet', 'name': '丰水高温期', 'desc': '主汛期', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        9: {'type': 'wet', 'name': '丰水高温期', 'desc': '汛期末期', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        10: {'type': 'wet', 'name': '丰水高温期', 'desc': '秋汛期', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        11: {'type': 'dry', 'name': '枯水低温期', 'desc': '枯水来临', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0},
        12: {'type': 'dry', 'name': '枯水低温期', 'desc': '冬季枯水开始', 'delta_T_threshold': 999.0, 'T_max_threshold': 999.0, 'veto_mode': False, 'confidence_penalty': 0}
    }
    
    @classmethod
    def get_season_info(cls, month: int) -> dict:
        """获取指定月份的季节配置"""
        return cls.SEASON_CONFIG.get(month, cls.SEASON_CONFIG[1])
    
    @classmethod
    def evaluate(cls, month: int, delta_T_max: float, T_max_forecast: float, 
                 custom_delta_T_threshold: float = None, custom_T_max_threshold: float = None) -> MeltdownResult:
        """
        执行需求端熔断评估
        
        Args:
            month: 当前月份 (1-12)
            delta_T_max: 最高温偏离度 (T_max_forecast - T_max_normal)
            T_max_forecast: 预报最高温
            custom_delta_T_threshold: 自定义 ΔT 熔断阈值（可选）
            custom_T_max_threshold: 自定义 T_max 熔断阈值（可选）
        
        Returns:
            MeltdownResult 对象
        """
        season = cls.get_season_info(month)
        
        # 使用自定义阈值或默认阈值
        delta_T_threshold = custom_delta_T_threshold if custom_delta_T_threshold is not None else season['delta_T_threshold']
        T_max_threshold = custom_T_max_threshold if custom_T_max_threshold is not None else season['T_max_threshold']
        
        result = MeltdownResult(
            delta_T_max=delta_T_max,
            T_max_forecast=T_max_forecast,
            threshold_delta_T=delta_T_threshold,
            threshold_T_max=T_max_threshold,
            season_type=season['type'],
            season_name=season['name'],
            season_description=season['desc'],
            confidence_penalty=season['confidence_penalty']
        )
        
        # 创建自定义季节配置用于消息生成
        custom_season = season.copy()
        custom_season['delta_T_threshold'] = delta_T_threshold
        custom_season['T_max_threshold'] = T_max_threshold
        
        # 熔断判定逻辑
        exceeded_delta_T = delta_T_max > delta_T_threshold
        exceeded_T_max = T_max_forecast > T_max_threshold
        
        if season['type'] == 'transition':
            # 交界期（4-5月）：需求主导，熔断条件极严苛，一票否决
            if exceeded_delta_T or exceeded_T_max:
                result.veto = True
                result.level = 'RED'
                result.message = cls._generate_transition_message(month, delta_T_max, T_max_forecast, custom_season)
            else:
                result.level = 'GREEN'
                result.message = cls._generate_normal_message(month, delta_T_max, T_max_forecast, custom_season)
                
        elif season['type'] == 'wet':
            # 丰水期：水量充沛，供给过剩，暂不设置熔断条件
            result.level = 'GREEN'
            result.message = cls._generate_wet_message(month, delta_T_max, T_max_forecast, custom_season)
                
        elif season['type'] == 'dry':
            # 枯水期（供给主导）：阈值较宽松
            if exceeded_delta_T or exceeded_T_max:
                result.veto = True
                result.level = 'RED'
                result.message = cls._generate_dry_message(month, delta_T_max, T_max_forecast, custom_season)
            else:
                result.level = 'GREEN'
                result.message = cls._generate_normal_message(month, delta_T_max, T_max_forecast, custom_season)
                
        else:
            # 平水期：标准熔断
            if exceeded_delta_T or exceeded_T_max:
                result.veto = True
                result.level = 'RED'
                result.message = cls._generate_standard_message(month, delta_T_max, T_max_forecast, custom_season)
            else:
                result.level = 'GREEN'
                result.message = cls._generate_normal_message(month, delta_T_max, T_max_forecast, custom_season)
        
        return result
    
    @classmethod
    def _generate_transition_message(cls, month: int, delta_T_max: float, T_max_forecast: float, season: dict) -> str:
        """生成平水变温期熔断消息（需求熔断）"""
        reasons = []
        if delta_T_max > season['delta_T_threshold']:
            reasons.append(f"ΔT = {delta_T_max:.1f}°C (阈值: {season['delta_T_threshold']}°C)")
        if T_max_forecast > season['T_max_threshold']:
            reasons.append(f"T_max = {T_max_forecast:.1f}°C (阈值: {season['T_max_threshold']}°C)")
        
        return (
            f"【P0 熔断】当前为 {month}月{season['desc']}，需求熔断机制生效。\n"
            f"  触发条件: {', '.join(reasons)}\n"
            f"  动作: 🔴 一票否决，强制空仓控制风险"
        )
    
    @classmethod
    def _generate_wet_message(cls, month: int, delta_T_max: float, T_max_forecast: float, season: dict) -> str:
        """生成丰水高温期消息（供给主导，无需求熔断）"""
        return (
            f"【P0 放行】当前为 {month}月{season['desc']}，供给主导，需求确定性高。\n"
            f"  ΔT = {delta_T_max:.1f}°C\n"
            f"  T_max = {T_max_forecast:.1f}°C\n"
            f"  动作: 🟢 无需求熔断条件"
        )
    
    @classmethod
    def _generate_dry_message(cls, month: int, delta_T_max: float, T_max_forecast: float, season: dict) -> str:
        """生成枯水低温期消息（供给主导，无需求熔断）"""
        return (
            f"【P0 放行】当前为 {month}月{season['desc']}，供给主导，需求确定性高。\n"
            f"  ΔT = {delta_T_max:.1f}°C\n"
            f"  T_max = {T_max_forecast:.1f}°C\n"
            f"  动作: 🟢 无需求熔断条件"
        )
    
    @classmethod
    def _generate_standard_message(cls, month: int, delta_T_max: float, T_max_forecast: float, season: dict) -> str:
        """生成标准熔断消息（平水期）"""
        reasons = []
        if delta_T_max > season['delta_T_threshold']:
            reasons.append(f"ΔT = {delta_T_max:.1f}°C (阈值: {season['delta_T_threshold']}°C)")
        if T_max_forecast > season['T_max_threshold']:
            reasons.append(f"T_max = {T_max_forecast:.1f}°C (阈值: {season['T_max_threshold']}°C)")
        
        return (
            f"【P0 熔断】当前为 {month}月{season['desc']}，执行标准熔断。\n"
            f"  触发条件: {', '.join(reasons)}\n"
            f"  动作: 🔴 强制空仓"
        )
    
    @classmethod
    def _generate_normal_message(cls, month: int, delta_T_max: float, T_max_forecast: float, season: dict) -> str:
        """生成正常状态消息"""
        return (
            f"【P0 放行】当前为 {month}月{season['desc']}。\n"
            f"  ΔT = {delta_T_max:.1f}°C (阈值: {season['delta_T_threshold']}°C)\n"
            f"  T_max = {T_max_forecast:.1f}°C (阈值: {season['T_max_threshold']}°C)\n"
            f"  动作: 🟢 正常放行"
        )
    
    @classmethod
    def get_season_status_display(cls, month: int) -> str:
        """获取季节状态显示文本"""
        season = cls.get_season_info(month)
        return f"{month}月·{season['desc']}"
    
    @classmethod
    def get_season_color(cls, month: int) -> str:
        """获取季节状态颜色"""
        season = cls.get_season_info(month)
        color_map = {
            'transition': '#ef4444',  # 红色 - 交界期（需求主导，风险高）
            'wet': '#22c55e',      # 绿色 - 丰水期
            'dry': '#eab308',      # 黄色 - 枯水期
            'normal': '#6b7280'    # 灰色 - 平水期
        }
        return color_map.get(season['type'], '#6b7280')
    
    @classmethod
    def get_season_description(cls, month: int) -> str:
        """获取季节熔断阈值描述"""
        season = cls.get_season_info(month)
        veto_text = "（一票否决模式）" if season['veto_mode'] else ""
        
        return f"🌡️ 熔断阈值: ΔT > {season['delta_T_threshold']}°C OR T_max > {season['T_max_threshold']}°C {veto_text}"
