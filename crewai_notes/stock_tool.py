'''
custom tool : 

pip install yfinance

tool : calculate the stock price using stock symbol (AAPL) and change in the stock price
'''

import yfinance as yf
from crewai.tools import tool

@tool("Get share price")
def get_stock_price(symbol: str):
    '''
    GETS THE CLOSING PRICE AND 1 MONTH CHANGE IN THE PRICE OF THE STOCK SYMBOL PROVIDED
    '''
    prices = yf.Ticker(symbol).history(period="1mo")["Close"]
    if prices.empty:
        return f"No data found for symbol: {symbol}"
    latest = prices.iloc[-1]
    change = (latest-prices.iloc[0])/prices.iloc[0]*100
    return f"{symbol} latest closing price: {latest:.2f} and 1 month change: {change:.2f}%"

if __name__ == "__main__":
    print(get_stock_price.run(symbol="TSLA"))