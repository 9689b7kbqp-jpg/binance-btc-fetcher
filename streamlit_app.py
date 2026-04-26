from __future__ import annotations

import json
import tempfile
from pathlib import Path

import streamlit as st

from fetch_binance_public_robust import fetch_snapshot

st.set_page_config(page_title="Binance BTC/USDC Fetcher", layout="wide")
st.title("Binance BTC/USDC Public Fetcher")

symbol = st.text_input("Symbol", value="BTCUSDC")
hours = st.number_input("Fenêtre aggTrades (heures)", min_value=1, max_value=24, value=2, step=1)
kline_limit = st.number_input("Nombre de bougies 1h", min_value=20, max_value=1000, value=100, step=10)

if st.button("Récupérer les données"):
    with st.spinner("Téléchargement des endpoints publics Binance..."):
        data = fetch_snapshot(symbol=symbol.upper(), hours=int(hours), kline_limit=int(kline_limit))

    st.success(f"Données récupérées. aggTrades: {data['meta']['agg_trade_count']}")
    st.subheader("Résumé")
    st.json({
        "meta": data["meta"],
        "ticker_price": data["ticker_price"],
        "book_ticker": data["book_ticker"],
        "ticker_24hr": {
            "lastPrice": data["ticker_24hr"].get("lastPrice"),
            "highPrice": data["ticker_24hr"].get("highPrice"),
            "lowPrice": data["ticker_24hr"].get("lowPrice"),
            "volume": data["ticker_24hr"].get("volume"),
            "quoteVolume": data["ticker_24hr"].get("quoteVolume"),
        },
    })

    payload = json.dumps(data, indent=2, ensure_ascii=False)
    st.download_button(
        "Télécharger le snapshot JSON",
        data=payload,
        file_name=f"{symbol.upper()}_snapshot.json",
        mime="application/json",
    )
