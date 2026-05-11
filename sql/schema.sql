-- 电力交易决策 Agent (模型 A) v24.0 - 数据库建表脚本
-- 基于需求文档第 5.2 节 Schema

BEGIN TRANSACTION;

-- 5.2.1 locations — 站点与基准表
CREATE TABLE IF NOT EXISTS locations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id      VARCHAR(10)  NOT NULL UNIQUE,   -- 如 "LC" (临沧), "PE" (普洱), "GZ" (广州)
    station_name    VARCHAR(50)  NOT NULL,           -- 中文站名
    province        VARCHAR(20),                     -- 省份
    latitude        DECIMAL(7,4),                    -- 纬度
    longitude       DECIMAL(7,4),                    -- 经度
    role            VARCHAR(10)  DEFAULT 'supply',   -- supply | demand
    is_active       BOOLEAN      DEFAULT 1,
    created_at      TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP    DEFAULT CURRENT_TIMESTAMP
);

-- 5.2.2 climate_normals — 30 年气候基准表
CREATE TABLE IF NOT EXISTS climate_normals (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id      VARCHAR(10)  NOT NULL,           -- 关联 locations
    month           INTEGER      NOT NULL,           -- 1-12
    day             INTEGER      NOT NULL,           -- 1-31
    T_avg_normal    DECIMAL(4,1),                    -- 30 年均日均温
    T_max_normal    DECIMAL(4,1),                    -- 30 年均日最高温
    T_min_normal    DECIMAL(4,1),                    -- 30 年均日最低温
    precip_normal   DECIMAL(5,1),                    -- 30 年均日降水量
    rad_normal      DECIMAL(5,1),                    -- 30 年均日辐射 (可选)
    UNIQUE(station_id, month, day)
);

-- 5.2.3 yoy_reference — 去年同期参照表
CREATE TABLE IF NOT EXISTS yoy_reference (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id          VARCHAR(10)  NOT NULL,
    ref_date            DATE         NOT NULL,            -- 2025 年的日期
    T_avg_actual        DECIMAL(4,1),                     -- 实测日均温
    T_max_actual        DECIMAL(4,1),                     -- 实测日最高温
    T_min_actual        DECIMAL(4,1),                     -- 实测日最低温
    precip_actual       DECIMAL(5,1),                     -- 实测日降水量
    rad_actual          DECIMAL(5,1),                     -- 实测日辐射
    DA_price            DECIMAL(8,4),                     -- 日前电价 (元/kWh)
    D1_price_T_minus_2  DECIMAL(8,4),                    -- T-2 日的 D1 合约价
    RT_price            DECIMAL(8,4),                     -- 实时节点电价 (元/kWh)
    spread              DECIMAL(8,4),                     -- D1 - 日前价差
    decision_made       VARCHAR(10),                      -- 当时的仓位决策
    profit_loss         DECIMAL(10,2),                    -- 当日盈亏
    notes               TEXT,
    UNIQUE(station_id, ref_date)
);

-- 5.2.4 daily_forecasts — 每日预报录入表
CREATE TABLE IF NOT EXISTS daily_forecasts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    forecast_date   DATE         NOT NULL,            -- T-2 日 (预报发布日期)
    target_date     DATE         NOT NULL,            -- T 日 (预报针对日期)
    station_id      VARCHAR(10)  NOT NULL,
    T_avg_forecast  DECIMAL(4,1),                     -- 预报日均温
    T_max_forecast  DECIMAL(4,1),                     -- 预报日最高温
    T_min_forecast  DECIMAL(4,1),                     -- 预报日最低温
    precip_forecast DECIMAL(5,1),                     -- 预报日降水量
    rad_forecast    DECIMAL(5,1),                     -- 预报日辐射
    precip_T_minus_3 DECIMAL(5,1),                    -- T-3 日实测降雨
    precip_T_minus_2 DECIMAL(5,1),                    -- T-2 日实测降雨
    precip_T_minus_1 DECIMAL(5,1),                    -- T-1 日实测降雨
    is_calendar_risk BOOLEAN     DEFAULT 0,
    UNIQUE(station_id, target_date)
);

-- 5.2.5 decisions — 决策记录表
CREATE TABLE IF NOT EXISTS decisions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    forecast_id     INTEGER      NOT NULL,            -- 关联 daily_forecasts
    target_date     DATE         NOT NULL,
    station_id      VARCHAR(10)  NOT NULL,
    
    -- 双基准计算结果
    delta_T_max     DECIMAL(4,1),                     -- ΔT_max vs 30 年均值
    delta_T_avg     DECIMAL(4,1),                     -- ΔT_avg vs 30 年均值
    
    -- P0 层
    p0_level        VARCHAR(10),                      -- GREEN / YELLOW / RED
    p0_description  TEXT,
    
    -- P1 层
    rad_value       DECIMAL(5,1),
    ssi_value       INTEGER,                          -- 0 或 1
    crm_value       BOOLEAN,
    p1_position     VARCHAR(10),                      -- 仓位_%
    
    -- P2 层
    yoy_T_max_diff  DECIMAL(4,1),                     -- 今年 vs 去年 T_max
    yoy_signal      VARCHAR(20),                      -- COLDER / SAME / HOTTER
    p2_adjustment   VARCHAR(20),                      -- 微调动作
    
    -- 最终输出
    final_position  VARCHAR(10),                      -- 0%, 50%, 100%, 150%, 200%
    confidence      DECIMAL(3,1),                     -- 置信度 (0-100)
    decision_trace  TEXT,                             -- 完整决策追溯
    
    -- 事后验证
    actual_DA_price DECIMAL(8,4),                     -- T+1 日补录
    actual_D1_price DECIMAL(8,4),
    actual_profit   DECIMAL(10,2),
    is_correct      BOOLEAN,                          -- 决策是否正确
    
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (forecast_id) REFERENCES daily_forecasts(id)
);

-- 5.2.6 calendar_risk_dates — 日历风险配置表 (v24.0 新增)
CREATE TABLE IF NOT EXISTS calendar_risk_dates (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    risk_date       DATE         NOT NULL UNIQUE,
    risk_level      VARCHAR(10)  DEFAULT 'FULL',       -- FULL (一票否决) / WARNING (减半)
    risk_reason     VARCHAR(100),                      -- 原因说明
    recurrence      VARCHAR(20)  DEFAULT 'NONE',       -- NONE / ANNUAL_LUNAR (按农历重复)
    is_active       BOOLEAN      DEFAULT 1
);

-- 5.2.7 risk_controls — 风控状态表
CREATE TABLE IF NOT EXISTS risk_controls (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    check_date          DATE         NOT NULL,
    consecutive_loss_days INTEGER DEFAULT 0,
    last_day_profit     DECIMAL(10,2),
    is_trading_halted   BOOLEAN     DEFAULT 0,
    halt_reason         TEXT
);

-- 5.2.8 price_bounds — 月度 D1 价格边界配置表 (v24.0 新增)
CREATE TABLE IF NOT EXISTS price_bounds (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id          VARCHAR(10)  NOT NULL,
    month               INTEGER      NOT NULL,           -- 1-12
    price_upper         DECIMAL(8,4),                    -- D1 价格上限 (元/kWh)
    price_lower         DECIMAL(8,4),                    -- D1 价格下限 (元/kWh)
    warning_threshold   DECIMAL(4,2) DEFAULT 0.95,      -- 警示阈值（上限的百分比）
    notes               TEXT,
    UNIQUE(station_id, month)
);

-- 创建索引以优化查询性能
CREATE INDEX IF NOT EXISTS idx_locations_station_id ON locations(station_id);
CREATE INDEX IF NOT EXISTS idx_climate_normals_station ON climate_normals(station_id);
CREATE INDEX IF NOT EXISTS idx_yoy_reference_station ON yoy_reference(station_id);
CREATE INDEX IF NOT EXISTS idx_daily_forecasts_station_target ON daily_forecasts(station_id, target_date);
CREATE INDEX IF NOT EXISTS idx_decisions_target_date ON decisions(target_date);
CREATE INDEX IF NOT EXISTS idx_calendar_risk_dates_date ON calendar_risk_dates(risk_date);

COMMIT;

-- 初始化基础数据
INSERT OR IGNORE INTO locations (station_id, station_name, province, latitude, longitude, role) VALUES
('LC', '临沧', '云南', 23.8847, 100.0842, 'supply'),
('PE', '普洱', '云南', 22.7974, 101.0350, 'supply'),
('GZ', '广州', '广东', 23.1291, 113.2644, 'demand');

-- 初始化 2026 年日历风险日期（春节假期后第 2-3 天）
INSERT OR IGNORE INTO calendar_risk_dates (risk_date, risk_level, risk_reason) VALUES
('2026-03-03', 'FULL', '春节后复工第2天'),
('2026-03-04', 'FULL', '春节后复工第3天');