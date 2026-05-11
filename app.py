# 电力交易决策 Agent (模型 A) v24.0
# Streamlit 主入口

import streamlit as st
import sys
import os
import sqlite3

# 添加项目根目录到路径
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config import VERSION, SYSTEM_NAME, init_directories, DATABASE_PATH, SCHEMA_PATH
from pages import decision_page, history_page, backtest_page, data_ingestion, model_config

# 初始化目录
init_directories()

def init_database_if_needed():
    """检查数据库是否存在，如果不存在则初始化"""
    if not os.path.exists(DATABASE_PATH):
        st.info("正在初始化数据库...")
        try:
            # 连接数据库（会自动创建）
            conn = sqlite3.connect(DATABASE_PATH)
            cursor = conn.cursor()
            
            # 使用 executescript 执行完整脚本
            with open(SCHEMA_PATH, 'r', encoding='utf-8') as f:
                sql_script = f.read()
            
            conn.executescript(sql_script)
            conn.commit()
            st.success("数据库初始化完成")
        except Exception as e:
            st.error(f"数据库初始化失败: {e}")
        finally:
            if conn:
                conn.close()

# 初始化数据库（如果需要）
init_database_if_needed()

# 页面配置
st.set_page_config(
    page_title=SYSTEM_NAME,
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 自定义样式 - 移动端适配
st.markdown("""
<style>
    /* 隐藏 Streamlit 自动生成的页面选择器（左上角英文导航） */
    [data-testid="stSidebarNav"] {
        display: none !important;
    }
    
    /* 移动端大按钮样式 */
    @media (max-width: 768px) {
        .stButton>button {
            width: 100% !important;
            height: 50px !important;
            font-size: 18px !important;
            margin: 8px 0 !important;
        }
        .stTextInput>div>div>input,
        .stNumberInput>div>div>input {
            height: 48px !important;
            font-size: 16px !important;
        }
        .css-18e3th9 {
            padding: 1rem !important;
        }
        .css-1d391kg {
            padding: 0 !important;
        }
    }
    
    /* 大字显示样式 */
    .position-display {
        font-size: 72px;
        font-weight: bold;
        text-align: center;
        padding: 20px;
    }
    
    .confidence-display {
        font-size: 24px;
        text-align: center;
        color: #666;
    }
    
    /* 状态指示灯 */
    .status-green { color: #22c55e; }
    .status-yellow { color: #eab308; }
    .status-red { color: #ef4444; }
    
    /* 卡片样式 */
    .card {
        background: white;
        border-radius: 12px;
        padding: 16px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        margin-bottom: 16px;
    }
</style>
""", unsafe_allow_html=True)

# 侧边栏导航
with st.sidebar:
    st.markdown("""
    <div style="font-size: 20px; font-weight: bold; color: #1f2937; margin-bottom: 16px;">
        ⚡ 云南电力期货交易决策模型
    </div>
    """, unsafe_allow_html=True)
    st.markdown("---")
    
    # 导航按钮
    page = st.radio(
        "功能菜单",
        ["决策填报", "模型回测", "电价录入", "天气数据", "系统设置"],
        index=0,
        format_func=lambda x: {
            "决策填报": "📊 决策填报",
            "模型回测": "📈 模型回测",
            "电价录入": "📥 电价录入",
            "天气数据": "📋 天气数据",
            "系统设置": "⚙️ 系统设置"
        }[x]
    )
    
    st.markdown("---")
    st.markdown("**风险提示**")
    st.markdown("本系统仅供决策参考，不构成投资建议")

# 页面路由
if page == "决策填报":
    decision_page.show()
elif page == "模型回测":
    backtest_page.show()
elif page == "电价录入":
    data_ingestion.show()
elif page == "天气数据":
    history_page.show()
elif page == "系统设置":
    model_config.show()