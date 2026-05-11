# 数据补录页面 - 仅负责电价录入（与天气数据解耦）

import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
from config import DATABASE_PATH

# 站点配置
STATIONS = {
    'GZ': {'name': '广州'},
    'LC': {'name': '临沧'},
    'PE': {'name': '普洱'}
}


def save_price_data(station_id: str, date_str: str, data: dict):
    """保存电价数据到 yoy_reference 表（仅更新价格字段，不覆盖天气数据）"""
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            cursor = conn.cursor()
            
            # 先检查是否存在记录
            cursor.execute("SELECT COUNT(*) FROM yoy_reference WHERE station_id = ? AND ref_date = ?",
                        (station_id, date_str))
            exists = cursor.fetchone()[0] > 0
            
            if exists:
                # 更新现有记录，只更新价格字段
                query = """
                    UPDATE yoy_reference
                    SET DA_price = ?, D1_price_T_minus_2 = ?, RT_price = ?, notes = ?
                    WHERE station_id = ? AND ref_date = ?
                """
                cursor.execute(query, (
                    data.get('DA_price'),
                    data.get('D1_price'),
                    data.get('RT_price'),
                    data.get('notes', '手动补录'),
                    station_id,
                    date_str
                ))
            else:
                # 插入新记录
                query = """
                    INSERT INTO yoy_reference
                    (station_id, ref_date, DA_price, D1_price_T_minus_2, RT_price, notes)
                    VALUES (?, ?, ?, ?, ?, ?)
                """
                cursor.execute(query, (
                    station_id,
                    date_str,
                    data.get('DA_price'),
                    data.get('D1_price'),
                    data.get('RT_price'),
                    data.get('notes', '手动补录')
                ))
            
            conn.commit()
        return True
    except Exception as e:
        print(f"Error saving to DB: {e}")
        return False


def get_available_years():
    """获取可用的年份列表"""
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


def show_price_data(station_id, month_filter, year_filter):
    """显示电价数据预览"""
    month = int(month_filter[:-1])
    
    query = """
        SELECT station_id, ref_date, DA_price, D1_price_T_minus_2, RT_price
        FROM yoy_reference
        WHERE station_id = ?
          AND strftime('%Y', ref_date) = ?
          AND strftime('%m', ref_date) = ?
          AND (DA_price IS NOT NULL OR D1_price_T_minus_2 IS NOT NULL OR RT_price IS NOT NULL)
        ORDER BY ref_date
    """
    
    try:
        with sqlite3.connect(DATABASE_PATH) as conn:
            df = pd.read_sql(query, conn, params=(station_id, year_filter, f"{month:02d}"))
        
        if df.empty:
            st.info("暂无电价数据")
            return
        
        # 添加站点名称
        df['站点'] = df['station_id'].apply(lambda x: f"{x} {STATIONS.get(x, {'name': x})['name']}")
        
        # 格式化日期
        df['日期'] = pd.to_datetime(df['ref_date']).dt.strftime('%m月%d日')
        
        # 添加年份列（文本格式）
        df['年份'] = str(year_filter)
        
        # 格式化价格为6位小数
        price_columns = ['D1_price_T_minus_2', 'DA_price', 'RT_price']
        for col in price_columns:
            if col in df.columns:
                df[col] = df[col].apply(lambda x: f"{x:.6f}" if pd.notna(x) else '')
        
        df = df.rename(columns={
            'D1_price_T_minus_2': 'D1-合约电价(元/kWh)',
            'DA_price': 'DA日前节点电价(元/kWh)',
            'RT_price': 'RT实时节点电价(元/kWh)'
        })
        
        display_df = df[['站点', '年份', '日期', 'D1-合约电价(元/kWh)', 'DA日前节点电价(元/kWh)', 'RT实时节点电价(元/kWh)']]

        # 手动构建全内联居中表格（绕过 Shadow DOM）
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
        st.warning(f"无法获取数据: {e}")


def show():
    """显示数据补录页面"""
    st.header("📥 数据补录", divider='blue')
    
    current_year = datetime.now().year
    current_month = datetime.now().month
    
    years = get_available_years()
    default_year = str(current_year) if str(current_year) in years else (years[0] if years else str(current_year))
    
    # 左侧筛选器
    with st.sidebar:
        st.subheader("筛选条件")
        
        year_filter = st.selectbox(
            "年份筛选",
            options=years,
            index=years.index(default_year) if default_year in years else 0,
            key="ingestion_year"
        )
        
        month_filter = st.selectbox(
            "月份筛选",
            options=[f"{i}月" for i in range(1, 13)],
            index=current_month - 1,
            key="ingestion_month"
        )
        
        station_filter = st.selectbox(
            "站点选择",
            options=list(STATIONS.keys()),
            format_func=lambda x: f"{x} {STATIONS.get(x, x)['name']}",
            index=list(STATIONS.keys()).index('LC') if 'LC' in STATIONS else 0,
            key="ingestion_station"
        )
    
    # 主内容区
    tab1, tab2 = st.tabs(["批量导入", "手动补录"])
    
    # ------------------------------
    # 批量导入
    # ------------------------------
    with tab1:
        st.subheader("📤 批量导入电价数据")
        st.markdown("**支持格式**: CSV、XLS、XLSX 文件")
        st.markdown("**必需字段**: 站点、年份、日期、D1-合约电价、DA日前节点电价、RT实时节点电价")
        
        uploaded_file = st.file_uploader("上传数据文件", type=["csv", "xls", "xlsx"])
        
        if uploaded_file is not None:
            try:
                file_ext = uploaded_file.name.split('.')[-1].lower()
                if file_ext in ['xls', 'xlsx']:
                    df = pd.read_excel(uploaded_file)
                else:
                    df = pd.read_csv(uploaded_file)
                
                st.dataframe(df.head(10), use_container_width=True)
                
                original_cols = df.columns.tolist()
                
                # 字段映射（支持多种表头格式）
                station_col = None
                year_col = None
                date_col = None
                d1_col = None
                da_col = None
                rt_col = None
                
                for col in df.columns:
                    col_lower = str(col).strip().lower()
                    if '站点' in col_lower or 'station' in col_lower:
                        station_col = col
                    if '年份' in col_lower or 'year' in col_lower:
                        year_col = col
                    if '日期' in col_lower or 'date' in col_lower:
                        date_col = col
                    if ('d1' in col_lower or '合约' in col_lower) and ('价格' in col_lower or '电价' in col_lower or 'price' in col_lower):
                        d1_col = col
                    elif 'd1_price' in col_lower or 'd1.price' in col_lower or col_lower == 'd1':
                        d1_col = col
                    if ('da' in col_lower or '日前' in col_lower) and ('价格' in col_lower or '电价' in col_lower or 'price' in col_lower):
                        da_col = col
                    elif 'da_price' in col_lower or 'da.price' in col_lower or col_lower == 'da':
                        da_col = col
                    if ('rt' in col_lower or '实时' in col_lower) and ('价格' in col_lower or '电价' in col_lower or 'price' in col_lower):
                        rt_col = col
                    elif 'rt_price' in col_lower or 'rt.price' in col_lower or col_lower == 'rt':
                        rt_col = col
                
                # 验证必需字段
                missing_fields = []
                if station_col is None:
                    missing_fields.append('站点')
                if date_col is None:
                    missing_fields.append('日期')
                if da_col is None:
                    missing_fields.append('DA日前节点电价')
                
                if missing_fields:
                    st.error(f"文件缺少必要字段：{', '.join(missing_fields)}\n当前列名: {original_cols}")
                else:
                    if st.button("确认导入电价数据", type="primary"):
                        with st.spinner("正在导入..."):
                            success_count = 0
                            fail_count = 0
                            
                            for _, row in df.iterrows():
                                # 获取站点
                                station_val = str(row[station_col]).strip()
                                # 提取站点代码（如 LC 临沧 -> LC）
                                station_id = station_val[:2].upper() if len(station_val) >= 2 else station_val.upper()
                                
                                # 获取年份
                                year_val = year_col and str(row[year_col]).strip() if year_col else year_filter
                                if not year_val or not year_val.isdigit():
                                    year_val = year_filter
                                
                                # 获取日期
                                date_val = row[date_col]
                                if isinstance(date_val, datetime):
                                    date_str = date_val.strftime('%Y-%m-%d')
                                else:
                                    date_str = str(date_val).strip()
                                    # 处理多种日期格式
                                    if len(date_str) == 8 and date_str.isdigit():
                                        date_str = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
                                    elif '/' in date_str:
                                        parts = date_str.split('/')
                                        if len(parts) == 3:
                                            if len(parts[2]) == 4:  # MM/DD/YYYY
                                                date_str = f"{parts[2]}-{parts[0].zfill(2)}-{parts[1].zfill(2)}"
                                            else:  # MM/DD/YY
                                                date_str = f"20{parts[2]}-{parts[0].zfill(2)}-{parts[1].zfill(2)}"
                                    elif '-' in date_str:
                                        parts = date_str.split('-')
                                        if len(parts) == 3:
                                            if len(parts[0]) == 4:
                                                date_str = f"{parts[0]}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
                                            else:
                                                date_str = f"{parts[2]}-{parts[0].zfill(2)}-{parts[1].zfill(2)}"
                                    elif '月' in date_str and '日' in date_str:
                                        # 处理中文日期格式，如 "3月1日"
                                        parts = date_str.replace('日', '').split('月')
                                        if len(parts) == 2:
                                            month = parts[0].zfill(2)
                                            day = parts[1].zfill(2)
                                            date_str = f"{year_val}-{month}-{day}"
                                    else:
                                        # 默认使用筛选年份
                                        date_str = f"{year_val}-01-01"
                                
                                # 获取价格数据
                                price_data = {
                                    'D1_price': row.get(d1_col),
                                    'DA_price': row.get(da_col),
                                    'RT_price': row.get(rt_col),
                                    'notes': '批量导入'
                                }
                                
                                # 保存到指定站点
                                if save_price_data(station_id, date_str, price_data):
                                    success_count += 1
                                else:
                                    fail_count += 1
                            
                            st.success(f"✅ 成功导入 {success_count} 条记录")
                            if fail_count > 0:
                                st.warning(f"⚠️ 失败 {fail_count} 条记录")
            
            except Exception as e:
                st.error(f"文件解析失败: {e}")
    
    # ------------------------------
    # 手动录入
    # ------------------------------
    with tab2:
        st.subheader("✏️ 手动录入电价")
        
        selected_date = st.date_input("选择日期", datetime.now(), key="ingestion_date")
        date_str = selected_date.strftime('%Y-%m-%d')
        
        st.markdown("**⚡ 电价数据**")
        col1, col2, col3 = st.columns(3)
        with col1:
            d1_price = st.number_input("D1 价格 (元/kWh)", min_value=0.0, max_value=2.0, step=0.000001, format="%.6f", key="ing_d1")
        with col2:
            da_price = st.number_input("DA 均价 (元/kWh)", min_value=0.0, max_value=2.0, step=0.000001, format="%.6f", key="ing_da")
        with col3:
            rt_price = st.number_input("RT 均价 (元/kWh)", min_value=0.0, max_value=2.0, step=0.000001, format="%.6f", key="ing_rt")
        
        selected_station = st.selectbox(
            "选择站点",
            options=list(STATIONS.keys()),
            format_func=lambda x: f"{x} {STATIONS.get(x, x)['name']}",
            index=list(STATIONS.keys()).index('LC') if 'LC' in STATIONS else 0,
            key="ingestion_station_single"
        )
        
        if st.button("保存电价数据", type="primary"):
            with st.spinner("正在保存..."):
                price_data = {
                    'DA_price': da_price if da_price > 0 else None,
                    'D1_price': d1_price if d1_price > 0 else None,
                    'RT_price': rt_price if rt_price > 0 else None,
                    'notes': '手动录入'
                }
                
                if save_price_data(selected_station, date_str, price_data):
                    st.success("✅ 成功保存")
                else:
                    st.warning("⚠️ 保存失败")
    
    # 数据预览
    st.subheader("📊 电价数据预览")
    show_price_data(station_filter, month_filter, year_filter)