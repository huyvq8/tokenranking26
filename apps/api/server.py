
from fastapi import FastAPI
from core.portfolio.engine import Portfolio

app = FastAPI()
portfolio = Portfolio()

@app.get("/portfolio")
def get_portfolio():
    return portfolio.summary()

@app.get("/health")
def health():
    return {"status":"ok"}
