# 历史数据页面 - 简化版
# 仅保留年份、月份、站点筛选，以及数据表和30年对比图

import streamlit as st
import pandas as pd
import sqlite3
import plotly.graph_objects as go
from datetime import datetime
from config import DATABASE_PATH

# 站点名称映射
STATION_NAMES = {
    'GZ': '广州',
    'LC': '临沧',
    'PE': '普洱'
}

# 站点坐标配置
STATION_COORDS = {
    'GZ': {'latitude': 23.13, 'longitude': 113.27},
    'LC': {'latitude': 23.88, 'longitude': 100.08},
    'PE': {'latitude': 22.79, 'longitude': 100.97}
}


def show():
    """显示历史数据页面 - 简化版"""
    st.header("📋 历史数据分析", divider='blue')

    # 获取当前年份和月份
    current_year = datetime.now().year
    current_month = datetime.now().month

    # 获取可用的年份列表（按年份降序）
    years = get_available_years()
    if years:
        default_year = str(current_year) if str(current_year) in years else years[0]
    else:
        default_year = str(current_year)

    # 左侧筛选器
    with st.sidebar:
        st.subheader("筛选条件")

        year_filter = st.selectbox(
            "年份筛选",
            options=years,
            index=years.index(default_year) if default_year in years else 0,
            key="history_year"
        )

        month_filter = st.selectbox(
            "月份筛选",
            options=[f"{i}月" for i in range(1, 13)],
            index=current_month - 1,
            key="history_month"
        )

        station_filter = st.selectbox(
            "站点选择",
            options=list(STATION_NAMES.keys()),
            format_func=lambda x: f"{x} {STATION_NAMES.get(x, x)}",
            index=list(STATION_NAMES.keys()).index('LC') if 'LC' in STATION_NAMES else 0,
            key="history_station"
        )

    # 主内容区 - 表格在上，图表在下
    st.markdown("**数据说明**: 天气数据与电价数据完全分离，互不影响。天气数据由 `scripts/daily_actual_sync.py` 定时同步获取。")
    
    # 手动同步按钮
    sync_mode = st.radio(
        "同步模式",
        options=["最近30天", "选定年月"],
        index=0,
        horizontal=True,
        key="sync_mode"
    )
    if st.button("🔄 手动同步天气数据", help="同步天气数据"):
        sync_weather_data(station_filter, year_filter, month_filter, sync_mode)
    
    st.subheader("📊 数据表格")
    show_data_table(station_filter, month_filter, year_filter)

    st.subheader("📈 30年对比图")
    show_30year_chart(station_filter, month_filter, year_filter)


def get_available_years():
    """获取可用的年份列表（降序）"""
    query = """
        SELECT DISTINCT strftime('%Y', ref_date) as year
        FROM yoy_reference
        ORDER BY year DESC
    """
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            years = [row[0] for row in cursor.fetchall()]
            return years if years else [str(datetime.now().year)]
    except Exception as e:
        print(f"获取年份失败: {e}")
        return [str(datetime.now().year)]


def show_data_table(station_id, month_filter, year_filter):
    """显示数据表格"""
    month = int(month_filter[:-1])

    query = """
        SELECT ref_date, T_avg_actual, T_max_actual, precip_actual, rad_actual
        FROM yoy_reference
        WHERE station_id = ?
          AND strftime('%Y', ref_date) = ?
          AND strftime('%m', ref_date) = ?
        ORDER BY ref_date
    """

    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            df = pd.read_sql(query, conn, params=(station_id, year_filter, f"{month:02d}"))

        if df.empty:
            st.info("暂无数据")
            return

        # 格式化日期
        df['日期'] = pd.to_datetime(df['ref_date']).dt.day
        df['站点'] = STATION_NAMES[station_id]
        df['月份'] = month_filter

        # 重命名字段并添加单位
        df = df.rename(columns={
            'T_avg_actual': '日均温 (°C)',
            'T_max_actual': '日高温 (°C)',
            'precip_actual': '降雨量 (mm)',
            'rad_actual': '辐射 (MJ/m²)'
        })

        # 选择显示的列
        display_df = df[['站点', '月份', '日期', '日均温 (°C)', '日高温 (°C)', '降雨量 (mm)', '辐射 (MJ/m²)']]

        st.caption("✅ v2 — 全内联样式表格")

        # 手动构建全内联样式 HTML 表格（零 style 标签，Streamlit 无法过滤）
        rows_html = ""
        for _, row in display_df.iterrows():
            cells = "".join(
                f'<td style="text-align:center;padding:6px 12px;border-bottom:1px solid #e5e7eb;">{v}</td>'
                for v in row
            )
            rows_html += f"<tr>{cells}</tr>"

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

    except Exception as e:
        st.warning(f"无法获取数据表格: {e}")


def show_30year_chart(station_id, month_filter, year_filter):
    """显示全年30年均温与今年均温对比图

    蓝色线 = 30年气候基准（1996-2025），不受左侧年月选择影响，仅受站点影响
    绿色线 = 选定年份的实测日均温，仅受左侧年份选择影响（不受月份影响）
    X轴 = 统一日期索引 1-366（基于闰年日历），鼠标悬停显示具体日期和温度
    """
    current_year = int(year_filter)

    # 统一日期索引：基于闰年日历（2月有29天），索引范围 1-366
    # 逐月累计天数：Jan=0, Feb=31, Mar=31+29=60, Apr=91, May=121, Jun=152,
    #                Jul=182, Aug=213, Sep=244, Oct=274, Nov=305, Dec=335
    CUMULATIVE_DAYS = [0, 31, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335]

    def day_index(m, d):
        return CUMULATIVE_DAYS[int(m) - 1] + int(d)

    query_current = """
        SELECT ref_date, T_avg_actual, T_max_actual
        FROM yoy_reference
        WHERE station_id = ?
          AND strftime('%Y', ref_date) = ?
        ORDER BY ref_date
    """

    query_normal = """
        SELECT month, day, T_avg_normal
        FROM climate_normals
        WHERE station_id = ?
        ORDER BY month, day
    """

    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            df_current = pd.read_sql(query_current, conn, params=(station_id, year_filter))
            df_normal = pd.read_sql(query_normal, conn, params=(station_id,))

        if df_normal.empty:
            st.info(f"{STATION_NAMES.get(station_id, station_id)} 缺少30年气候基准数据，请先运行 fetch_normals.py")
            return

        # 日期索引和标签
        df_normal['day_idx'] = df_normal.apply(
            lambda row: day_index(int(row['month']), int(row['day'])), axis=1
        )
        df_normal['date_label'] = df_normal.apply(
            lambda row: f"{int(row['month'])}月{int(row['day'])}日", axis=1
        )

        # 创建图表
        fig = go.Figure()

        # 蓝色线：30年气候基准
        fig.add_trace(go.Scatter(
            x=df_normal['day_idx'],
            y=df_normal['T_avg_normal'],
            mode='lines',
            name='30年基准 (1996-2025)',
            line=dict(color='#3b82f6', width=2),
            customdata=df_normal['date_label'],
            hovertemplate='<b>%{customdata}</b><br>30年均温: %{y:.1f}°C<extra></extra>'
        ))

        # 绿色线：当年实测
        green_label = f'{current_year}年实测'
        if not df_current.empty:
            df_current['date'] = pd.to_datetime(df_current['ref_date'])
            # 确保月份和日期转换为整数
            df_current['day_idx'] = df_current.apply(
                lambda row: day_index(int(row['date'].month), int(row['date'].day)), axis=1
            )
            df_current['date_label'] = df_current.apply(
                lambda row: f"{int(row['date'].month)}月{int(row['date'].day)}日", axis=1
            )
            
            # 计算 ΔT：当年温度 - 30年基准温度
            # 创建基准温度的字典用于快速查找
            normal_dict = df_normal.set_index('day_idx')['T_avg_normal'].to_dict()
            df_current['delta_T'] = df_current.apply(
                lambda row: round(row['T_avg_actual'] - (normal_dict.get(row['day_idx'], row['T_avg_actual'])), 1), axis=1
            )

            # 如果数据不满一年，用 markers 标记实际有数据的点
            data_mode = 'lines+markers' if len(df_current) < 360 else 'lines'
            
            # 绿线：当年实测日均温
            fig.add_trace(go.Scatter(
                x=df_current['day_idx'],
                y=df_current['T_avg_actual'],
                mode=data_mode,
                name=f'{current_year}年日均温',
                line=dict(color='#22c55e', width=2),
                marker=dict(size=4, color='#22c55e'),
                customdata=df_current[['date_label', 'delta_T']],
                hovertemplate='<b>%{customdata[0]}</b><br>日均温: %{y:.1f}°C<br>ΔT: %{customdata[1]:+.1f}°C<extra></extra>'
            ))
            
            # 红线：当年实测最高气温
            fig.add_trace(go.Scatter(
                x=df_current['day_idx'],
                y=df_current['T_max_actual'],
                mode=data_mode,
                name=f'{current_year}年最高温',
                line=dict(color='#ef4444', width=2, dash='dot'),
                marker=dict(size=4, color='#ef4444'),
                customdata=df_current['date_label'],
                hovertemplate='<b>%{customdata}</b><br>最高气温: %{y:.1f}°C<extra></extra>'
            ))
        else:
            fig.add_trace(go.Scatter(
                x=[None], y=[None],
                mode='lines',
                name=f'{current_year}年日均温',
                line=dict(color='#22c55e', width=2),
                showlegend=True
            ))
            fig.add_trace(go.Scatter(
                x=[None], y=[None],
                mode='lines',
                name=f'{current_year}年最高温',
                line=dict(color='#ef4444', width=2, dash='dot'),
                showlegend=True
            ))

        # 布局
        station_name = STATION_NAMES.get(station_id, station_id)
        fig.update_layout(
            title=dict(
                text=f'{station_name} 全年温度对比 — {current_year}年 vs 30年基准（1996-2025）',
                font=dict(size=16),
                x=0.5,
                xref='paper',
                xanchor='center'
            ),
            height=450,
            hovermode='closest',
            plot_bgcolor='white',
            margin=dict(l=60, r=20, t=50, b=40),
            yaxis=dict(
                range=[0, 42],
                title=dict(
                    text='日均温 (°C)',
                    font=dict(size=12),
                    standoff=8
                ),
                gridcolor='#e5e7eb',
                zeroline=False,
                automargin=True,
                ticksuffix='  '
            ),
            xaxis=dict(
                range=[1, 366],
                title=dict(
                    text='日期（鼠标悬停查看具体日期）',
                    font=dict(size=12),
                    standoff=8
                ),
                tickmode='array',
                tickvals=[1, 32, 61, 92, 122, 153, 183, 214, 245, 275, 306, 336],
                ticktext=['1月1', '2月1', '3月1', '4月1', '5月1', '6月1',
                         '7月1', '8月1', '9月1', '10月1', '11月1', '12月1'],
                gridcolor='#e5e7eb',
                automargin=True
            ),
            legend=dict(
                orientation='h',
                yanchor='top', y=-0.15,
                xanchor='center', x=0.5,
                bgcolor='rgba(255,255,255,0.8)',
                font=dict(size=11)
            ),
            modebar=dict(
                remove=['zoomIn', 'zoomOut', 'autoScale', 'resetScale', 'hoverClosestCartesian', 'hoverCompareCartesian']
            ),
            dragmode=False
        )

        st.plotly_chart(fig, use_container_width=True, config={'displayModeBar': False})

    except Exception as e:
        import traceback
        st.error(f"图表生成失败: {e}")
        st.code(traceback.format_exc())


def sync_weather_data(station_id, year_filter=None, month_filter=None, sync_mode="最近30天"):
    """手动同步天气数据"""
    import requests
    from datetime import datetime, timedelta
    
    coords = STATION_COORDS.get(station_id)
    if not coords:
        st.error("未知站点")
        return
    
    # 根据模式确定日期范围
    if sync_mode == "最近30天":
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=30)
    else:
        # 选定年月模式
        year = int(year_filter)
        month = int(month_filter[:-1])
        # 获取该月的第一天和最后一天
        if month == 12:
            start_date = datetime(year, month, 1).date()
            end_date = datetime(year + 1, 1, 1).date() - timedelta(days=1)
        else:
            start_date = datetime(year, month, 1).date()
            end_date = datetime(year, month + 1, 1).date() - timedelta(days=1)
    
    with st.spinner(f"正在同步 {STATION_NAMES.get(station_id, station_id)} {start_date.strftime('%Y年%m月')} 的天气数据..."):
        params = {
            'latitude': coords['latitude'],
            'longitude': coords['longitude'],
            'start_date': start_date.strftime('%Y-%m-%d'),
            'end_date': end_date.strftime('%Y-%m-%d'),
            'daily': 'temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,shortwave_radiation_sum',
            'timezone': 'Asia/Shanghai'
        }
        
        try:
            response = requests.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=30)
            response.raise_for_status()
            data = response.json()
            
            if 'daily' in data and data['daily']['time']:
                daily = data['daily']
                success_count = 0
                
                for i in range(len(daily['time'])):
                    date_str = daily['time'][i]
                    weather_data = {
                        'T_avg_actual': round(daily['temperature_2m_mean'][i], 1),
                        'T_max_actual': round(daily['temperature_2m_max'][i], 1),
                        'T_min_actual': round(daily['temperature_2m_min'][i], 1),
                        'precip_actual': round(daily['precipitation_sum'][i], 1),
                        'rad_actual': round(daily['shortwave_radiation_sum'][i], 1)
                    }
                    
                    # 保存到数据库 - 使用UPDATE避免覆盖已有数据
                    # 先检查是否存在记录
                    check_query = "SELECT COUNT(*) FROM yoy_reference WHERE station_id = ? AND ref_date = ?"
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
                    with sqlite3.connect(DATABASE_PATH) as conn:
                        cursor = conn.cursor()
                        cursor.execute(check_query, (station_id, date_str))
                        exists = cursor.fetchone()[0] > 0
                        
                        if exists:
                            # 更新现有记录，只更新天气字段
                            cursor.execute(update_query, (
                                weather_data['T_avg_actual'],
                                weather_data['T_max_actual'],
                                weather_data['T_min_actual'],
                                weather_data['precip_actual'],
                                weather_data['rad_actual'],
                                '手动同步',
                                station_id,
                                date_str
                            ))
                        else:
                            # 插入新记录
                            cursor.execute(insert_query, (
                                station_id, date_str,
                                weather_data['T_avg_actual'],
                                weather_data['T_max_actual'],
                                weather_data['T_min_actual'],
                                weather_data['precip_actual'],
                                weather_data['rad_actual'],
                                '手动同步'
                            ))
                        conn.commit()
                    success_count += 1
                
                st.success(f"✅ 成功同步 {success_count} 条天气数据")
            else:
                st.warning("未获取到数据")
                
        except Exception as e:
            st.error(f"同步失败: {e}")