import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd
import numpy as np
import requests
import urllib.parse
import xml.etree.ElementTree as ET
from dotenv import load_dotenv

# --- 1. 網頁基本設定 ---
st.set_page_config(page_title="我的 AI 量化看盤室", layout="wide")

# ==========================================
# --- 專屬通關密碼機制 ---
# ==========================================
def check_password():
    if st.session_state.get('password_correct', False):
        return True

    st.title("🔒 專屬看盤室")
    st.info("這是一個私人看盤工具，請輸入密碼以繼續。")
    password = st.text_input("請輸入通關密碼：", type="password")

    if password == "8888":
        st.session_state['password_correct'] = True
        st.rerun() 
        return True
    elif password != "":
        st.error("密碼錯誤，請重新輸入！")
        return False
    return False

if not check_password():
    st.stop()

# ==========================================
# --- 主程式開始 ---
# ==========================================
load_dotenv()

if 'scan_results' not in st.session_state:
    st.session_state['scan_results'] = []
if 'view_target' not in st.session_state:
    st.session_state['view_target'] = "^TWII 加權指數" 

def set_view_target(target):
    st.session_state['view_target'] = target

def update_view_from_radio():
    st.session_state['view_target'] = st.session_state['result_radio']

# --- 2. 核心功能函數 ---
@st.cache_data
def get_stock_list(include_twse=True, include_otc=True, include_emg=False):
    stock_dict = {}
    
    # 💡 核心解法：偽裝成正常的 Google Chrome 瀏覽器
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'application/json'
    }
    
    if include_twse:
        try:
            # 加上 headers 與 timeout 避免卡死
            res_twse = requests.get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", headers=headers, timeout=10).json()
            twse_dict = {item['Code'] + '.TW': item['Name'] for item in res_twse if len(item['Code']) == 4}
            stock_dict.update(twse_dict)
        except Exception:
            st.warning("⚠️ 上市清單抓取失敗。")
            
    if include_otc:
        try:
            res_tpex = requests.get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", headers=headers, timeout=10).json()
            tpex_dict = {item['SecuritiesCompanyCode'] + '.TWO': item['CompanyName'] for item in res_tpex if len(item['SecuritiesCompanyCode']) == 4}
            stock_dict.update(tpex_dict)
        except Exception:
            st.warning("⚠️ 上櫃清單抓取失敗 (可能是海外 IP 遭到櫃買中心阻擋)。")
            
    if include_emg:
        try:
            res_emg = requests.get("https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics", headers=headers, timeout=10).json()
            emg_dict = {item['SecuritiesCompanyCode'] + '.TWO': item['CompanyName'] for item in res_emg if len(item.get('SecuritiesCompanyCode', '')) == 4}
            stock_dict.update(emg_dict)
        except Exception:
            st.warning("⚠️ 興櫃清單抓取失敗。")
            
    return stock_dict

@st.cache_data(ttl=86400)
def fetch_all_stock_data(codes_tuple, period):
    codes_list = list(codes_tuple)
    data = yf.download(codes_list, period=period, group_by='ticker', threads=True, progress=False)
    return data

@st.cache_data
def load_chart_data(symbol, period="5y"): 
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period)
    if df.empty: return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df['MA10'] = df['Close'].rolling(window=10).mean()
    df['MA20'] = df['Close'].rolling(window=20).mean()
    df['MA30'] = df['Close'].rolling(window=30).mean()
    df['MA60'] = df['Close'].rolling(window=60).mean()
    df['MA90'] = df['Close'].rolling(window=90).mean()
    df['MA180'] = df['Close'].rolling(window=180).mean()
    df['VolMA20'] = df['Volume'].rolling(window=20).mean()
    df['Color'] = ['#ff0000' if c >= o else '#008000' for c, o in zip(df['Close'].squeeze(), df['Open'].squeeze())]
    return df

@st.cache_data(ttl=3600)
def get_taiwan_stock_news(query_string):
    try:
        search_term = query_string.split(" ")[1] if " " in query_string else query_string
        query = urllib.parse.quote(f"{search_term} 股市")
        url = f"https://news.google.com/rss/search?q={query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers)
        root = ET.fromstring(response.content)
        news_list = []
        for item in root.findall('./channel/item')[:6]:
            news_list.append({'title': item.find('title').text, 'link': item.find('link').text, 'date': item.find('pubDate').text})
        return news_list
    except:
        return []

def find_valleys(series, order=2):
    valleys = []
    for i in range(order, len(series) - order):
        if all(series[i] < series[i-j] for j in range(1, order+1)) and \
           all(series[i] < series[i+j] for j in range(1, order+1)):
            valleys.append(i)
    return valleys

# --- 3. 側邊欄：高度自訂化掃描控制台 ---
with st.sidebar:
    st.title("⚙️ 參數化掃描控制台")
    
    st.markdown("### 📊 快速查看大盤")
    col_idx1, col_idx2 = st.columns(2)
    with col_idx1:
        st.button("📈 加權指數", on_click=set_view_target, args=("^TWII 加權指數",), use_container_width=True)
    with col_idx2:
        st.button("📈 櫃買指數", on_click=set_view_target, args=("^TWOII 櫃買指數",), use_container_width=True)
        
    st.divider()

    with st.expander("🌍 選擇掃描市場", expanded=False):
        col_m1, col_m2 = st.columns(2)
        with col_m1:
            use_twse = st.checkbox("上市 (TWSE)", value=True)
            use_emg = st.checkbox("興櫃 (Emerging)", value=False) 
        with col_m2:
            use_otc = st.checkbox("上櫃 (OTC)", value=True)

    strategy_choice = st.radio("🎯 請選擇掃描策略", ["策略一：均線糾結突破", "策略二：超簡單交易法"])

    if strategy_choice == "策略一：均線糾結突破":
        with st.expander("🛠️ 設定均線與突破條件", expanded=True):
            st.markdown("#### 均線糾結設定")
            col1, col2 = st.columns(2)
            with col1:
                use_ma10 = st.checkbox("10日均線", value=True)
                use_ma30 = st.checkbox("30日均線", value=True)
                use_ma90 = st.checkbox("90日均線", value=True)
            with col2:
                use_ma20 = st.checkbox("20日均線", value=True)
                use_ma60 = st.checkbox("60日均線", value=True)
                use_ma180 = st.checkbox("180日均線", value=True)
            converge_pct = st.number_input("均線誤差範圍 (正負 %)", min_value=0.1, max_value=15.0, value=1.0, step=0.5)
            
            st.divider()
            st.markdown("#### 突破動能設定")
            use_price_breakout = st.checkbox("啟用【股價突破】", value=True)
            price_breakout_pct = st.number_input("今日漲幅大於 (%)", min_value=0.0, max_value=20.0, value=3.0, step=0.5)
            use_vol_breakout = st.checkbox("啟用【成交量爆發】", value=True)
            vol_breakout_ratio = st.number_input("成交量大於 20日均量 (倍數)", min_value=1.0, max_value=10.0, value=2.0, step=0.5)
            
            st.divider()
            st.markdown("#### ⏳ 歷史回溯觀察設定")
            lookback_days = st.number_input("回溯觀察天數 (例如：過去 N 天內發生過突破)", min_value=1, max_value=90, value=1, step=1)
            filter_mode = st.radio("過濾模式選擇", [
                "模式 A：不限制（過去 N 天內觸發過即列出）", 
                "模式 B：強勢股限制（今日收盤價仍站上日20MA）"
            ], index=0)

    elif strategy_choice == "策略二：超簡單交易法":
        with st.expander("🛠️ 調整超簡單交易法參數", expanded=True):
            st.info("💡 此策略將自動轉換為**週線(Weekly)**進行運算判斷。")
            
            st.markdown("#### 1. 均線條件 (強制啟用)")
            st.checkbox("當週收盤價站上 **週 20MA**", value=True, disabled=True)
            
            st.divider()
            st.markdown("#### 2. 多頭趨勢定義 (可複選)")
            trend_a = st.checkbox("A. 均線多頭排列 (週 10MA > 20MA > 60MA)", value=True)
            trend_b = st.checkbox("B. 均線斜率向上 (週 20MA 連續 3 週上升)", value=False)
            trend_c = st.checkbox("C. 價格創高 (近 4 週高點 > 前 4 週高點)", value=False)
            
            st.divider()
            st.markdown("#### 3. W底形態 (週K棒)")
            use_w_bottom = st.checkbox("啟用 W底起漲 篩選", value=True)
            w_dist_min, w_dist_max = st.slider("左右腳距離範圍 (週)", min_value=2, max_value=24, value=(4, 12))
            w_error_pct = st.number_input("左右腳高度容許誤差 (%)", min_value=1.0, max_value=20.0, value=5.0, step=1.0)
            
            st.divider()
            st.markdown("#### 4. 成交量動能")
            use_vol_super = st.checkbox("啟用 成交量動能 篩選", value=True)
            vol_weeks = st.number_input("比較過去幾週均量?", min_value=1, max_value=20, value=4)
            vol_multi = st.number_input("當週成交量需大於均量 (倍)", min_value=1.0, max_value=10.0, value=1.5, step=0.5)

    st.divider()
    st.markdown("#### 📅 掃描資料與運算區間")
    scan_period_label = st.selectbox("下載歷史資料長度", ["1年", "2年", "3年", "5年"], index=1)
    period_mapping = {"1年": "1y", "2年": "2y", "3年": "3y", "5年": "5y"}
    period_to_download = period_mapping[scan_period_label]

    if st.button("🚀 依照上述條件執行全市場掃描", type="primary", use_container_width=True):
        if not (use_twse or use_otc or use_emg):
            st.error("❌ 請至少勾選一個市場！")
        else:
            stock_dict = get_stock_list(use_twse, use_otc, use_emg)
            all_codes = list(stock_dict.keys())
            if not all_codes:
                st.error("無法取得股票清單，請稍後再試。")
            else:
                with st.spinner(f"⏳ 正在載入 {len(all_codes)} 檔股票資料... (首次下載需約2分鐘)"):
                    try:
                        data = fetch_all_stock_data(tuple(all_codes), period_to_download)
                        results = []
                        progress_bar = st.progress(0)
                        status_text = st.empty()
                        total_stocks = len(all_codes)

                        for i, code in enumerate(all_codes):
                            if i % 10 == 0:
                                progress_bar.progress(int((i / total_stocks) * 100))
                                status_text.text(f"正在運算：{i}/{total_stocks} 檔...")
                            try:
                                df = data[code].dropna().copy()
                                
                                if strategy_choice == "策略一：均線糾結突破":
                                    df['MA10'] = df['Close'].rolling(window=10).mean()
                                    df['MA20'] = df['Close'].rolling(window=20).mean()
                                    df['MA30'] = df['Close'].rolling(window=30).mean()
                                    df['MA60'] = df['Close'].rolling(window=60).mean()
                                    df['MA90'] = df['Close'].rolling(window=90).mean()
                                    df['MA180'] = df['Close'].rolling(window=180).mean()
                                    df['VolMA20'] = df['Volume'].rolling(window=20).mean()

                                    if len(df) < (180 + lookback_days): continue 

                                    has_triggered = False
                                    
                                    for t in range(-lookback_days, 0):
                                        last_day = df.iloc[t]
                                        prev_day = df.iloc[t-1]
                                        price = last_day['Close']

                                        active_mas = []
                                        if use_ma10: active_mas.append(last_day['MA10'])
                                        if use_ma20: active_mas.append(last_day['MA20'])
                                        if use_ma30: active_mas.append(last_day['MA30'])
                                        if use_ma60: active_mas.append(last_day['MA60'])
                                        if use_ma90: active_mas.append(last_day['MA90'])
                                        if use_ma180: active_mas.append(last_day['MA180'])

                                        is_converged = True
                                        if active_mas:
                                            margin = converge_pct / 100.0
                                            is_converged = all(price * (1 - margin) <= ma <= price * (1 + margin) for ma in active_mas)

                                        is_price_breakout = True
                                        if use_price_breakout:
                                            is_price_breakout = price > prev_day['Close'] * (1 + price_breakout_pct / 100.0)

                                        is_volume_breakout = True
                                        if use_vol_breakout:
                                            is_volume_breakout = last_day['Volume'] > last_day['VolMA20'] * vol_breakout_ratio

                                        if is_converged and is_price_breakout and is_volume_breakout:
                                            has_triggered = True
                                            break 

                                    if has_triggered:
                                        if filter_mode.startswith("模式 A"):
                                            results.append(f"{code} {stock_dict[code]}")
                                        elif filter_mode.startswith("模式 B"):
                                            if df['Close'].iloc[-1] >= df['MA20'].iloc[-1]:
                                                results.append(f"{code} {stock_dict[code]}")

                                elif strategy_choice == "策略二：超簡單交易法":
                                    if not isinstance(df.index, pd.DatetimeIndex):
                                        df.index = pd.to_datetime(df.index)
                                        
                                    df_w = df.resample('W-FRI').agg({
                                        'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
                                    }).dropna()
                                    
                                    if len(df_w) < 65: continue 
                                    
                                    df_w['MA10'] = df_w['Close'].rolling(10).mean()
                                    df_w['MA20'] = df_w['Close'].rolling(20).mean()
                                    df_w['MA60'] = df_w['Close'].rolling(60).mean()
                                    df_w['Vol_MA'] = df_w['Volume'].rolling(vol_weeks).mean().shift(1)
                                    
                                    if df_w['Close'].iloc[-1] <= df_w['MA20'].iloc[-1]:
                                        continue
                                        
                                    pass_trend = True
                                    if trend_a and not (df_w['MA10'].iloc[-1] > df_w['MA20'].iloc[-1] > df_w['MA60'].iloc[-1]):
                                        pass_trend = False
                                    if trend_b and not (df_w['MA20'].iloc[-1] > df_w['MA20'].iloc[-2] > df_w['MA20'].iloc[-3] > df_w['MA20'].iloc[-4]):
                                        pass_trend = False
                                    if trend_c:
                                        if not (df_w['High'].iloc[-4:].max() > df_w['High'].iloc[-8:-4].max()):
                                            pass_trend = False
                                            
                                    if not pass_trend: continue
                                        
                                    pass_w = True
                                    if use_w_bottom:
                                        pass_w = False 
                                        low_prices = df_w['Low'].values
                                        valleys = find_valleys(low_prices, order=2)
                                        
                                        if len(valleys) >= 2:
                                            v2_idx, v1_idx = valleys[-1], valleys[-2]
                                            v1_price, v2_price = low_prices[v1_idx], low_prices[v2_idx]
                                            distance = v2_idx - v1_idx
                                            
                                            if w_dist_min <= distance <= w_dist_max:
                                                diff_pct = abs(v2_price - v1_price) / v1_price * 100
                                                if diff_pct <= w_error_pct:
                                                    neckline = df_w['High'].iloc[v1_idx:v2_idx].max()
                                                    if df_w['Close'].iloc[-1] > neckline:
                                                        pass_w = True
                                                        
                                    if not pass_w: continue
                                        
                                    pass_vol = True
                                    if use_vol_super and df_w['Volume'].iloc[-1] < (df_w['Vol_MA'].iloc[-1] * vol_multi):
                                        pass_vol = False
                                            
                                    if not pass_vol: continue
                                        
                                    results.append(f"{code} {stock_dict[code]}")
                                    
                            except Exception:
                                continue

                        progress_bar.empty()
                        status_text.empty()
                        st.session_state['scan_results'] = results
                        
                        if len(results) > 0:
                            st.success(f"🎉 掃描完成！共找到 {len(results)} 檔符合條件的股票。")
                            st.session_state['view_target'] = results[0] 
                        else:
                            st.warning("🤔 目前條件下無符合股票。可嘗試放寬參數。")

                    except Exception as e:
                        st.error(f"掃描過程發生錯誤: {e}")

    if st.session_state['scan_results']:
        st.radio("👇 掃描結果清單", 
                 options=st.session_state['scan_results'], 
                 key='result_radio', 
                 on_change=update_view_from_radio)
    
    st.divider()
    # 💡 新增：智慧防呆搜尋 (輸入數字自動找後綴)
    manual_input = st.text_input("🔍 手動輸入代碼 (可直接輸入 2317 或 8289)", value="")
    if st.button("搜尋代碼") and manual_input:
        search_str = manual_input.strip()
        # 如果只輸入 4 碼數字，自動去字典裡找對應的 .TW 或 .TWO
        if search_str.isdigit() and len(search_str) == 4:
            stock_dict_temp = get_stock_list() 
            found_target = None
            for code, name in stock_dict_temp.items():
                if code.startswith(search_str):
                    found_target = f"{code} {name}"
                    break
            
            if found_target:
                set_view_target(found_target)
            else:
                set_view_target(f"{search_str}.TW") # 沒找到清單就硬塞 .TW 試試
        else:
            set_view_target(search_str)

# --- 4. 右側主畫面：多維度分頁 ---
target = st.session_state['view_target']
symbol = target.split(" ")[0]
df_chart = load_chart_data(symbol)

if not df_chart.empty:
    st.header(f"📊 {target} 深度分析報告")
    tab_tech, tab_chips, tab_news = st.tabs(["📈 技術分析(日K)", "💰 籌碼分析", "📰 相關新聞"])
    
    with tab_tech:
        st.caption("提示：右側圖表目前顯示為【日K線】，掃描邏輯若為策略二，其條件為【週線】級別的判斷。")
        
        chart_zoom = st.radio("🔍 圖表顯示區間 (不影響掃描運算)", ["近 3 個月", "近半年", "近 1 年", "顯示全部"], horizontal=True, index=3)
        
        if chart_zoom == "近 3 個月":
            df_plot = df_chart.tail(66)
        elif chart_zoom == "近半年":
            df_plot = df_chart.tail(132)
        elif chart_zoom == "近 1 年":
            df_plot = df_chart.tail(250)
        else:
            df_plot = df_chart
            
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.7, 0.3])
        fig.add_trace(go.Candlestick(x=df_plot.index, open=df_plot['Open'], high=df_plot['High'], low=df_plot['Low'], close=df_plot['Close'], name='K線'), row=1, col=1)
        
        fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot['MA10'], name='10MA', line=dict(color='orange', width=1)), row=1, col=1)
        fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot['MA20'], name='20MA', line=dict(color='blue', width=1)), row=1, col=1)
        fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot['MA60'], name='60MA', line=dict(color='green', width=1.5)), row=1, col=1)
        fig.add_trace(go.Scatter(x=df_plot.index, y=df_plot['MA180'], name='180MA', line=dict(color='purple', width=2)), row=1, col=1)
        
        fig.add_trace(go.Bar(x=df_plot.index, y=df_plot['Volume'], name='成交量', marker_color=df_plot['Color']), row=2, col=1)
        
        # 💡 修復：將原本報 warning 的寫法更新為標準無痛寫法
        fig.update_layout(height=700, xaxis_rangeslider_visible=False, hovermode='x unified')
        st.plotly_chart(fig, use_container_width=True)

    with tab_chips:
        st.subheader("三大法人買賣超 (範例)")
        st.info("💡 這裡未來可透過 api.legal_person_daily() 抓取永豐金籌碼數據。")
        dummy_chips = pd.DataFrame({'日期': df_chart.index[-5:], '外資': [100, -50, 200, 300, 150], '投信': [20, 10, -5, 40, 80]}).set_index('日期')
        st.bar_chart(dummy_chips)

    with tab_news:
        st.subheader(f"🔍 {target} 最新市場消息")
        with st.spinner("搜尋最新在地新聞..."):
            news_items = get_taiwan_stock_news(target)
        if news_items:
            for item in news_items:
                st.markdown(f"#### 🔹 [{item['title']}]({item['link']})")
                st.caption(f"發布時間: {item['date']}")
                st.divider()
        else:
            st.warning("目前沒有找到相關新聞，請稍後再試。")
else:
    st.error(f"⚠️ 找不到 {target} 的資料。可能是股票近期停牌、轉換市場，或 Yahoo 伺服器短暫不穩，請稍後再試。")
