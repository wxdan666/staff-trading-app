import eventlet
eventlet.monkey_patch()

from flask import Flask, render_template, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_socketio import SocketIO, emit
import random
import time

app = Flask(__name__)
app.config['SECRET_KEY'] = 'stav_finish_pro'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
db = SQLAlchemy(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# --- МОДЕЛИ ДАННЫХ ---
class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    symbol = db.Column(db.String(10))
    target_price = db.Column(db.Float)
    is_active = db.Column(db.Boolean, default=True)

with app.app_context():
    db.create_all()

# --- РОССИЙСКИЕ АКЦИИ (Данные в рублях) ---
stocks_data = {
    "SBER": {"price": 285.40, "history": []},
    "GAZP": {"price": 162.15, "history": []},
    "LKOH": {"price": 7150.0, "history": []},
    "ROSN": {"price": 575.30, "history": []}
}

# Предварительная генерация истории (30 точек), чтобы график был красивым сразу
for s in stocks_data:
    base = stocks_data[s]["price"]
    for i in range(30):
        base *= (1 + random.uniform(-0.01, 0.01))
        stocks_data[s]["history"].append(round(base, 2))

def market_engine():
    """Движок имитации реальных торгов"""
    while True:
        with app.app_context():
            for s in stocks_data:
                # Имитируем волатильность
                change = random.uniform(-0.002, 0.002)
                stocks_data[s]["price"] = round(stocks_data[s]["price"] * (1 + change), 2)

                # Добавляем в историю (храним последние 50 точек)
                stocks_data[s]["history"].append(stocks_data[s]["price"])
                if len(stocks_data[s]["history"]) > 50:
                    stocks_data[s]["history"].pop(0)

                # Отправляем данные на фронтенд
                socketio.emit('market_data', {
                    'symbol': s,
                    'price': stocks_data[s]["price"],
                    'time': time.strftime("%H:%M:%S")
                })

                # Проверка алертов
                alert = Alert.query.filter_by(symbol=s, is_active=True).first()
                if alert and abs(stocks_data[s]["price"] - alert.target_price) < (stocks_data[s]["price"] * 0.001):
                    socketio.emit('alert_ring', {'msg': f"🔔 {s} достиг отметки {alert.target_price}₽!"})
                    alert.is_active = False
                    db.session.commit()

        socketio.sleep(2)

# Запускаем движок как фоновую задачу SocketIO (совместимо с eventlet/gunicorn)
socketio.start_background_task(market_engine)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/get_initial_data/<symbol>')
def get_initial_data(symbol):
    if symbol in stocks_data:
        return jsonify({
            "history": stocks_data[symbol]["history"],
            "labels": [f"-{i}" for i in range(len(stocks_data[symbol]["history"]), 0, -1)]
        })
    return jsonify({"error": "Not found"}), 404

@app.route('/set_alert', methods=['POST'])
def set_alert():
    data = request.json
    db.session.add(Alert(symbol=data['symbol'], target_price=float(data['price'])))
    db.session.commit()
    return jsonify({"status": "ok"})

if __name__ == '__main__':
    socketio.run(app, debug=True, port=5001)
