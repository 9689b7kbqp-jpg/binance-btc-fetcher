# Binance BTC/USDC public fetcher

## Fichiers
- `fetch_binance_public_robust.py` : script CLI paginé robuste pour aggTrades
- `streamlit_app.py` : mini interface web
- `requirements.txt` : dépendances

## Usage local
```bash
python fetch_binance_public_robust.py --symbol BTCUSDC --hours 2 --kline-limit 100 --out btcusdc_snapshot.json
```

## Usage web local (Streamlit)
```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Déploiement Streamlit Community Cloud
- pousser ces fichiers sur GitHub
- aller sur share.streamlit.io
- cliquer `Create app`
- choisir le dépôt, la branche et `streamlit_app.py`
