# 回测复盘页面 - 纯净实测驱动版本

import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime, timedelta
from config import DATABASE_PATH
from engine.demand_meltdown import DemandMeltdownEngine
from data.config_store import get_model_mode, get_custom_params, is_custom_mode


def show():
    """显示回测页面"""
    st.header("📈 策略回测", divider='blue')
    
    # 获取当前模型配置
    model_mode = get_model_mode()
    is_custom = is_custom_mode()
    custom_params = get_custom_params()
    
    # 模型模式显示
    model_mode_text = "自定义模型" if is_custom else "标准模型"
    model_mode_color = "#f59e0b" if is_custom else "#10b981"
    
    st.markdown(f"""
    <div style="background: #fef3c7; padding: 8px 16px; border-radius: 6px; margin-bottom: 16px; text-align: center;">
        <strong>🔧 当前基于 <span style="color: {model_mode_color}; font-weight: bold;">{model_mode_text}</span> 运行回测</strong>
    </div>
    """, unsafe_allow_html=True)
    
    # 日期范围选择
    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("开始日期", datetime.now() - timedelta(days=90), key="backtest_start")
    with col2:
        end_date = st.date_input("结束日期", datetime.now(), key="backtest_end")
    
    # 站点选择
    stations = get_stations()
    if stations:
        # 默认选择临沧（LC开头）
        default_idx = next((i for i, s in enumerate(stations) if s.startswith('LC')), 0)
        selected_station = st.selectbox("选择站点", stations, index=default_idx)
    else:
        st.warning("请先添加站点数据")
        return
    
    # 运行回测按钮
    if st.button("🚀 运行回测", type="primary", use_container_width=True):
        with st.spinner("正在执行回测..."):
            results, audit_info = run_backtest(selected_station, start_date, end_date)
            
            # 数据审计（仅当有有效审计信息时显示）
            if audit_info and 'total_days' in audit_info:
                display_data_audit(audit_info)
            
            if not results.empty:
                display_backtest_results(results)
            else:
                st.warning("回测结果为空，请检查数据")


def get_stations():
    """获取所有送端站点（排除受端）"""
    query = "SELECT station_id, station_name FROM locations WHERE role = 'supply' ORDER BY station_id"
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            return [f"{row[0]}{row[1]}" for row in cursor.fetchall()]
    except Exception as e:
        st.error(f"获取站点失败: {e}")
        return []


def run_backtest(station_id: str, start_date: datetime, end_date: datetime) -> tuple:
    """运行回测，返回结果和审计信息"""
    pure_station_id = station_id[:2]
    
    # 查询历史数据，需要包含T-2日的数据，所以起始日期往前推2天
    extended_start_date = start_date - timedelta(days=2)
    
    # 查询送端站点（临沧/普洱）的数据
    query_supply = """
        SELECT ref_date, rad_actual, precip_actual, D1_price_T_minus_2, DA_price, RT_price
        FROM yoy_reference
        WHERE station_id = ? AND ref_date BETWEEN ? AND ?
        ORDER BY ref_date
    """
    
    # 获取受端站点（从数据库获取第一个受端站点）
    def get_demand_station():
        query = "SELECT station_id FROM locations WHERE role = 'demand' ORDER BY station_id LIMIT 1"
        try:
            with sqlite3.connect(DATABASE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(query)
                row = cursor.fetchone()
                return row[0] if row else 'GZ'  # 默认广州
        except Exception as e:
            return 'GZ'  # 默认广州
    
    demand_station_id = get_demand_station()
    
    # 查询受端站点的天气数据（用于熔断判断）
    query_demand = f"""
        SELECT ref_date, T_max_actual, T_avg_actual
        FROM yoy_reference
        WHERE station_id = ? AND ref_date BETWEEN ? AND ?
        ORDER BY ref_date
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            # 获取送端数据
            df_supply = pd.read_sql(
                query_supply, 
                conn, 
                params=(pure_station_id, extended_start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d'))
            )
            
            # 获取受端数据用于熔断判断
            df_demand = pd.read_sql(
                query_demand, 
                conn, 
                params=(demand_station_id, extended_start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d'))
            )
        
        # 合并送端和受端数据
        df = df_supply.merge(df_demand, on='ref_date', how='left')
        
        # 将日期转换为一致的格式
        df['ref_date'] = pd.to_datetime(df['ref_date'])
        start_dt = pd.to_datetime(start_date)
        end_dt = pd.to_datetime(end_date)
        
        # 数据审计（使用原始日期范围）
        filtered_df_for_audit = df[(df['ref_date'] >= start_dt) & (df['ref_date'] <= end_dt)]
        audit_info = audit_data_quality(filtered_df_for_audit, start_date, end_date)
        
        if df.empty:
            return pd.DataFrame(), audit_info
        
        # 获取配置参数
        config = get_custom_params()
        EFFECTIVE_RAIN = config['ssi_effective_rain']
        SSI_DAYS_WINDOW = config['ssi_days_window']
        
        # 计算每日决策
        # 根据配置的窗口天数，动态生成前N天的降雨数据
        for day_offset in range(1, SSI_DAYS_WINDOW):
            df[f'precip_T_minus_{day_offset}'] = df['precip_actual'].shift(day_offset)
        
        # 计算SSI（N天窗口内>=2次有效降雨，且判定日必须下雨超过阈值）
        def calculate_ssi_base(row):
            if pd.isna(row['precip_actual']) or row['precip_actual'] < EFFECTIVE_RAIN:
                return 0
            # 统计N天窗口内的有效降雨次数
            precip_values = [row['precip_actual']]
            for day_offset in range(1, SSI_DAYS_WINDOW):
                val = row.get(f'precip_T_minus_{day_offset}')
                if pd.notna(val):
                    precip_values.append(val)
            effective_count = sum(1 for p in precip_values if p >= EFFECTIVE_RAIN)
            return 1 if effective_count >= 2 else 0
        
        df['ssi_base'] = df.apply(calculate_ssi_base, axis=1)
        
        # SSI延续逻辑：当ssi_base=1时，饱和状态持续N天（包括判定日当天）
        df['T日土壤饱和度(SSI)'] = 0
        ssi_active_until = -1  # 记录饱和状态持续到哪一天（索引）
        
        for i in range(len(df)):
            # 如果当天触发饱和，重置延续计数器（持续到i + SSI_DAYS_WINDOW - 1，共N天）
            if df.loc[i, 'ssi_base'] == 1:
                ssi_active_until = i + SSI_DAYS_WINDOW - 1
            
            # 如果当前在饱和延续期内，SSI=1
            if i <= ssi_active_until:
                df.loc[i, 'T日土壤饱和度(SSI)'] = 1
        
        # 计算熔断风险、决策判定、仓位（使用已计算的SSI）
        df[['熔断风险', '决策判定', '决策仓位']] = df.apply(calculate_full_decision_with_ssi, axis=1, result_type='expand')
        
        # 计算收益相关字段
        df['价差(D1-DA)'] = df.apply(lambda row: row['D1_price_T_minus_2'] - row['DA_price'] if pd.notna(row['D1_price_T_minus_2']) and pd.notna(row['DA_price']) else 0, axis=1)
        # 套利收益率 = (价差 / T-2日D1合约价) * 仓位比例 * 100%
        df['套利收益率(%)'] = df.apply(lambda row: (row['价差(D1-DA)'] / row['D1_price_T_minus_2'] * float(row['决策仓位'].replace('%', '')) / 100 * 100) if pd.notna(row['D1_price_T_minus_2']) and row['D1_price_T_minus_2'] != 0 else 0, axis=1)
        df['profit'] = df.apply(calculate_profit_with_position, axis=1)
        df['cumulative_profit'] = df['profit'].cumsum()
        
        # 只返回原始日期范围内的数据
        df = df[(df['ref_date'] >= start_dt) & (df['ref_date'] <= end_dt)]
        
        return df, audit_info
        
    except Exception as e:
        st.error(f"回测执行失败: {e}")
        return pd.DataFrame(), {}


def audit_data_quality(df: pd.DataFrame, start_date: datetime, end_date: datetime) -> dict:
    """审计数据完整性"""
    total_days = (end_date - start_date).days + 1
    available_days = len(df)
    missing_days = total_days - available_days
    
    # 检查缺失的日期
    if not df.empty:
        df['ref_date'] = pd.to_datetime(df['ref_date'])
        date_range = pd.date_range(start=start_date, end=end_date)
        missing_dates = date_range[~date_range.isin(df['ref_date'])]
        missing_date_list = [d.strftime('%Y-%m-%d') for d in missing_dates]
    else:
        missing_date_list = []
    
    # 检查数据完整性
    complete_rows = len(df.dropna(subset=['T_max_actual', 'rad_actual', 'DA_price']))
    incomplete_rows = len(df) - complete_rows
    
    # 找出不完整的记录
    incomplete_records = []
    for _, row in df.iterrows():
        issues = []
        if pd.isna(row['T_max_actual']):
            issues.append('缺少温度')
        if pd.isna(row['rad_actual']):
            issues.append('缺少辐射')
        if pd.isna(row['DA_price']):
            issues.append('缺少DA价格')
        if issues:
            incomplete_records.append({
                'date': row['ref_date'].strftime('%Y-%m-%d'),
                'issues': issues
            })
    
    return {
        'total_days': total_days,
        'available_days': available_days,
        'missing_days': missing_days,
        'missing_dates': missing_date_list,
        'complete_rows': complete_rows,
        'incomplete_rows': incomplete_rows,
        'incomplete_records': incomplete_records[:10]  # 最多显示10条
    }


def display_data_audit(audit_info: dict):
    """显示数据审计信息"""
    st.subheader("🔍 数据审计")
    
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("总天数", audit_info['total_days'])
    with col2:
        st.metric("有数据天数", audit_info['available_days'])
    with col3:
        st.metric("完整数据天数", audit_info['complete_rows'])
    
    # 数据完整性进度条
    completion_rate = min(audit_info['complete_rows'] / max(audit_info['total_days'], 1), 1.0)
    st.progress(completion_rate)
    st.markdown(f"**数据完整率**: {completion_rate * 100:.1f}%")
    
    # 缺失日期警告
    if audit_info['missing_days'] > 0:
        st.error(f"❌ 缺少 {audit_info['missing_days']} 天数据")
        with st.expander("查看缺失日期"):
            for date in audit_info['missing_dates']:
                st.markdown(f"- {date}")
    
    # 不完整记录警告
    if audit_info['incomplete_rows'] > 0:
        st.warning(f"⚠️ {audit_info['incomplete_rows']} 条记录数据不完整")
        with st.expander("查看不完整记录"):
            for record in audit_info['incomplete_records']:
                st.markdown(f"- **{record['date']}**: {', '.join(record['issues'])}")


def calculate_position(row: pd.Series) -> str:
    """根据历史数据计算仓位（使用当前模型逻辑）"""
    return calculate_full_decision(row)[3]


def calculate_full_decision(row: pd.Series) -> tuple:
    """计算完整决策：熔断风险、土壤饱和度、决策判定、决策仓位（用于兼容旧接口）"""
    return calculate_full_decision_with_ssi(row) + (row['T日土壤饱和度(SSI)'],)


def calculate_full_decision_with_ssi(row: pd.Series) -> tuple:
    """计算完整决策：熔断风险、决策判定、决策仓位（使用已计算的SSI）"""
    # 处理日期格式，可能包含时间部分
    date_str = str(row['ref_date']).split(' ')[0]  # 只取日期部分
    date = datetime.strptime(date_str, '%Y-%m-%d')
    month = date.month
    
    # 获取当前配置参数
    config = get_custom_params()
    
    rad = row['rad_actual']
    rad_weak = config['rad_threshold_weak']  # 默认18，可自定义
    rad_strong = config['rad_threshold_strong']  # 默认20，可自定义
    
    # 使用已计算的SSI值（包含延续逻辑）
    ssi_value = row['T日土壤饱和度(SSI)']
    
    # ΔT 计算（使用精确的日期，ΔT = 当天平均气温 - 30年当天平均气温）
    day = date.day
    delta_T_avg = calculate_delta_T(row['T_avg_actual'], month, day)
    
    # 熔断风险判断（仅平水期气温熔断和特殊日历熔断）
    # P0 风险层 - 气温熔断（仅平水期）
    # 条件一：ΔT = 广州当天平均气温 - 广州30年当天平均气温 > ΔT阈值（默认2°C）
    # 条件二：T_max > T_max阈值（默认30°C）
    meltdown_result = DemandMeltdownEngine.evaluate(
        month=month,
        delta_T_max=delta_T_avg,  # 使用平均气温计算的ΔT
        T_max_forecast=row['T_max_actual'],
        custom_delta_T_threshold=config.get('delta_t_threshold'),
        custom_T_max_threshold=config.get('t_max_threshold')
    )
    
    # P0 风险层 - 特殊日历熔断（节假日复工）
    # 确保日期格式为 YYYY-MM-DD
    date_str = row['ref_date'].strftime('%Y-%m-%d') if hasattr(row['ref_date'], 'strftime') else str(row['ref_date']).split(' ')[0]
    crm_value = is_calendar_risk(date_str)
    
    # 熔断风险：熔断或正常
    if meltdown_result.veto or crm_value:
        fuse_risk = '熔断'
    else:
        fuse_risk = '正常'
    
    # P0-P5 决策矩阵层
    if meltdown_result.veto or crm_value:
        # 熔断情况下的决策
        decision_p = 'P0'
        position = '0%'
    elif rad < rad_weak:
        # ① 辐射<阈值 → P0 → 仓位 0%
        decision_p = 'P0'
        position = '0%'
    elif rad >= rad_strong and ssi_value == 1:
        # ② 辐射≥强势阈值 且 SSI=1 → P2 → 仓位 200%
        decision_p = 'P2'
        position = '200%'
    elif rad >= rad_strong and ssi_value == 0:
        # ③ 辐射≥强势阈值 且 SSI=0 → P3 → 仓位 100%
        decision_p = 'P3'
        position = '100%'
    elif rad >= rad_weak and rad < rad_strong and ssi_value == 1:
        # ④ 辐射在活跃区间 且 SSI=1 → P4 → 仓位 100%
        decision_p = 'P4'
        position = '100%'
    elif rad >= rad_weak and rad < rad_strong and ssi_value == 0:
        # ⑤ 辐射在活跃区间 且 SSI=0 → P5 → 仓位 0%
        decision_p = 'P5'
        position = '0%'
    else:
        decision_p = 'P0'
        position = '0%'
    
    return fuse_risk, decision_p, position


def calculate_delta_T(T_avg_actual: float, month: int, day: int = 15) -> float:
    """计算 ΔT（使用数据库中的30年气候基准数据，ΔT = 当天平均气温 - 30年当天平均气温）"""
    # 首先尝试从数据库获取精确的日基准
    query = "SELECT T_avg_normal FROM climate_normals WHERE station_id = 'GZ' AND month = ? AND day = ?"
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (month, day))
            row = cursor.fetchone()
            if row and row[0] is not None:
                return T_avg_actual - row[0]
    except Exception as e:
        pass
    
    # 如果数据库查询失败，使用月度基准作为后备（平均气温基准）
    monthly_base_avg = {
        1: 13, 2: 14, 3: 18, 4: 22, 5: 26, 6: 28,
        7: 29, 8: 29, 9: 27, 10: 24, 11: 20, 12: 15
    }
    return T_avg_actual - monthly_base_avg.get(month, 20)


def is_calendar_risk(date_str: str) -> bool:
    """检查日期是否为日历风险日"""
    try:
        query = "SELECT COUNT(*) FROM calendar_risk_dates WHERE risk_date = ? AND is_active = 1"
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query, (date_str,))
            return cursor.fetchone()[0] > 0
    except Exception as e:
        return False


def calculate_profit(row: pd.Series) -> float:
    """计算每日套利收益（兼容旧接口）"""
    return calculate_profit_with_position(row)


def calculate_profit_with_position(row: pd.Series) -> float:
    """计算每日套利收益"""
    position = row['决策仓位']
    d1_price_t_minus_2 = row['D1_price_T_minus_2']  # T-2日的D1合约价
    da_price = row['DA_price']  # T日的DA日前节点价格
    
    if pd.isna(d1_price_t_minus_2) or pd.isna(da_price):
        return 0.0
    
    pos_ratio = float(position.replace('%', '')) / 100
    # 收益 = (T-2日D1合约价 - T日DA价格) * 仓位
    profit = (d1_price_t_minus_2 - da_price) * pos_ratio
    return profit


def display_backtest_results(df: pd.DataFrame):
    """显示回测结果"""
    if df.empty:
        return
    
    st.subheader("📊 回测结果概览")
    
    total_days = len(df)
    # 交易天数：仓位不为0%的天数
    trading_days = len(df[df['决策仓位'] != '0%'])
    # 盈利天数：交易天数中套利收益率>0的天数
    trading_df = df[df['决策仓位'] != '0%']
    profitable_days = len(trading_df[trading_df['套利收益率(%)'] > 0])
    # 交易胜率 = 交易盈利天数 / 交易天数
    win_rate = (profitable_days / max(trading_days, 1)) * 100
    # 套利收益率总和
    total_returns = trading_df['套利收益率(%)'].sum()
    # 交易日均收益率 = 套利收益率总和 / 交易天数
    trading_return_rate = total_returns / max(trading_days, 1)
    # 整体日均收益率 = 套利收益率总和 / 回测天数
    daily_return_rate = total_returns / max(total_days, 1)
    
    col1, col2, col3, col4, col5, col6 = st.columns(6)
    with col1:
        st.metric("回测天数", total_days)
    with col2:
        st.metric("交易天数", trading_days)
    with col3:
        st.metric("盈利天数", profitable_days)
    with col4:
        st.metric("交易胜率(%)", f"{win_rate:.2f}")
    with col5:
        st.metric("交易日均收益率(%)", f"{trading_return_rate:.2f}")
    with col6:
        st.metric("整体日均收益率(%)", f"{daily_return_rate:.2f}")
    
    # 每日收益柱状图
    st.subheader("📉 每日收益分布")
    st.bar_chart(df.set_index('ref_date')['profit'])
    
    # 详细数据表格
    st.subheader("📋 详细数据")
    
    # P0-P5 交易决策说明（当前模型判定条件）
    config = get_custom_params()
    rad_weak = config['rad_threshold_weak']
    rad_strong = config['rad_threshold_strong']
    effective_rain = config['ssi_effective_rain']
    
    st.markdown(f"""
    **交易决策说明（当前模型判定条件）**:
    
    **当前参数配置**:
    - 辐射弱势阈值: < {rad_weak} MJ/m²
    - 辐射强势阈值: ≥ {rad_strong} MJ/m²  
    - SSI有效雨量: ≥ {effective_rain} mm（3天窗口内≥2次为饱和）
    
    **判定规则**:
    - **P0**: 不交易（仓位0%）→ 熔断/日历风险 或 辐射 < {rad_weak} MJ/m²
    - **P2**: 200%仓位交易 → 辐射 ≥ {rad_strong} MJ/m² **且** SSI=1（土壤饱和）
    - **P3**: 100%仓位交易 → 辐射 ≥ {rad_strong} MJ/m² **且** SSI=0（土壤非饱和）
    - **P4**: 100%仓位交易 → {rad_weak} ≤ 辐射 < {rad_strong} MJ/m² **且** SSI=1（土壤饱和）
    - **P5**: 不交易（仓位0%）→ {rad_weak} ≤ 辐射 < {rad_strong} MJ/m² **且** SSI=0（土壤非饱和）
    """)
    
    # 准备显示数据
    display_df = df.copy()
    display_df['T日日期'] = pd.to_datetime(display_df['ref_date']).dt.strftime('%m/%d')
    
    # 选择需要显示的列
    display_df = display_df[[
        'T日日期',
        '熔断风险',
        'rad_actual',
        'precip_actual',
        'T日土壤饱和度(SSI)',
        '决策判定',
        '决策仓位',
        'D1_price_T_minus_2',
        'DA_price',
        '价差(D1-DA)',
        '套利收益率(%)'
    ]]
    
    # 重命名列
    display_df.columns = [
        'T日日期',
        '熔断风险',
        'T日辐射(MJ/m²)',
        'T日降雨量(mm)',
        'T日土壤饱和度(SSI)',
        '决策判定',
        '决策仓位',
        'T-2日D1合约价',
        'T日DA日前价',
        '价差(D1-DA)',
        '套利收益率(%)'
    ]
    
    # 设置小数位数和格式
    display_df['T日辐射(MJ/m²)'] = display_df['T日辐射(MJ/m²)'].round(1)
    display_df['T日降雨量(mm)'] = display_df['T日降雨量(mm)'].round(1)
    display_df['T-2日D1合约价'] = display_df['T-2日D1合约价'].round(4)
    display_df['T日DA日前价'] = display_df['T日DA日前价'].round(4)
    display_df['价差(D1-DA)'] = display_df['价差(D1-DA)'].round(4)
    
    # 手动构建全内联样式 HTML 表格（居中对齐）
    rows_html = ""
    for _, row in display_df.iterrows():
        # 处理套利收益率：仓位为0%时显示"-"，否则显示百分比
        cells = []
        for i, v in enumerate(row):
            if i == 10:  # 套利收益率列
                if row[6] == '0%':  # 决策仓位列
                    cells.append(f'<td style="text-align:center;padding:6px 12px;border-bottom:1px solid #e5e7eb;">-</td>')
                else:
                    cells.append(f'<td style="text-align:center;padding:6px 12px;border-bottom:1px solid #e5e7eb;">{v:.2f}%</td>')
            else:
                cells.append(f'<td style="text-align:center;padding:6px 12px;border-bottom:1px solid #e5e7eb;">{v}</td>')
        rows_html += f"<tr>{''.join(cells)}</tr>"
    
    header_cells = "".join(
        f'<th style="text-align:center;background:#f0f2f6;padding:8px 12px;border-bottom:2px solid #d0d5dd;font-weight:600;">{c}</th>'
        for c in display_df.columns
    )
    
    html = f"""
    <table style="width:100%;border-collapse:collapse;font-size:14px;font-family:-apple-system,BlinkMacSystemFont,sans-serif;">
        <thead><tr>{header_cells}</tr></thead>
        <tbody>{rows_html}</tbody>
    </table>
    """
    st.markdown(html, unsafe_allow_html=True)