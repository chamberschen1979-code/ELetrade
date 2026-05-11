# 决策填报页面 - 受端/送端解耦版本
# 仅内存计算，预测数据不入库

import streamlit as st
import sqlite3
from datetime import datetime, timedelta
from models.location import Location, Forecast
from models.price_config import PriceConfig, SeasonInfo
from engine.demand_meltdown import DemandMeltdownEngine
from config import DATABASE_PATH, MELTDOWN_GREEN, MELTDOWN_YELLOW, MELTDOWN_RED
from data.config_store import get_model_mode, get_custom_params, is_custom_mode


def get_historical_precip(station_id: str, days_ago: int) -> float:
    """获取历史实测降雨量（按天数前）"""
    target_date = (datetime.now() - timedelta(days=days_ago)).strftime('%Y-%m-%d')
    
    query = "SELECT precip_actual FROM yoy_reference WHERE station_id = ? AND ref_date = ?"
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (station_id, target_date))
            row = cursor.fetchone()
            return row[0] if row and row[0] is not None else None
    except Exception as e:
        print(f"Error fetching historical precip: {e}")
        return None


def get_historical_precip_by_date(station_id: str, target_date: datetime) -> float:
    """获取指定日期的实测降雨量（自动抓取缺失数据）"""
    date_str = target_date.strftime('%Y-%m-%d')
    
    query = "SELECT precip_actual FROM yoy_reference WHERE station_id = ? AND ref_date = ?"
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (station_id, date_str))
            row = cursor.fetchone()
            
            # 如果数据库中没有数据，尝试从接口抓取
            if row is None or row[0] is None:
                print(f"数据库缺少 {station_id} {date_str} 的数据，尝试自动抓取...")
                weather_data = fetch_and_save_weather(station_id, date_str)
                return weather_data.get('precip_actual')
            
            return row[0]
    except Exception as e:
        print(f"Error fetching historical precip: {e}")
        return None


def fetch_and_save_weather(station_id: str, date_str: str) -> dict:
    """从 Open-Meteo API 抓取天气数据并保存到数据库"""
    import requests
    
    stations = {
        'GZ': {'latitude': 23.13, 'longitude': 113.27},
        'LC': {'latitude': 23.88, 'longitude': 100.08},
        'PE': {'latitude': 22.79, 'longitude': 100.97}
    }
    
    station = stations.get(station_id)
    if not station:
        return {}
    
    params = {
        'latitude': station['latitude'],
        'longitude': station['longitude'],
        'start_date': date_str,
        'end_date': date_str,
        'hourly': '',
        'daily': 'temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,shortwave_radiation_sum',
        'timezone': 'Asia/Shanghai'
    }
    
    try:
        response = requests.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        if 'daily' in data and data['daily']['time']:
            daily = data['daily']
            weather_data = {
                'T_avg_actual': round(daily['temperature_2m_mean'][0], 1),
                'T_max_actual': round(daily['temperature_2m_max'][0], 1),
                'T_min_actual': round(daily['temperature_2m_min'][0], 1),
                'precip_actual': round(daily['precipitation_sum'][0], 1),
                'rad_actual': round(daily['shortwave_radiation_sum'][0], 1)  # MJ/m² (API直接返回)
            }
            
            # 保存到数据库
            query = """
                INSERT OR REPLACE INTO yoy_reference
                (station_id, ref_date, T_avg_actual, T_max_actual, T_min_actual,
                 precip_actual, rad_actual, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query, (
                    station_id, date_str,
                    weather_data['T_avg_actual'],
                    weather_data['T_max_actual'],
                    weather_data['T_min_actual'],
                    weather_data['precip_actual'],
                    weather_data['rad_actual'],
                    '决策页自动补全'
                ))
                conn.commit()
            
            return weather_data
        return {}
    except Exception as e:
        print(f"Error fetching weather: {e}")
        return {}


def get_seasonal_temp_default(month: int, temp_type: str) -> float:
    """根据季节获取温度默认值（广州）"""
    seasonal_temps = {
        1: {'max': 18.0, 'avg': 13.0},
        2: {'max': 19.0, 'avg': 14.0},
        3: {'max': 23.0, 'avg': 18.0},
        4: {'max': 27.0, 'avg': 22.0},
        5: {'max': 31.0, 'avg': 26.0},
        6: {'max': 33.0, 'avg': 28.0},
        7: {'max': 34.0, 'avg': 29.0},
        8: {'max': 34.0, 'avg': 29.0},
        9: {'max': 32.0, 'avg': 27.0},
        10: {'max': 29.0, 'avg': 24.0},
        11: {'max': 25.0, 'avg': 20.0},
        12: {'max': 20.0, 'avg': 15.0}
    }
    return float(seasonal_temps.get(month, {'max': 25.0, 'avg': 20.0})[temp_type])


def get_station_display_name(station_id: str) -> str:
    """获取站点显示名称（包含中文）"""
    station_map = {
        'GZ': 'GZ广州',
        'LC': 'LC临沧',
        'PE': 'PE普洱'
    }
    return station_map.get(station_id, station_id)


def show():
    """显示决策填报页面"""
    if 'decision_result' not in st.session_state:
        st.session_state.decision_result = None
    
    supply_locations = [loc for loc in Location.get_all_active() if loc.is_supply()]
    demand_locations = [loc for loc in Location.get_all_active() if loc.is_demand()]
    
    st.header("📊 决策填报", divider='blue')
    
    # 日期选择区
    col1, col2 = st.columns(2)
    with col1:
        forecast_date = st.date_input("决策日期 (T-2)", datetime.now(), key="forecast_date")
    
    # 目标日期自动计算为决策日期 + 2天
    target_date = forecast_date + timedelta(days=2)
    with col2:
        st.date_input("目标日期 (T)", target_date, key="target_date", disabled=True)
    
    days_ahead = (target_date - datetime.now().date()).days
    
    # 显著显示当前决策针对日期
    st.markdown(f"""
    <div style="background: linear-gradient(135deg, #3b82f6 0%, #1d4ed8 100%); padding: 16px; border-radius: 12px; margin-bottom: 16px;">
        <div style="text-align: center;">
            <span style="color: #fff; font-size: 16px; font-weight: bold;">
                ⚡ 当前决策针对日期：<span style="font-size: 24px;">{target_date.strftime('%Y-%m-%d')}</span> (T日)
            </span>
            <div style="color: #dbeafe; font-size: 12px; margin-top: 4px;">
                请录入 T-2 日发布的 T 日（约 48 小时后）预报数据
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # 站点选择区
    col1, col2 = st.columns(2)
    with col1:
        supply_station_id = st.selectbox(
            "送端站点",
            options=[loc.station_id for loc in supply_locations],
            format_func=lambda x: next((loc.station_name for loc in supply_locations if loc.station_id == x), x),
            key="supply_station"
        )
    with col2:
        demand_station_id = st.selectbox(
            "受端城市",
            options=[loc.station_id for loc in demand_locations],
            format_func=lambda x: next((loc.station_name for loc in demand_locations if loc.station_id == x), x),
            key="demand_station"
        )
    
    # 获取当前模型配置
    model_mode = get_model_mode()
    custom_params = get_custom_params()
    is_custom = is_custom_mode()
    
    # 季节信息
    season_info = PriceConfig.get_season_info(target_date.month)
    
    # 模型模式显示
    model_mode_text = "自定义模型" if is_custom else "标准模型"
    model_mode_color = "#f59e0b" if is_custom else "#10b981"
    st.markdown(f"""
    <div style="background: #f0f9ff; padding: 12px; border-radius: 8px; margin-bottom: 16px;">
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <div>
                <strong>🌤️ 当前季节:</strong> {season_info.season_name} ({season_info.description})
            </div>
            <div>
                <strong>🔧 运行模式:</strong> <span style="color: {model_mode_color}; font-weight: bold;">{model_mode_text}</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # ========== 左右两列布局 ==========
    col_left, col_right = st.columns(2, gap='large')
    
    # ------------------------------
    # 左侧：送端（供应/收益）
    # ------------------------------
    with col_left:
        st.subheader("📡 送端气象", divider='orange')
        st.markdown("**说明：录入送端站点的预报数据**")
        
        # 自动加载的历史数据（只读）- 根据决策日期计算
        st.markdown("**📅 已入库实测数据（只读）—— 降雨量**")
        # T-4 = forecast_date - 2 days (相对于T日)
        t4_date = forecast_date - timedelta(days=2)
        t3_date = forecast_date - timedelta(days=1)
        t4_precip = get_historical_precip_by_date(supply_station_id, t4_date)
        t3_precip = get_historical_precip_by_date(supply_station_id, t3_date)
        
        col1, col2 = st.columns(2)
        with col1:
            st.number_input(f"T-4 日实测降雨 (mm)", value=t4_precip, disabled=True, 
                          key=f"precip_t4_{forecast_date}", label_visibility="collapsed")
            st.caption(f"T-4 日实测 ({t4_date.strftime('%m-%d')})")
        with col2:
            st.number_input(f"T-3 日实测降雨 (mm)", value=t3_precip, disabled=True,
                          key=f"precip_t3_{forecast_date}", label_visibility="collapsed")
            st.caption(f"T-3 日实测 ({t3_date.strftime('%m-%d')})")
        
        # 手动输入区
        st.markdown("**✏️ 预报数据录入**")
        
        # 辐射预报 - 仅保留T日
        st.markdown("**辐射预报**")
        t_rad = st.number_input("T 日辐射 (MJ/m²)", min_value=0.0, max_value=35.0, step=0.1, key="rad_t")
        
        # 降雨预报
        st.markdown("**降雨预报**")
        t2_precip = st.number_input("T-2 日降雨 (mm)", min_value=0.0, max_value=500.0, step=0.1, key="precip_t2_input")
        t1_precip = st.number_input("T-1 日降雨 (mm)", min_value=0.0, max_value=500.0, step=0.1, key="precip_t1_input")
        t_precip = st.number_input("T 日降雨 (mm)", min_value=0.0, max_value=500.0, step=0.1, key="precip_t_input")
    
    # ------------------------------
    # 右侧：受端（需求/风险）
    # ------------------------------
    with col_right:
        st.subheader("🌡️ 受端气象", divider='blue')
        
        # 第一部分：温度预报录入
        st.markdown("**一、温度预报录入**")
        st.markdown("**说明：录入受端城市（广州）的温度预报**")
        
        default_tmax = float(get_seasonal_temp_default(target_date.month, 'max'))
        default_tavg = float(get_seasonal_temp_default(target_date.month, 'avg'))
        gz_T_max = st.number_input("最高温预报 (°C)", min_value=-30.0, max_value=50.0, step=0.1, 
                                   value=default_tmax, key="gz_tmax")
        gz_T_avg = st.number_input("平均温预报 (°C)", min_value=-30.0, max_value=50.0, step=0.1,
                                   value=default_tavg, key="gz_tavg")
        
        # 自动计算 ΔT_avg
        st.markdown("**📊 ΔT 偏离度计算**")
        delta_T_avg = None
        demand_location = Location.from_db(demand_station_id)
        if demand_location:
            target_month = target_date.month
            target_day = target_date.day
            normal = demand_location.get_normal(target_month, target_day)
            if normal and normal.T_avg_normal:
                delta_T_avg = round(gz_T_avg - normal.T_avg_normal, 1)
        
        st.metric("ΔT_avg", f"{delta_T_avg}°C" if delta_T_avg else "N/A")
        
        # 第二部分：熔断判断
        st.markdown("---")
        st.markdown("**二、熔断判断**")
        
        # 获取当前配置参数
        config = get_custom_params()
        
        # 获取季节性熔断阈值（支持自定义）
        season_config = DemandMeltdownEngine.get_season_info(target_date.month)
        delta_T_threshold = config.get('delta_t_threshold', season_config['delta_T_threshold'])
        T_max_threshold = config.get('t_max_threshold', season_config['T_max_threshold'])
        veto_mode = season_config['veto_mode']
        
        # 季节判断
        st.markdown("**🌤️ 当前季节**")
        st.markdown(f"**季节**: {season_config['name']}")
        st.markdown(f"**说明**: {season_config['desc']}")
        
        # 当前季节熔断阈值
        st.markdown("**⚙️ 当前熔断阈值**")
        st.markdown(f"- ΔT 阈值: **{delta_T_threshold}°C**")
        st.markdown(f"- T_max 阈值: **{T_max_threshold}°C**")
        if veto_mode:
            st.markdown(f"- 判定模式: **一票否决** (任一条件满足即熔断)")
        else:
            st.markdown(f"- 判定模式: {'双重条件' if season_config['type'] == 'wet' else '标准'}")
        
        # ΔT_avg 和最高气温判断
        st.markdown("**📈 温度偏离判断**")
        if delta_T_avg is not None:
            st.markdown(f"- ΔT_avg = {delta_T_avg}°C")
            st.markdown(f"- T_max = {gz_T_max}°C")
        
        # 判断结论
        st.markdown("**🎯 熔断结论**")
        if delta_T_avg is not None:
            exceeded_delta_T = delta_T_avg > delta_T_threshold
            exceeded_T_max = gz_T_max > T_max_threshold
            
            # 根据季节类型判断熔断
            is_meltdown = False
            reasons = []
            logic_desc = ""
            
            if season_config['type'] == 'fragile':
                # 脆弱期：OR逻辑 - 任一条件满足即熔断
                is_meltdown = exceeded_delta_T or exceeded_T_max
                logic_desc = "OR"
                if exceeded_delta_T:
                    reasons.append(f"ΔT_avg = {delta_T_avg}°C > {delta_T_threshold}°C")
                if exceeded_T_max:
                    reasons.append(f"T_max = {gz_T_max}°C > {T_max_threshold}°C")
            elif season_config['type'] == 'wet':
                # 丰水期：AND逻辑 - 两个条件都满足才熔断
                is_meltdown = exceeded_delta_T and exceeded_T_max
                logic_desc = "AND"
                if exceeded_delta_T and exceeded_T_max:
                    reasons.append(f"ΔT_avg = {delta_T_avg}°C > {delta_T_threshold}°C")
                    reasons.append(f"T_max = {gz_T_max}°C > {T_max_threshold}°C")
                elif exceeded_delta_T or exceeded_T_max:
                    # 单一条件满足，显示警戒状态
                    is_meltdown = False
                    reasons = []
                    if exceeded_delta_T:
                        reasons.append(f"ΔT_avg = {delta_T_avg}°C > {delta_T_threshold}°C")
                    if exceeded_T_max:
                        reasons.append(f"T_max = {gz_T_max}°C > {T_max_threshold}°C")
                    # 显示警戒状态
                    st.markdown(f"""
                    <div style="background: #fef3c7; padding: 16px; border-radius: 8px; border-left: 4px solid #f59e0b;">
                        <div style="display: flex; align-items: center; justify-content: space-between;">
                            <div>
                                <strong style="color: #d97706; font-size: 18px;">🟡 警戒</strong>
                                <div style="color: #b45309; font-size: 14px; margin-top: 4px;">
                                    判定：单一条件触发，降低置信度
                                </div>
                            </div>
                            <div style="font-size: 36px;">⚠️</div>
                        </div>
                        <div style="margin-top: 10px; padding-top: 10px; border-top: 1px solid #fde68a; color: #92400e; font-size: 13px;">
                            <strong>检测到：</strong><br>
                            {' 或 '.join(reasons)}<br>
                            <strong>判定逻辑：</strong>丰水期需双条件(AND)触发熔断
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    # 跳过后续判断
                    is_meltdown = None  # 表示警戒状态
            else:
                # 枯水期/平水期：OR逻辑
                is_meltdown = exceeded_delta_T or exceeded_T_max
                logic_desc = "OR"
                if exceeded_delta_T:
                    reasons.append(f"ΔT_avg = {delta_T_avg}°C > {delta_T_threshold}°C")
                if exceeded_T_max:
                    reasons.append(f"T_max = {gz_T_max}°C > {T_max_threshold}°C")
            
            # 显示熔断或正常状态
            if is_meltdown is True:
                reason_text = f" {logic_desc} ".join(reasons)
                st.markdown(f"""
                <div style="background: #fee2e2; padding: 16px; border-radius: 8px; border-left: 4px solid #ef4444;">
                    <div style="display: flex; align-items: center; justify-content: space-between;">
                        <div>
                            <strong style="color: #dc2626; font-size: 18px;">🔴 熔断</strong>
                            <div style="color: #991b1b; font-size: 14px; margin-top: 4px;">
                                判定：触发熔断条件
                            </div>
                        </div>
                        <div style="font-size: 36px;">⛔</div>
                    </div>
                    <div style="margin-top: 10px; padding-top: 10px; border-top: 1px solid #fecaca; color: #b91c1c; font-size: 13px;">
                        <strong>触发原因：</strong><br>
                        {reason_text}
                    </div>
                </div>
                """, unsafe_allow_html=True)
            elif is_meltdown is False:
                st.markdown(f"""
                <div style="background: #dcfce7; padding: 16px; border-radius: 8px; border-left: 4px solid #22c55e;">
                    <div style="display: flex; align-items: center; justify-content: space-between;">
                        <div>
                            <strong style="color: #16a34a; font-size: 18px;">🟢 不熔断</strong>
                            <div style="color: #15803d; font-size: 14px; margin-top: 4px;">
                                判定：温度在正常范围内
                            </div>
                        </div>
                        <div style="font-size: 36px;">✓</div>
                    </div>
                    <div style="margin-top: 10px; padding-top: 10px; border-top: 1px solid #bbf7d0; color: #166534; font-size: 13px;">
                        <strong>验证结果：</strong><br>
                        ΔT_avg = {delta_T_avg}°C ≤ {delta_T_threshold}°C 且 T_max = {gz_T_max}°C ≤ {T_max_threshold}°C
                    </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.markdown("""
            <div style="background: #fef3c7; padding: 16px; border-radius: 8px; border-left: 4px solid #f59e0b;">
                <div style="display: flex; align-items: center; justify-content: space-between;">
                    <div>
                        <strong style="color: #d97706; font-size: 18px;">🟡 无法判定</strong>
                        <div style="color: #b45309; font-size: 14px; margin-top: 4px;">
                            缺少气候基准数据
                        </div>
                    </div>
                    <div style="font-size: 36px;">❓</div>
                </div>
                <div style="margin-top: 10px; padding-top: 10px; border-top: 1px solid #fde68a; color: #92400e; font-size: 13px;">
                    <strong>提示：</strong>请先确保已导入气候基准数据
                </div>
            </div>
            """, unsafe_allow_html=True)
    
    # 生成决策按钮
    st.markdown("---")
    if st.button("🚀 生成决策", type="primary", use_container_width=True):
        # 构建降雨链条（T-4 到 T）
        precip_chain = [
            t4_precip or 0,   # T-4
            t3_precip or 0,   # T-3
            t2_precip,        # T-2
            t1_precip,        # T-1
            t_precip          # T
        ]
        
        # 执行决策逻辑
        result = run_decision(
            supply_station_id=supply_station_id,
            demand_station_id=demand_station_id,
            target_date=target_date,
            precip_chain=precip_chain,
            rad_values=[t_rad],  # 仅使用T日辐射
            gz_T_max=gz_T_max,
            gz_T_avg=gz_T_avg,
            season_info=season_info
        )
        st.session_state.decision_result = result
    
    # 显示决策结果
    if st.session_state.decision_result:
        display_decision_result(st.session_state.decision_result)


def run_decision(supply_station_id: str, demand_station_id: str, target_date: datetime,
                 precip_chain: list, rad_values: list, gz_T_max: float, gz_T_avg: float,
                 season_info: SeasonInfo) -> dict:
    """执行决策逻辑"""
    target_month = target_date.month
    target_day = target_date.day
    
    # 获取当前配置参数
    config = get_custom_params()
    model_mode = get_model_mode()
    
    result = {
        'delta_T_max': None,
        'delta_T_avg': None,
        'p0_level': MELTDOWN_GREEN,
        'p0_description': '',
        'rad_value': rad_values[-1],
        'ssi_value': 0,
        'ssi_days': 0,
        'crm_value': False,
        'p1_position': '0%',
        'final_position': '0%',
        'decision_trace': '',
        'season_status': DemandMeltdownEngine.get_season_status_display(target_month),
        'season_color': DemandMeltdownEngine.get_season_color(target_month),
        'model_mode': model_mode,
        'config': config
    }
    
    # ========== P0 层：受端需求熔断 ==========
    p0_trace = "【P0 风险熔断层 - 季节性动态熔断】\n"
    p0_trace += f"  监测站点: {get_station_display_name(demand_station_id)} (受端)\n"
    p0_trace += f"  运行模式: {'自定义模型' if model_mode == 'custom' else '标准模型'}\n"
    
    # 日历风险检测（节假日复工日）
    crm_value = is_calendar_risk(target_date.strftime('%Y-%m-%d'))
    result['crm_value'] = crm_value
    p0_trace += f"  日历风险: {'是' if crm_value else '否'}\n"
    
    # 日历风险熔断（优先级最高）
    if crm_value:
        result['p0_level'] = MELTDOWN_RED
        result['final_position'] = '0%'
        result['decision_trace'] = p0_trace + "【P0 熔断】节假日复工首日，强制空仓控制风险"
        result['strategy_tag'] = '【风险熔断】'
        result['strategy_reason'] = '日历风险'
        result['strategy_action'] = '强制休息，去喝咖啡。'
        return result
    
    # 获取气候基准计算 ΔT
    demand_location = Location.from_db(demand_station_id)
    if demand_location:
        normal = demand_location.get_normal(target_month, target_day)
        if normal and normal.T_max_normal:
            delta_T_max = round(gz_T_max - normal.T_max_normal, 1)
            delta_T_avg = round(gz_T_avg - normal.T_avg_normal, 1) if normal.T_avg_normal else None
            result['delta_T_max'] = delta_T_max
            result['delta_T_avg'] = delta_T_avg
            
            p0_trace += f"  ΔT_max = {gz_T_max}°C - {normal.T_max_normal}°C = {delta_T_max}°C\n"
            
            # 使用 DemandMeltdownEngine 进行季节性熔断判定（支持自定义阈值）
            meltdown_result = DemandMeltdownEngine.evaluate(
                month=target_month,
                delta_T_max=delta_T_max,
                T_max_forecast=gz_T_max,
                custom_delta_T_threshold=config.get('delta_t_threshold'),
                custom_T_max_threshold=config.get('t_max_threshold')
            )
            
            result['p0_level'] = meltdown_result.level
            result['p0_description'] = meltdown_result.message
            
            # 获取当前季节配置用于显示
            season_config = DemandMeltdownEngine.get_season_info(target_month)
            p0_trace += f"  当前季节: {season_config['name']} ({season_config['desc']})\n"
            p0_trace += f"  熔断阈值: ΔT > {season_config['delta_T_threshold']}°C "
            if season_config['type'] == 'wet':
                p0_trace += f"AND T_max > {season_config['T_max_threshold']}°C\n"
            else:
                p0_trace += f"OR T_max > {season_config['T_max_threshold']}°C\n"
            
            if meltdown_result.veto:
                result['final_position'] = '0%'
                result['decision_trace'] = p0_trace + meltdown_result.message
                result['strategy_tag'] = '【风险熔断】'
                result['strategy_reason'] = '受端异常'
                result['strategy_action'] = '强制休息，去喝咖啡。'
                return result
            elif meltdown_result.level == 'YELLOW':
                # 丰水期警戒状态，降低置信度但不熔断
                result['p0_level'] = MELTDOWN_YELLOW
                p0_trace += f"  判定: 🟡 警戒状态，降低置信度\n"
            else:
                p0_trace += f"  判定: ΔT={delta_T_max}°C ≤ {season_config['delta_T_threshold']}°C 且 T_max={gz_T_max}°C ≤ {season_config['T_max_threshold']}°C → 正常放行\n"
        else:
            p0_trace += "  警告: 缺少气候基准数据\n"
            p0_trace += "  判定: ⚪ 无数据 → 正常放行\n"
    
    # ========== P1 层：送端供应逻辑 ==========
    p1_trace = "\n【P1 送端供应逻辑层】\n"
    p1_trace += f"  站点: {get_station_display_name(supply_station_id)}\n"
    p1_trace += f"  季节: {season_info.season_name}\n"
    
    # 辐射判定（使用配置的阈值）
    rad = rad_values[-1]
    rad_weak = config['rad_threshold_weak']
    rad_strong = config['rad_threshold_strong']
    p1_trace += f"  辐射: {rad} MJ/m² (阈值: 弱区<{rad_weak}, 强势≥{rad_strong}) → "
    if rad < rad_weak:
        p1_trace += "无效区\n"
    elif rad < rad_strong:
        p1_trace += "活跃区\n"
    else:
        p1_trace += "强势区\n"
    
    # SSI 判定：使用配置的参数
    EFFECTIVE_RAIN = config['ssi_effective_rain']
    SSI_DAYS_WINDOW = config['ssi_days_window']
    # 使用最近N天
    recent_precip = precip_chain[-SSI_DAYS_WINDOW:]
    effective_days = sum(1 for p in recent_precip if p >= EFFECTIVE_RAIN)
    ssi_value = 1 if effective_days >= 2 else 0
    
    result['ssi_value'] = ssi_value
    result['ssi_days'] = effective_days
    p1_trace += f"  SSI: {ssi_value} ({'饱和' if ssi_value else '未饱和'} - {effective_days}/{SSI_DAYS_WINDOW}天≥{EFFECTIVE_RAIN}mm)\n"
    
    # P0-P5 决策矩阵输出（严格按照PDF规范）
    # P0: 辐射熔断（日历风险已在P0层处理）
    if rad < 18:  # 辐射无效区
        p1_position = '0%'
        p1_trace += "  优先级: P0 (辐射<18 MJ/m²) → 仓位 0%\n"
    # P2-P5: 收益层矩阵
    elif rad >= 20 and ssi_value == 1:
        p1_position = '200%'
        p1_trace += "  优先级: P2 (辐射≥20 且 SSI=1) → 仓位 200%\n"
    elif rad >= 20 and ssi_value == 0:
        p1_position = '100%'
        p1_trace += "  优先级: P3 (辐射≥20 且 SSI=0) → 仓位 100%\n"
    elif 18 <= rad < 20 and ssi_value == 1:
        p1_position = '100%'
        p1_trace += "  优先级: P4 (辐射18-20 且 SSI=1) → 仓位 100%\n"
    elif 18 <= rad < 20 and ssi_value == 0:
        p1_position = '0%'
        p1_trace += "  优先级: P5 (辐射18-20 且 SSI=0) → 仓位 0%\n"
    else:
        p1_position = '0%'
        p1_trace += "  优先级: P0 (未匹配条件) → 仓位 0%\n"
    
    result['p1_position'] = p1_position
    result['final_position'] = p1_position
    
    # 策略标签（根据决策矩阵）
    def get_strategy_tag(position):
        if position == '0%':
            return ('【风险熔断】', '强制休息，去喝咖啡。')
        elif position == '200%':
            return ('【强力信号】', 'P2级 - 辐射强势且土壤饱和，果断重仓。')
        elif position == '100%':
            return ('【常规信号】', 'P3/P4级 - 标准操作。')
        else:
            return ('【未知信号】', '无法确定策略。')
    
    if result['p0_level'] == MELTDOWN_RED:
        result['strategy_tag'] = '【风险熔断】'
        result['strategy_reason'] = '受端异常'
        result['strategy_action'] = '强制休息，去喝咖啡。'
    else:
        tag, action = get_strategy_tag(result['final_position'])
        result['strategy_tag'] = tag
        result['strategy_reason'] = '物理饱和' if result['final_position'] == '200%' else ''
        result['strategy_action'] = action
    
    # 完整追溯
    result['decision_trace'] = p0_trace + p1_trace
    result['decision_trace'] += f"\n\n【最终决策】\n"
    result['decision_trace'] += f"  P0 状态: {'熔断' if result['p0_level'] == MELTDOWN_RED else '放行'}\n"
    result['decision_trace'] += f"  P1 输出: {result['p1_position']}\n"
    result['decision_trace'] += f"  最终仓位: {result['final_position']}\n"
    result['decision_trace'] += f"  策略状态: {result['strategy_tag']}"
    if result['strategy_reason']:
        result['decision_trace'] += f" ({result['strategy_reason']})"
    
    return result


def is_calendar_risk(date_str: str) -> bool:
    """检查日期是否为日历风险日（包含节假日复工日自动检测）"""
    # 首先检查数据库中的风险日期
    try:
        query = "SELECT COUNT(*) FROM calendar_risk_dates WHERE risk_date = ? AND is_active = 1"
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (date_str,))
            if cursor.fetchone()[0] > 0:
                return True
    except Exception as e:
        pass
    
    # 自动检测节假日复工日
    return is_holiday_workday(date_str)


def is_holiday_workday(date_str: str) -> bool:
    """检测是否为节假日后复工首日"""
    from datetime import datetime, timedelta
    import calendar
    
    try:
        target_date = datetime.strptime(date_str, '%Y-%m-%d')
        target_weekday = target_date.weekday()  # 0=周一, 6=周日
        
        # 1. 检测春节复工日（春节假期结束后第一天，通常是正月初七）
        # 获取春节日期（农历正月初一）
        spring_festival = get_spring_festival(target_date.year)
        if spring_festival:
            # 春节假期通常为7天（初一到初七），初八复工
            workday_after_spring = spring_festival + timedelta(days=7)
            # 但如果初八是周末，则顺延到周一
            while workday_after_spring.weekday() >= 5:  # 周六或周日
                workday_after_spring += timedelta(days=1)
            if target_date.date() == workday_after_spring.date():
                return True
        
        # 2. 检测五一劳动节复工日（5月1日假期后第一天）
        may1 = datetime(target_date.year, 5, 1)
        # 五一假期通常为5天（5.1-5.5），5月6日复工
        workday_after_may1 = datetime(target_date.year, 5, 6)
        # 如果6日是周末，顺延到周一
        while workday_after_may1.weekday() >= 5:
            workday_after_may1 += timedelta(days=1)
        if target_date.date() == workday_after_may1.date():
            return True
        
        # 3. 检测国庆节复工日（10月1日假期后第一天）
        # 国庆假期通常为7天（10.1-10.7），10月8日复工
        workday_after_national = datetime(target_date.year, 10, 8)
        # 如果8日是周末，顺延到周一
        while workday_after_national.weekday() >= 5:
            workday_after_national += timedelta(days=1)
        if target_date.date() == workday_after_national.date():
            return True
        
        return False
    except Exception as e:
        return False


def get_spring_festival(year: int) -> datetime:
    """获取指定年份的春节日期（农历正月初一）"""
    # 简化版：使用固定日期映射（实际应该用农历计算）
    spring_festival_dates = {
        2024: datetime(2024, 2, 10),
        2025: datetime(2025, 1, 29),
        2026: datetime(2026, 2, 17),
        2027: datetime(2027, 2, 6),
        2028: datetime(2028, 1, 26),
        2029: datetime(2029, 2, 13),
        2030: datetime(2030, 2, 3)
    }
    return spring_festival_dates.get(year)


def display_decision_result(result: dict):
    """显示决策结果"""
    st.markdown("---")
    st.subheader("🎯 决策结果")
    
    # 显示模型模式
    model_mode = result.get('model_mode', 'standard')
    model_mode_text = "自定义模型" if model_mode == 'custom' else "标准模型"
    model_mode_color = "#f59e0b" if model_mode == 'custom' else "#10b981"
    
    st.markdown(f"""
    <div style="background: #fef3c7; padding: 8px 16px; border-radius: 6px; margin-bottom: 16px; text-align: center;">
        <strong>🔧 当前基于 <span style="color: {model_mode_color}; font-weight: bold;">{model_mode_text}</span> 运行</strong>
    </div>
    """, unsafe_allow_html=True)
    
    # 三个横向均分的卡片：仓位、熔断状态、季节状态
    col_pos, col_status, col_season = st.columns(3)
    
    # 1. 仓位卡片
    tag_colors = {
        '【风险熔断】': '#ef4444',
        '【强力信号】': '#22c55e',
        '【常规信号】': '#3b82f6',
        '【观望信号】': '#eab308',
        '【未知信号】': '#6b7280'
    }
    tag_color = tag_colors.get(result['strategy_tag'], '#6b7280')
    
    # 彻底清理 strategy_action 中的 HTML 标签
    action_text = result['strategy_action']
    # 移除所有 HTML 标签
    import re
    action_clean = re.sub(r'<[^>]*>', '', action_text).strip()
    
    with col_pos:
        st.markdown("**📊 仓位信息**")
        st.markdown(f"""
        <div style="text-align: center; padding: 20px; background: #f0fdf4; border-radius: 12px; min-height: 220px; display: flex; flex-direction: column; justify-content: center;">
            <div style="font-size: 48px; font-weight: bold; color: #22c55e;">
                {result['final_position']}
            </div>
            <div style="font-size: 16px; color: {tag_color}; margin-top: 8px; font-weight: bold;">
                {result['strategy_tag']}
            </div>
            <div style="font-size: 13px; color: #666; margin-top: 4px; font-style: italic;">
                {action_clean}
            </div>
        </div>
        """, unsafe_allow_html=True)
    
    # 2. 熔断状态卡片
    with col_status:
        status_color = {
            MELTDOWN_GREEN: "#22c55e",
            MELTDOWN_YELLOW: "#eab308",
            MELTDOWN_RED: "#ef4444"
        }[result['p0_level']]
        
        status_text = {
            MELTDOWN_GREEN: "🟢 常态",
            MELTDOWN_YELLOW: "🟡 警戒",
            MELTDOWN_RED: "🔴 熔断"
        }[result['p0_level']]
        
        st.markdown("**🔒 熔断状态**")
        st.markdown(f"""
        <div style="text-align: center; padding: 20px; background: #f8fafc; border-radius: 12px; min-height: 220px; display: flex; flex-direction: column; justify-content: center;">
            <div style="font-size: 48px; margin-bottom: 8px;">{status_text.split()[0]}</div>
            <div style="font-size: 16px; color: {status_color}; font-weight: bold;">
                {status_text.split()[1]}
            </div>
        </div>
        """, unsafe_allow_html=True)
    
    # 3. 季节状态卡片
    with col_season:
        st.markdown("**🌤️ 季节状态**")
        st.markdown(f"""
        <div style="text-align: center; padding: 20px; background: #f8fafc; border-radius: 12px; min-height: 220px; display: flex; flex-direction: column; justify-content: center;">
            <div style="font-size: 32px; margin-bottom: 8px;">🌤️</div>
            <div style="font-size: 14px; color: {result.get('season_color', '#6b7280')}; font-weight: bold; line-height: 1.4;">
                {result.get('season_status', '')}
            </div>
        </div>
        """, unsafe_allow_html=True)
    
    # 当前配置参数显示
    if 'config' in result:
        config = result['config']
        st.markdown("---")
        st.subheader("⚙️ 当前参数标准")
        
        col1, col2, col3 = st.columns(3)
        with col1:
            st.markdown("**🌡️ 受端参数**")
            st.markdown(f"- ΔT 阈值: **{config['delta_t_threshold']}°C**")
            st.markdown(f"- T_max 阈值: **{config['t_max_threshold']}°C**")
        
        with col2:
            st.markdown("**💧 送端参数**")
            st.markdown(f"- 有效雨量: **{config['ssi_effective_rain']}mm**")
            st.markdown(f"- 判定窗口: **{config['ssi_days_window']}天**")
        
        with col3:
            st.markdown("**☀️ 光伏参数**")
            st.markdown(f"- 弱区上限: **{config['rad_threshold_weak']}**")
            st.markdown(f"- 强势下限: **{config['rad_threshold_strong']}**")
    
    # 风险警示
    st.markdown("---")
    st.subheader("⚠️ 风险警示 - 广州温度异常度")
    if result['delta_T_max'] is not None:
        delta_T_display = result['delta_T_max']
        config = result.get('config', {})
        delta_t_threshold = config.get('delta_t_threshold', 2.0)
        
        if delta_T_display > delta_t_threshold:
            st.error(f"🔴 ΔT_max = {delta_T_display:.1f}°C（超过设置阈值 {delta_t_threshold}°C），执行 P0 熔断")
        elif delta_T_display > 3:
            st.warning(f"🟡 ΔT_max = {delta_T_display:.1f}°C - 温度偏高")
        else:
            st.success(f"🟢 ΔT_max = {delta_T_display:.1f}°C - 正常范围")
    else:
        st.info("ℹ️ 无法计算 ΔT（缺少基准数据）")
    
    # 决策依据
    st.markdown("---")
    st.subheader("📋 P1 物理模型输出")
    
    config = result.get('config', {})
    ssi_days_window = config.get('ssi_days_window', 3)
    effective_rain = config.get('ssi_effective_rain', 2.0)
    
    st.markdown(f"- **辐射**: {result['rad_value']} MJ/m²")
    st.markdown(f"- **SSI**: {'饱和' if result['ssi_value'] == 1 else '未饱和'} ({result['ssi_days']}/{ssi_days_window}天≥{effective_rain}mm)")
    st.markdown(f"- **日历风险**: {'是' if result['crm_value'] else '否'}")
    st.markdown(f"- **P1 输出**: {result['p1_position']}")
    
    # 决策追溯
    with st.expander("📝 查看完整追溯"):
        st.text(result['decision_trace'])