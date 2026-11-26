import hashlib
from urllib.parse import quote
from flask import Flask, request, make_response, redirect, render_template_string
import db

app = Flask(__name__)
FAS_KEY = "MySecretKey12345"  # /etc/config/opennds-এর faskey-এর সাথে হুবহু মিল থাকতে হবে

HTML_LOGIN = """
<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Wi-Fi Login</title>
<style>
  body { font-family: sans-serif; background: #f4f6f9; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
  .box { background: #fff; padding: 25px; border-radius: 10px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); width: 90%; max-width: 340px; text-align: center; }
  input { width: 100%; padding: 10px; margin: 8px 0; border: 1px solid #ccc; border-radius: 6px; box-sizing: border-box; }
  button { width: 100%; padding: 10px; border: none; border-radius: 6px; font-size: 16px; cursor: pointer; margin-top: 8px; }
  .btn-main { background: #007bff; color: #fff; }
  .btn-guest { background: #28a745; color: #fff; }
  .msg { color: #d9534f; font-size: 14px; margin-bottom: 10px; font-weight: bold; }
  .note { font-size: 12px; color: #666; margin-top: 12px; }
</style>
</head>
<body>
<div class="box">
  <h2>Wi-Fi লগইন</h2>
  {% if msg %}<div class="msg">{{ msg }}</div>{% endif %}
  <form method="POST" action="/login">
    <input type="hidden" name="hid" value="{{ hid }}">
    <input type="hidden" name="clientmac" value="{{ clientmac }}">
    <input type="hidden" name="gatewayaddress" value="{{ gatewayaddress }}">
    <input type="hidden" name="redir" value="{{ redir }}">
    <input type="text" name="user_id" placeholder="ইউজার আইডি" required>
    <input type="password" name="password" placeholder="পাসওয়ার্ড" required>
    <button type="submit" class="btn-main">কানেক্ট করুন</button>
  </form>
  <form method="POST" action="/guest">
    <input type="hidden" name="hid" value="{{ hid }}">
    <input type="hidden" name="clientmac" value="{{ clientmac }}">
    <input type="hidden" name="gatewayaddress" value="{{ gatewayaddress }}">
    <input type="hidden" name="redir" value="{{ redir }}">
    <button type="submit" class="btn-guest">৭ দিনের ফ্রি গেস্ট ট্রায়াল</button>
  </form>
  <div class="note">টোকেন সেভ রাখতে Chrome বা Safari ব্রাউজার ব্যবহার করুন।</div>
</div>
</body>
</html>
"""


def build_auth_url(gatewayaddress, hid, redir):
    tok = hashlib.sha256((hid + FAS_KEY).encode("utf-8")).hexdigest()
    safe_redir = quote(redir or "http://example.com", safe="")
    return f"http://{gatewayaddress}/opennds_auth/?tok={tok}&redir={safe_redir}"


@app.route("/fas", methods=["GET"])
def fas_entry():
    hid = request.args.get("hid", "")
    clientmac = request.args.get("clientmac", "")
    gatewayaddress = request.args.get("gatewayaddress", "")
    redir = request.args.get("redir", "http://example.com")
    token = request.cookies.get("wifi_token")

    if token:
        cust = db.check_customer_token(token, clientmac)
        if cust:
            if cust["status"] == "ON" and gatewayaddress and hid:
                return redirect(build_auth_url(gatewayaddress, hid, redir))
            return render_template_string(
                HTML_LOGIN,
                msg="আপনার ইন্টারনেট সংযোগটি বর্তমানে বন্ধ (OFF) আছে।",
                hid=hid, clientmac=clientmac, gatewayaddress=gatewayaddress, redir=redir
            )

    g_token, g_valid, g_msg = db.check_or_create_guest(token, clientmac, create=False)
    if g_valid and gatewayaddress and hid:
        return redirect(build_auth_url(gatewayaddress, hid, redir))

    return render_template_string(
        HTML_LOGIN, msg=g_msg, hid=hid, clientmac=clientmac,
        gatewayaddress=gatewayaddress, redir=redir
    )


@app.route("/login", methods=["POST"])
def do_login():
    user_id = request.form.get("user_id", "").strip()
    password = request.form.get("password", "").strip()
    hid = request.form.get("hid", "")
    clientmac = request.form.get("clientmac", "")
    gatewayaddress = request.form.get("gatewayaddress", "")
    redir = request.form.get("redir", "http://example.com")
    ua = request.headers.get("User-Agent", "")[:120]

    token, msg = db.login_customer(user_id, password, clientmac, ua)
    if not token:
        return render_template_string(
            HTML_LOGIN, msg=msg, hid=hid, clientmac=clientmac,
            gatewayaddress=gatewayaddress, redir=redir
        )

    if not gatewayaddress or not hid:
        return "লগইন সফল হয়েছে (Test Mode - openNDS প্যারামিটার পাওয়া যায়নি)।"

    resp = make_response(redirect(build_auth_url(gatewayaddress, hid, redir)))
    resp.set_cookie("wifi_token", token, max_age=31536000, samesite="Lax")
    return resp


@app.route("/guest", methods=["POST"])
def do_guest():
    hid = request.form.get("hid", "")
    clientmac = request.form.get("clientmac", "")
    gatewayaddress = request.form.get("gatewayaddress", "")
    redir = request.form.get("redir", "http://example.com")
    token = request.cookies.get("wifi_token")

    g_token, g_valid, g_msg = db.check_or_create_guest(token, clientmac, create=True)
    if not g_valid:
        return render_template_string(
            HTML_LOGIN, msg=g_msg, hid=hid, clientmac=clientmac,
            gatewayaddress=gatewayaddress, redir=redir
        )

    if not gatewayaddress or not hid:
        return "গেস্ট ট্রায়াল চালু হয়েছে (Test Mode - openNDS প্যারামিটার পাওয়া যায়নি)।"

    resp = make_response(redirect(build_auth_url(gatewayaddress, hid, redir)))
    resp.set_cookie("wifi_token", g_token, max_age=31536000, samesite="Lax")
    return resp


if __name__ == "__main__":
    db.init_db()
    app.run(host="0.0.0.0", port=5000, threaded=True)