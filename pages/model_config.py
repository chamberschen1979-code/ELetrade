# 电力交易决策 Agent (模型 A) v24.0
# 系统设置页面 - 带解释权的模型配置中心

import streamlit as st
from data.config_store import (
    load_config, save_config, get_custom_params, save_custom_params,
    reset_to_standard, STANDARD_CONFIG
)


def show():
    """显示系统设置页面"""
    st.header("⚙️ 系统设置", divider='blue')
    
    # Tab 页签
    tab1, tab2 = st.tabs(["📚 标准模型解释", "🔧 自定义因子设置"])
    
    # =============== Tab 1：标准模型解释 ===============
    with tab1:
        st.subheader("标准模型 - 决策流程说明")
        st.markdown("""
            本系统采用三层决策架构（P0-P1-P2），实现从风险控制到收益增强的完整决策链。
            各层独立运作，但存在优先级关系：**P0 > P1 > P2**。
        """)
        
        # P0 风险层
        with st.expander("🔴 P0 风险层 (受端控制)", expanded=True):
            st.markdown("""
            **核心逻辑：ΔT（气温偏离度）熔断机制**
            
            **物理原理：**
            当广州气温高于 30 年均值发生异常偏离时，空调负荷会产生**非线性爆发**。
            这种负荷激增会导致电力市场供需失衡，进而引发**电价倒挂**风险。
            
            **云南的季节划分：**
            
            | 季节 | 月份 | ΔT阈值 | T_max阈值 | 判定逻辑 | 主导模式 | 说明 |
            |------|------|--------|----------|----------|----------|------|
            | 🔴 平水变温期 | 4-5月 | 2.0°C | 30.0°C | **OR**（一票否决） | 需求熔断 | 枯丰交界·气温突变期，不确定性高，控制仓位 |
            | 🟢 丰水高温期 | 6-10月 | 无熔断 | 无熔断 | 无需求熔断 | 供给主导 | 水量充沛，需求确定性高 |
            | 🟡 枯水低温期 | 11-3月 | 无熔断 | 无熔断 | 无需求熔断 | 供给主导 | 冬季枯水，需求确定性高 |
            
            **核心逻辑：**
            - **平水变温期（4-5月）**：不确定性高，需求熔断机制生效。气温突升导致空调提前启动，需求主导电价，因此采用最严格的熔断标准（ΔT>2°C即熔断）
            - **丰水高温期（6-10月）**：水量充沛，供给主导，需求确定性高，无需求熔断条件
            - **枯水低温期（11-3月）**：冬季枯水，供给主导，需求确定性高，无需求熔断条件
            
            **设计原理：**
            - 丰水高温、枯水低温期：供给主导，需求确定性高，不需要需求熔断
            - 平水变温期：不确定性高，需求熔断机制生效，控制仓位风险
            """)
        
        # P0-P5 决策矩阵层
        with st.expander("🟢 P0-P5 决策矩阵层", expanded=True):
            st.markdown("""
            **核心逻辑：辐射 × SSI 组合矩阵判定**
            
            **物理原理：**
            短波辐射是光伏出力的直接驱动力，SSI（土壤饱和指数）反映水电潜力。
            两者组合判断，决定最终仓位。
            
            **决策矩阵：**
            | 优先级 | 判定条件 | 目标仓位 | 说明 |
            |--------|----------|----------|------|
            | P0 | 辐射值 < 18 MJ/m² | 0% | 光伏出力微弱 |
            | P2 | 辐射≥20 且 SSI=1 | 200% | 强力信号 |
            | P3 | 辐射≥20 且 SSI=0 | 100% | 常规信号 |
            | P4 | 18≤辐射<20 且 SSI=1 | 100% | 常规信号 |
            | P5 | 18≤辐射<20 且 SSI=0 | 0% | 保守策略 |
            
            **辐射等级判定：**
            | 等级 | 阈值条件 | 出力状态 |
            |------|---------|---------|
            | 无效区 | < 18 MJ/m² | 光伏出力微弱 |
            | 活跃区 | 18 - 20 MJ/m² | 光伏正常出力 |
            | 强势区 | ≥ 20 MJ/m² | 光伏满发出力 |
            
            **设计意图：**
            送端（云南）拥有丰富的光伏和水电资源，辐射强度和土壤饱和度共同决定
            清洁能源供应能力，是判断仓位的核心指标。
            """)
        
        # P2 杠杆层
        with st.expander("🔵 P2 杠杆层 (水文增强)", expanded=True):
            st.markdown("""
            **核心逻辑：SSI（土壤饱和指数）算法**
            
            **物理原理：**
            连续降雨会导致土壤含水量饱和，多余水分形成径流汇入河流，
            从而**持续抬升水电出力**。这种效应具有滞后性和累积性。
            
            **判定规则：**
            - **3天2雨规则**：在连续 3 天窗口内，出现 **2 次有效降雨（≥2.0mm）**
            - 有效雨量：单次日降雨量 ≥ 2.0mm
            - 触发效果：支撑最高 200% 套利加仓
            
            **设计意图：**
            云南是"水电大省"，降雨是水电出力的关键驱动因素。
            SSI 饱和状态意味着未来一段时间内水电供应充足，
            可以适度放大仓位获取超额收益。
            """)
        
        # 决策流程总览
        with st.expander("📊 决策流程总览", expanded=False):
            st.markdown("""
            **云南季节划分与熔断机制：**
            - 🔴 平水变温期（4-5月）：需求熔断生效
            - 🟢 丰水高温期（6-10月）：供给主导，无需求熔断
            - 🟡 枯水低温期（11-3月）：供给主导，无需求熔断
            
            **决策矩阵（P0-P5）：**
            
            | 优先级 | 判定条件 | 目标仓位 |
            |--------|----------|----------|
            | P0 | 辐射值 < 18 MJ/m² | 0% |
            | P2 | 辐射值 ≥ 20 MJ/m² 且 SSI状态=1 | 200% |
            | P3 | 辐射值 ≥ 20 MJ/m² 且 SSI状态=0 | 100% |
            | P4 | 18 ≤ 辐射值 < 20 MJ/m² 且 SSI状态=1 | 100% |
            | P5 | 18 ≤ 辐射值 < 20 MJ/m² 且 SSI状态=0 | 0% |
            
            **判定逻辑：**
            ```
            ┌─────────────────────────────────────────────────────────┐
            │                    决策输入                               │
            │  ΔT(广州温度偏离)  T_max(最高温)  辐射  降雨量  日历风险    │
            └──────────────────┬──────────────────────────────────────┘
                               │
                               ▼
            ┌─────────────────────────────────────────────────────────┐
            │  P0 风险层 ──────────────────────────────────────────── │
            │  ┌───────────────────┐  ┌───────────────────────────┐    │
            │  │ 气温熔断（仅平水期）│  │ 特殊日历熔断（节假日复工）│    │
            │  │ ΔT>2°C OR T_max>30°C│  │春节/五一/国庆复工首日    │    │
            │  └──────────┬──────────┘  └────────────┬──────────────┘    │
            │             │ YES                      │ YES               │
            │             └──────────────┬───────────┘                  │
            │                            ▼                             │
            │                  🔴 熔断 → 仓位 0% → 终止                 │
            │                                                          │
            │             NO (正常放行) → 继续                          │
            └──────────────────────────┬────────────────────────────────┘
                                     │
                                     ▼
            ┌─────────────────────────────────────────────────────────┐
            │  P0-P5 决策矩阵层 ────────────────────────────────────── │
            │                                                          │
            │  ① 辐射<18 MJ/m² → P0 → 仓位 0%                         │
            │                                                          │
            │  ② 辐射≥20 MJ/m² 且 SSI=1 → P2 → 仓位 200%              │
            │  ③ 辐射≥20 MJ/m² 且 SSI=0 → P3 → 仓位 100%              │
            │  ④ 18≤辐射<20 且 SSI=1 → P4 → 仓位 100%                 │
            │  ⑤ 18≤辐射<20 且 SSI=0 → P5 → 仓位 0%                   │
            │                                                          │
            │  SSI判定: 3天窗口内≥2次有效降雨(≥2.0mm)为饱和             │
            │  辐射判定: 强势≥20 MJ/m², 活跃18-20 MJ/m², 无效<18       │
            └──────────────────────────┬────────────────────────────────┘
                                     │
                                     ▼
            ┌─────────────────────────────────────────────────────────┐
            │                    最终仓位输出                          │
            │                    0% / 100% / 200%                     │
            └─────────────────────────────────────────────────────────┘
            ```
            
            **核心逻辑说明：**
            1. **P0 风险层**：气温熔断（仅平水期）或日历熔断任一触发即强制空仓
            2. **P0 辐射熔断**：辐射值 < 18 MJ/m² 时强制空仓
            3. **日历熔断**：自动检测春节、五一、国庆节后复工首日
            4. **P2-P5 收益层**：辐射和SSI组合判断，共同决定最终仓位
            5. **SSI判定**：3天窗口内出现≥2次有效降雨(≥2.0mm)为饱和状态
            """)
    
    # =============== Tab 2：自定义因子设置 ===============
    with tab2:
        st.subheader("参数配置化")
        st.markdown("""
            通过调整以下参数，可以自定义模型的判定阈值。
            修改后点击"保存并激活"按钮使设置生效。
        """)
        
        # 加载当前配置
        current_params = get_custom_params()
        
        # 受端参数
        st.markdown("**🌡️ 受端参数**")
        delta_t_threshold = st.slider(
            "ΔT 熔断阈值 (°C)",
            min_value=2.0,
            max_value=6.0,
            value=current_params['delta_t_threshold'],
            step=0.1,
            help="当气温偏离度超过此值时触发熔断"
        )
        
        t_max_threshold = st.number_input(
            "T_max 熔断阈值 (°C)",
            min_value=25.0,
            max_value=40.0,
            value=current_params['t_max_threshold'],
            step=0.5,
            help="当最高气温超过此值时触发熔断"
        )
        
        st.markdown("---")
        
        # 送端参数
        st.markdown("**💧 送端参数**")
        ssi_effective_rain = st.number_input(
            "SSI 有效雨量阈值 (mm)",
            min_value=1.0,
            max_value=5.0,
            value=current_params['ssi_effective_rain'],
            step=0.1,
            help="单次降雨达到此值计为有效雨"
        )
        
        ssi_days_window = st.number_input(
            "判定天数窗口",
            min_value=2,
            max_value=5,
            value=current_params['ssi_days_window'],
            step=1,
            help="在多少天窗口内统计有效降雨"
        )
        
        st.markdown("---")
        
        # 光伏参数
        st.markdown("**☀️ 光伏参数**")
        rad_threshold_weak = st.number_input(
            "辐射弱区上限 (MJ/m²)",
            min_value=10.0,
            max_value=25.0,
            value=current_params['rad_threshold_weak'],
            step=0.5,
            help="低于此值为辐射无效区"
        )
        
        rad_threshold_strong = st.number_input(
            "辐射强势区下限 (MJ/m²)",
            min_value=15.0,
            max_value=35.0,
            value=current_params['rad_threshold_strong'],
            step=0.5,
            help="达到此值为辐射强势区"
        )
        
        # 操作按钮
        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("保存并激活", type="primary", use_container_width=True):
                params = {
                    'delta_t_threshold': delta_t_threshold,
                    't_max_threshold': t_max_threshold,
                    'ssi_effective_rain': ssi_effective_rain,
                    'ssi_days_window': ssi_days_window,
                    'rad_threshold_weak': rad_threshold_weak,
                    'rad_threshold_strong': rad_threshold_strong,
                }
                if save_custom_params(params):
                    st.success("✅ 自定义参数已保存并激活")
                    st.session_state['model_mode'] = 'custom'
                else:
                    st.error("❌ 保存失败")
        
        with col2:
            if st.button("重置为标准模型", use_container_width=True):
                if reset_to_standard():
                    st.success("✅ 已重置为标准模型")
                    st.session_state['model_mode'] = 'standard'
                else:
                    st.error("❌ 重置失败")
        
        with col3:
            if st.button("恢复默认值", use_container_width=True):
                delta_t_threshold = STANDARD_CONFIG['delta_t_threshold']
                t_max_threshold = STANDARD_CONFIG['t_max_threshold']
                ssi_effective_rain = STANDARD_CONFIG['ssi_effective_rain']
                ssi_days_window = STANDARD_CONFIG['ssi_days_window']
                rad_threshold_weak = STANDARD_CONFIG['rad_threshold_weak']
                rad_threshold_strong = STANDARD_CONFIG['rad_threshold_strong']
                st.info("已恢复为默认值，请点击保存并激活")
        
        # 当前配置状态展示
        st.markdown("---")
        st.markdown("**📋 当前配置状态**")
        config = load_config()
        model_mode = "自定义模型" if config['model_mode'] == 'custom' else "标准模型"
        
        st.markdown(f"""
        <div style="background: #f0f9ff; padding: 16px; border-radius: 8px;">
            <strong>当前模式:</strong> <span style="color: #1d4ed8; font-weight: bold;">{model_mode}</span>
            <div style="margin-top: 10px; font-size: 14px; color: #64748b;">
                <strong>受端参数:</strong> ΔT={config['delta_t_threshold']}°C, T_max={config['t_max_threshold']}°C<br>
                <strong>送端参数:</strong> 有效雨量={config['ssi_effective_rain']}mm, 窗口={config['ssi_days_window']}天<br>
                <strong>光伏参数:</strong> 弱区={config['rad_threshold_weak']}, 强势={config['rad_threshold_strong']} MJ/m²
            </div>
        </div>
        """, unsafe_allow_html=True)


if __name__ == "__main__":
    show()