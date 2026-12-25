from __future__ import annotations

import ast
import json
import math
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

HOST = "127.0.0.1"
PORT = 8000


class CalculatorError(ValueError):
    pass


class SafeEvaluator(ast.NodeVisitor):
    operators = {
        ast.Add: lambda left, right: left + right,
        ast.Sub: lambda left, right: left - right,
        ast.Mult: lambda left, right: left * right,
        ast.Div: lambda left, right: left / right,
        ast.FloorDiv: lambda left, right: left // right,
        ast.Mod: lambda left, right: left % right,
        ast.Pow: lambda left, right: left**right,
    }
    unary_operators = {
        ast.UAdd: lambda value: value,
        ast.USub: lambda value: -value,
    }
    constants = {"pi": math.pi, "e": math.e}
    functions = {
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "log": math.log10,
        "ln": math.log,
        "abs": abs,
        "round": round,
    }

    def visit_Expression(self, node):
        return self.visit(node.body)

    def visit_Constant(self, node):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise CalculatorError("Only numbers are allowed")
        return node.value

    def visit_Name(self, node):
        if node.id not in self.constants:
            raise CalculatorError(f"Unknown name: {node.id}")
        return self.constants[node.id]

    def visit_BinOp(self, node):
        operation = self.operators.get(type(node.op))
        if operation is None:
            raise CalculatorError("That operator is not supported")
        left = self.visit(node.left)
        right = self.visit(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise CalculatorError("Exponent is too large")
        result = operation(left, right)
        if not math.isfinite(result):
            raise CalculatorError("Result is outside the supported range")
        return result

    def visit_UnaryOp(self, node):
        operation = self.unary_operators.get(type(node.op))
        if operation is None:
            raise CalculatorError("That operator is not supported")
        return operation(self.visit(node.operand))

    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id not in self.functions:
            raise CalculatorError("That function is not supported")
        if node.keywords:
            raise CalculatorError("Named arguments are not supported")
        arguments = [self.visit(argument) for argument in node.args]
        return self.functions[node.func.id](*arguments)

    def generic_visit(self, node):
        raise CalculatorError("That expression is not supported")


def calculate(expression: str):
    if not expression or len(expression) > 160:
        raise CalculatorError("Enter an expression up to 160 characters")
    try:
        tree = ast.parse(expression, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 80:
            raise CalculatorError("Expression is too complex")
        result = SafeEvaluator().visit(tree)
        if not isinstance(result, (int, float)) or not math.isfinite(result):
            raise CalculatorError("Result is outside the supported range")
        return result
    except (SyntaxError, ZeroDivisionError, OverflowError, ValueError, TypeError) as error:
        if isinstance(error, CalculatorError):
            raise
        raise CalculatorError(str(error) or "Could not calculate that expression") from error


class ConversionError(ValueError):
    pass


class RateUnavailable(Exception):
    pass


def convert_usd_to_inr(raw_amount):
    if isinstance(raw_amount, bool) or len(str(raw_amount)) > 50:
        raise ConversionError("Enter a valid dollar amount")
    try:
        amount = Decimal(str(raw_amount))
    except InvalidOperation as error:
        raise ConversionError("Enter a valid dollar amount") from error
    if not amount.is_finite() or amount < 0 or amount > Decimal("1000000000000"):
        raise ConversionError("Enter an amount from 0 to 1 trillion USD")

    request = Request(
        "https://open.er-api.com/v6/latest/USD",
        headers={"User-Agent": "FieldnoteCalculator/1.0"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))
        if data.get("result") != "success":
            raise ValueError("Rate provider returned an unsuccessful response")
        rate = Decimal(str(data["rates"]["INR"]))
        updated = str(data.get("time_last_update_utc", "Latest available rate"))
    except (OSError, TimeoutError, ValueError, KeyError, TypeError, InvalidOperation) as error:
        raise RateUnavailable("Live exchange rates are temporarily unavailable") from error

    if not rate.is_finite() or rate <= 0:
        raise RateUnavailable("Live exchange rates are temporarily unavailable")
    try:
        amount_inr = (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as error:
        raise ConversionError("That amount is too large to convert") from error
    return {
        "amount_usd": str(amount),
        "amount_inr": str(amount_inr),
        "rate": str(rate),
        "updated": updated,
    }


PAGE = r'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#111611">
  <title>Fieldnote Calculator</title>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Manrope:wght@400;500;600;700;800&display=swap');
    :root {
      color-scheme: dark;
      --ink: #eef2e8;
      --muted: #8b9586;
      --line: #2c352c;
      --panel: #171e18;
      --panel-hi: #1e2820;
      --acid: #d4f36a;
      --mint: #80ddbd;
      --coral: #ee8c72;
    }
    * { box-sizing: border-box; }
    body {
      min-height: 100vh; margin: 0; color: var(--ink);
      background-color: #111611;
      background-image: radial-gradient(ellipse at 12% 8%, #243124 0, transparent 34%),
                        radial-gradient(ellipse at 90% 92%, #182b26 0, transparent 38%),
                        linear-gradient(#ffffff06 1px, transparent 1px),
                        linear-gradient(90deg, #ffffff06 1px, transparent 1px);
      background-size: auto, auto, 42px 42px, 42px 42px;
      font-family: Manrope, 'Segoe UI', sans-serif;
      display: grid; place-items: center; padding: 36px 20px;
    }
    .shell { width: min(960px, 100%); }
    .topbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 22px; }
    .brand { display: flex; align-items: center; gap: 12px; }
    .brand-mark { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 12px; background: var(--acid); color: #172015; font-size: 20px; font-weight: 800; }
    .brand-name { font-size: 14px; font-weight: 800; letter-spacing: .02em; }
    .brand-sub { color: var(--muted); font: 11px 'DM Mono', monospace; margin-top: 3px; }
    .live { display: flex; align-items: center; gap: 8px; color: #adb6a8; font: 11px 'DM Mono', monospace; text-transform: uppercase; letter-spacing: .1em; }
    .live::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: var(--mint); box-shadow: 0 0 12px #80ddbd88; }
    .workspace { display: grid; grid-template-columns: minmax(0, 1fr) 270px; border: 1px solid #334033; border-radius: 18px; background: #141a15eF; box-shadow: 0 28px 90px #05080588; overflow: hidden; }
    .main { padding: 30px; }
    .mode-switch { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px; padding: 4px; margin-bottom: 16px; border: 1px solid var(--line); border-radius: 10px; background: #101611; }
    .mode-option { min-height: 37px; border-radius: 7px; color: var(--muted); background: transparent; font-size: 12px; }
    .mode-option[aria-selected="true"] { color: #182016; background: var(--acid); }
    .screen { min-height: 177px; display: flex; flex-direction: column; justify-content: flex-end; padding: 21px 22px; margin-bottom: 19px; border: 1px solid #303b30; border-radius: 12px; background: linear-gradient(145deg, #202921, #171e18 72%); overflow: hidden; }
    .screen-label { display: flex; justify-content: space-between; color: var(--muted); font: 10px 'DM Mono', monospace; letter-spacing: .12em; text-transform: uppercase; }
    .expression { min-height: 38px; overflow: hidden; text-align: right; white-space: nowrap; color: #a6b19f; font: 17px 'DM Mono', monospace; margin-top: 19px; }
    .result { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: right; color: var(--ink); font-size: clamp(30px, 6vw, 44px); line-height: 1.2; font-weight: 600; letter-spacing: 0; }
    .keys { display: grid; grid-template-columns: repeat(4, 1fr); gap: 9px; }
    button { border: 0; color: var(--ink); font: 600 15px Manrope, 'Segoe UI', sans-serif; cursor: pointer; transition: background .16s, transform .16s, color .16s; }
    button:hover { transform: translateY(-1px); }
    button:active { transform: translateY(1px) scale(.98); }
    .key { min-height: 57px; border: 1px solid #303a30; border-radius: 9px; background: #202720; }
    .key:hover { background: #29332a; }
    .key.utility { background: #1a241d; color: var(--mint); }
    .key.operator { color: var(--acid); background: #252d22; font-size: 19px; }
    .key.equals { color: #182016; background: var(--acid); border-color: var(--acid); font-size: 20px; }
    .key.equals:hover { background: #e0ff86; }
    .key:focus-visible, .clear-history:focus-visible { outline: 2px solid var(--mint); outline-offset: 2px; }
    .converter[hidden], .keys[hidden] { display: none; }
    .converter { padding: 5px 1px 0; }
    .converter label { display: block; margin-bottom: 9px; color: #b8c2b3; font-size: 12px; font-weight: 700; }
    .amount-row { display: grid; grid-template-columns: 38px minmax(0, 1fr) auto; align-items: center; min-height: 57px; border: 1px solid #3a4839; border-radius: 9px; background: #202720; overflow: hidden; }
    .currency-symbol { color: var(--mint); text-align: center; font: 17px 'DM Mono', monospace; }
    .amount-input { width: 100%; min-width: 0; padding: 13px 4px; border: 0; outline: 0; color: var(--ink); background: transparent; font: 16px 'DM Mono', monospace; }
    .convert-button { align-self: stretch; padding: 0 17px; color: #182016; background: var(--acid); font-size: 12px; font-weight: 800; }
    .convert-button:hover { background: #e0ff86; }
    .convert-button:disabled { cursor: wait; opacity: .65; }
    .conversion-meta { min-height: 34px; padding-top: 13px; color: var(--muted); font: 10px 'DM Mono', monospace; line-height: 1.5; }
    .mode-option:focus-visible, .convert-button:focus-visible, .amount-input:focus-visible { outline: 2px solid var(--mint); outline-offset: 2px; }
    .history { display: flex; flex-direction: column; min-height: 100%; border-left: 1px solid var(--line); background: #171d18; }
    .history-head { display: flex; align-items: center; justify-content: space-between; padding: 27px 22px 19px; border-bottom: 1px solid var(--line); }
    .history-title { font-size: 12px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
    .clear-history { padding: 4px 0; color: var(--muted); background: transparent; font: 11px 'DM Mono', monospace; }
    .clear-history:hover { color: var(--coral); }
    .history-list { flex: 1; padding: 7px 12px; overflow-y: auto; max-height: 440px; }
    .history-empty { margin: 30px 10px; color: #788276; text-align: center; font-size: 12px; line-height: 1.7; }
    .history-item { display: block; width: 100%; padding: 14px 10px; border-bottom: 1px solid #283128; background: transparent; text-align: right; }
    .history-item:hover { background: #202820; }
    .history-expression { overflow: hidden; color: var(--muted); text-overflow: ellipsis; white-space: nowrap; font: 11px 'DM Mono', monospace; }
    .history-result { margin-top: 5px; color: var(--ink); font: 16px 'DM Mono', monospace; }
    .history-foot { padding: 16px 22px; border-top: 1px solid var(--line); color: #788276; font: 10px 'DM Mono', monospace; }
    .error { color: var(--coral); font-size: 14px; }
    @media (max-width: 700px) {
      body { padding: 22px 12px; place-items: start center; }
      .workspace { grid-template-columns: 1fr; }
      .main { padding: 18px; }
      .screen { min-height: 150px; }
      .key { min-height: 53px; }
      .history { border-left: 0; border-top: 1px solid var(--line); }
      .history-list { max-height: 190px; }
      .history-head { padding: 17px 20px 12px; }
      .history-foot { padding: 12px 20px; }
    }
    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition-duration: .01ms !important; } }
  </style>
</head>
<body>
  <main class="shell">
    <header class="topbar">
      <div class="brand"><div class="brand-mark">ƒ</div><div><div class="brand-name">Fieldnote</div><div class="brand-sub">A CALCULATOR FOR CLEAR THINKING</div></div></div>
      <div class="live">Ready</div>
    </header>
    <section class="workspace" aria-label="Calculator">
      <div class="main">
        <div class="mode-switch" role="tablist" aria-label="Calculator mode">
          <button class="mode-option" type="button" role="tab" aria-selected="true" data-mode="calculate">Calculator</button>
          <button class="mode-option" type="button" role="tab" aria-selected="false" data-mode="convert">USD to INR</button>
        </div>
        <div class="screen" aria-live="polite">
          <div class="screen-label"><span>Expression</span><span id="mode">STANDARD</span></div>
          <div class="expression" id="expression">&nbsp;</div>
          <div class="result" id="result">0</div>
        </div>
        <form class="converter" id="converter" hidden>
          <label for="usdAmount">Amount in US dollars</label>
          <div class="amount-row">
            <span class="currency-symbol" aria-hidden="true">$</span>
            <input class="amount-input" id="usdAmount" name="amount" type="number" min="0" step="any" inputmode="decimal" value="1" required>
            <button class="convert-button" id="convertButton" type="submit">Convert</button>
          </div>
          <div class="conversion-meta" id="conversionMeta" aria-live="polite">Live USD to INR exchange rate</div>
        </form>
        <div class="keys" id="keys">
          <button class="key utility" data-action="clear">AC</button>
          <button class="key utility" data-action="backspace" aria-label="Delete last character">⌫</button>
          <button class="key utility" data-value="(">(</button>
          <button class="key operator" data-value="/">÷</button>
          <button class="key" data-value="7">7</button><button class="key" data-value="8">8</button><button class="key" data-value="9">9</button><button class="key operator" data-value="*">×</button>
          <button class="key" data-value="4">4</button><button class="key" data-value="5">5</button><button class="key" data-value="6">6</button><button class="key operator" data-value="-">−</button>
          <button class="key" data-value="1">1</button><button class="key" data-value="2">2</button><button class="key" data-value="3">3</button><button class="key operator" data-value="+">+</button>
          <button class="key utility" data-value=")">)</button><button class="key zero" data-value="0">0</button><button class="key" data-value=".">.</button><button class="key equals" data-action="equals" aria-label="Calculate">=</button>
        </div>
      </div>
      <aside class="history">
        <div class="history-head"><div class="history-title">Recent</div><button class="clear-history" id="clearHistory">CLEAR</button></div>
        <div class="history-list" id="history"><p class="history-empty">Your calculations<br>will appear here.</p></div>
        <div class="history-foot">PYTHON POWERED · LIVE USD RATE</div>
      </aside>
    </section>
  </main>
  <script>
    const expressionNode = document.querySelector('#expression');
    const resultNode = document.querySelector('#result');
    const historyNode = document.querySelector('#history');
    const keysNode = document.querySelector('#keys');
    const converterNode = document.querySelector('#converter');
    const amountNode = document.querySelector('#usdAmount');
    const conversionMetaNode = document.querySelector('#conversionMeta');
    const convertButton = document.querySelector('#convertButton');
    let expression = '';
    let justCalculated = false;
    const pretty = value => value.replaceAll('*', '×').replaceAll('/', '÷').replaceAll('-', '−');
    const usdFormat = value => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(Number(value));
    const inrFormat = value => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(value));

    function showExpression() { expressionNode.textContent = expression ? pretty(expression) : '\u00a0'; }
    function setMode(mode) {
      const converting = mode === 'convert';
      document.querySelectorAll('.mode-option').forEach(button => {
        button.setAttribute('aria-selected', String(button.dataset.mode === mode));
      });
      document.querySelector('#mode').textContent = converting ? 'USD TO INR' : 'STANDARD';
      keysNode.hidden = converting;
      converterNode.hidden = !converting;
      if (converting) {
        expressionNode.textContent = `${usdFormat(amountNode.value)} USD`;
        resultNode.textContent = 'Convert to see INR';
        resultNode.classList.remove('error');
      } else {
        showExpression();
        if (!expression) resultNode.textContent = '0';
      }
    }
    function append(value) {
      if (justCalculated && /[0-9.(]/.test(value)) expression = '';
      justCalculated = false;
      expression += value;
      showExpression();
      resultNode.textContent = expression ? pretty(expression) : '0';
      resultNode.classList.remove('error');
    }
    async function calculate() {
      if (!expression) return;
      try {
        const response = await fetch('/calculate', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ expression })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not calculate');
        const formatted = Number(data.result.toPrecision(12)).toString();
        resultNode.textContent = formatted;
        resultNode.classList.remove('error');
        addHistory(expression, formatted);
        expression = formatted;
        showExpression();
        justCalculated = true;
      } catch (error) {
        resultNode.textContent = error.message;
        resultNode.classList.add('error');
      }
    }
    function addHistory(input, output, onSelect = null) {
      const empty = historyNode.querySelector('.history-empty');
      if (empty) empty.remove();
      const item = document.createElement('button');
      item.className = 'history-item';
      item.innerHTML = '<div class="history-expression"></div><div class="history-result"></div>';
      item.querySelector('.history-expression').textContent = pretty(input);
      item.querySelector('.history-result').textContent = output;
      item.addEventListener('click', () => {
        if (onSelect) { onSelect(); return; }
        setMode('calculate'); expression = output; justCalculated = true; showExpression(); resultNode.textContent = output;
      });
      historyNode.prepend(item);
      while (historyNode.children.length > 10) historyNode.lastElementChild.remove();
    }
    async function convertCurrency(event) {
      event.preventDefault();
      if (!converterNode.reportValidity()) return;
      convertButton.disabled = true;
      convertButton.textContent = '...';
      resultNode.textContent = 'Fetching live rate';
      resultNode.classList.remove('error');
      try {
        const response = await fetch('/convert', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ amount: amountNode.value })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not convert amount');
        const formatted = inrFormat(data.amount_inr);
        const rate = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 4 }).format(Number(data.rate));
        expressionNode.textContent = `${usdFormat(data.amount_usd)} USD · 1 USD = ₹${rate}`;
        resultNode.textContent = formatted;
        conversionMetaNode.textContent = `Rate updated ${data.updated}`;
        addHistory(`${usdFormat(data.amount_usd)} USD → INR`, formatted, () => {
          setMode('convert'); amountNode.value = data.amount_usd;
          expressionNode.textContent = `${usdFormat(data.amount_usd)} USD · 1 USD = ₹${rate}`;
          resultNode.textContent = formatted; conversionMetaNode.textContent = `Rate updated ${data.updated}`;
        });
      } catch (error) {
        resultNode.textContent = error.message;
        resultNode.classList.add('error');
      } finally {
        convertButton.disabled = false;
        convertButton.textContent = 'Convert';
      }
    }
    document.querySelectorAll('.mode-option').forEach(button => {
      button.addEventListener('click', () => setMode(button.dataset.mode));
    });
    converterNode.addEventListener('submit', convertCurrency);
    amountNode.addEventListener('input', () => {
      expressionNode.textContent = `${usdFormat(amountNode.value || 0)} USD`;
      resultNode.textContent = 'Convert to see INR';
      resultNode.classList.remove('error');
    });
    document.querySelector('#keys').addEventListener('click', event => {
      const button = event.target.closest('button');
      if (!button) return;
      if (button.dataset.action === 'clear') {
        expression = ''; justCalculated = false; showExpression(); resultNode.textContent = '0'; resultNode.classList.remove('error');
      } else if (button.dataset.action === 'backspace') {
        expression = expression.slice(0, -1); justCalculated = false; showExpression(); resultNode.textContent = expression ? pretty(expression) : '0'; resultNode.classList.remove('error');
      } else if (button.dataset.action === 'equals') calculate();
      else append(button.dataset.value);
    });
    document.querySelector('#clearHistory').addEventListener('click', () => {
      historyNode.innerHTML = '<p class="history-empty">Your calculations<br>will appear here.</p>';
    });
    document.addEventListener('keydown', event => {
      if (event.target instanceof HTMLInputElement) return;
      if (/^[0-9().+\-*/]$/.test(event.key)) append(event.key);
      else if (event.key === 'Enter' || event.key === '=') { event.preventDefault(); calculate(); }
      else if (event.key === 'Backspace') { expression = expression.slice(0, -1); justCalculated = false; showExpression(); resultNode.textContent = expression ? pretty(expression) : '0'; }
      else if (event.key === 'Escape') { expression = ''; justCalculated = false; showExpression(); resultNode.textContent = '0'; resultNode.classList.remove('error'); }
    });
  </script>
</body>
</html>'''


class CalculatorHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
      if self.path not in ("/calculate", "/convert"):
        self.send_error(404)
        return
      try:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 2048:
          raise CalculatorError("Request is too large")
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
          raise CalculatorError("Request must be a JSON object")
        if self.path == "/calculate":
          response = {"result": calculate(payload.get("expression", ""))}
        else:
          response = convert_usd_to_inr(payload.get("amount"))
        status = 200
      except RateUnavailable as error:
        response = {"error": str(error)}
        status = 502
      except (CalculatorError, ConversionError, ValueError, AttributeError, TypeError) as error:
        response = {"error": str(error) or "Invalid request"}
        status = 400
      body = json.dumps(response, allow_nan=False).encode("utf-8")
      self.send_response(status)
      self.send_header("Content-Type", "application/json; charset=utf-8")
      self.send_header("Content-Length", str(len(body)))
      self.end_headers()
      self.wfile.write(body)

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {args[0]}")


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), CalculatorHandler)
    print(f"Calculator running at http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nCalculator server stopped.")
    finally:
        server.server_close()
