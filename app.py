import os, json, hmac, hashlib, secrets, urllib.parse
from datetime import datetime, timedelta
from functools import wraps
import requests
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-this-secret-before-deploying")
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///sonu_shop.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

DISCOUNT = 0.30
CURRENCY = "INR"

class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(15), unique=True, nullable=False)
    name = db.Column(db.String(100), default="")
    age = db.Column(db.Integer)
    gender = db.Column(db.String(20), default="")
    address = db.Column(db.Text, default="")
    city = db.Column(db.String(80), default="")
    state = db.Column(db.String(80), default="")
    pincode = db.Column(db.String(10), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class OTP(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(15), nullable=False)
    code_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, default=0)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, default="")
    price_paise = db.Column(db.Integer, nullable=False)
    image_url = db.Column(db.String(500), default="")
    stock = db.Column(db.Integer, default=100)
    active = db.Column(db.Boolean, default=True)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(30), unique=True, nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), nullable=False)
    items_json = db.Column(db.Text, nullable=False)
    subtotal_paise = db.Column(db.Integer, nullable=False)
    discount_paise = db.Column(db.Integer, default=0)
    total_paise = db.Column(db.Integer, nullable=False)
    payment_method = db.Column(db.String(20), nullable=False)
    payment_status = db.Column(db.String(30), default="pending")
    order_status = db.Column(db.String(30), default="placed")
    razorpay_order_id = db.Column(db.String(100), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    customer = db.relationship("Customer", backref="orders")

def money(paise):
    return f"₹{paise/100:,.2f}"

@app.context_processor
def inject_globals():
    return {"money": money, "shop_name": os.getenv("SHOP_NAME", "SONU SHOP")}

def current_customer():
    cid = session.get("customer_id")
    return db.session.get(Customer, cid) if cid else None

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_customer():
            flash("ऑर्डर करने के लिए पहले मोबाइल नंबर से लॉगिन करें।", "warning")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapped

def send_otp(phone, code):
    # Real SMS provider: configure MSG91 in .env. Development mode logs code to terminal.
    authkey = os.getenv("MSG91_AUTHKEY", "")
    template_id = os.getenv("MSG91_TEMPLATE_ID", "")
    if authkey and template_id:
        url = "https://control.msg91.com/api/v5/otp"
        r = requests.post(url, headers={"authkey": authkey, "Content-Type": "application/json"},
                          json={"template_id": template_id, "mobile": "91"+phone, "otp": code}, timeout=15)
        r.raise_for_status()
    else:
        print(f"[DEV ONLY] SONU SHOP OTP for {phone}: {code}")

def send_whatsapp(order):
    token = os.getenv("WHATSAPP_TOKEN", "")
    phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    template = os.getenv("WHATSAPP_TEMPLATE_NAME", "")
    if not (token and phone_id and template):
        print(f"[WhatsApp not configured] Order {order.order_number}; set WhatsApp Cloud API values in .env")
        return False
    c = order.customer
    items = json.loads(order.items_json)
    product_lines = ", ".join([f'{i["name"]} x{i["qty"]}' for i in items])
    # Approved WhatsApp template must have matching body parameters in Meta Business Manager.
    payload = {"messaging_product":"whatsapp","to":"91"+c.phone,"type":"template",
      "template":{"name":template,"language":{"code":"en"},
      "components":[{"type":"body","parameters":[
        {"type":"text","text":c.name or "Customer"},
        {"type":"text","text":order.order_number},
        {"type":"text","text":product_lines[:900]},
        {"type":"text","text":money(order.total_paise)},
        {"type":"text","text":order.payment_status}
      ]}]}}
    r = requests.post(f"https://graph.facebook.com/v21.0/{phone_id}/messages",
      headers={"Authorization":f"Bearer {token}","Content-Type":"application/json"}, json=payload, timeout=20)
    r.raise_for_status()
    return True

def send_order_sms(order):
    # MSG91 Flow API: create an approved DLT transactional template/flow first.
    authkey = os.getenv("MSG91_AUTHKEY", "")
    flow_id = os.getenv("MSG91_ORDER_FLOW_ID", "")
    sender = os.getenv("MSG91_SENDER_ID", "")
    if not (authkey and flow_id and sender):
        app.logger.info("Order SMS not configured; set MSG91_ORDER_FLOW_ID and MSG91_SENDER_ID.")
        return False
    c = order.customer
    items = json.loads(order.items_json)
    product_lines = ", ".join([f'{i["name"]} x{i["qty"]}' for i in items])
    payload = {"flow_id": flow_id, "sender": sender, "mobiles": "91"+c.phone,
               "customer_name": c.name or "Customer", "order_number": order.order_number,
               "products": product_lines[:120], "total_amount": money(order.total_paise),
               "payment_status": order.payment_status}
    r = requests.post("https://api.msg91.com/api/v5/flow/",
        headers={"authkey": authkey, "Content-Type": "application/JSON"},
        json=payload, timeout=20)
    r.raise_for_status()
    return True

def order_confirmation(order):
    try:
        send_whatsapp(order)
    except Exception as e:
        app.logger.exception("WhatsApp notification failed: %s", e)
    try:
        send_order_sms(order)
    except Exception as e:
        app.logger.exception("Order SMS notification failed: %s", e)

@app.route("/")
def home():
    products = Product.query.filter_by(active=True).order_by(Product.id.desc()).all()
    return render_template("home.html", products=products)

@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    return render_template("product.html", product=product)

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        phone = "".join(ch for ch in request.form.get("phone","") if ch.isdigit())[-10:]
        if len(phone) != 10:
            flash("कृपया 10 अंकों का मोबाइल नंबर डालें।", "danger")
            return redirect(url_for("login"))
        code = f"{secrets.randbelow(1000000):06d}"
        otp = OTP(phone=phone, code_hash=generate_password_hash(code), expires_at=datetime.utcnow()+timedelta(minutes=5))
        db.session.add(otp); db.session.commit()
        try:
            send_otp(phone, code)
        except Exception:
            db.session.delete(otp); db.session.commit()
            flash("OTP भेजने में समस्या हुई। नंबर और SMS सेटिंग जाँचें।", "danger")
            return redirect(url_for("login"))
        session["otp_phone"] = phone
        flash("OTP भेज दिया गया है।", "success")
        return redirect(url_for("verify_otp"))
    return render_template("login.html")

@app.route("/verify-otp", methods=["GET","POST"])
def verify_otp():
    phone = session.get("otp_phone")
    if not phone: return redirect(url_for("login"))
    if request.method == "POST":
        code = request.form.get("otp","").strip()
        otp = OTP.query.filter_by(phone=phone).order_by(OTP.id.desc()).first()
        if not otp or otp.expires_at < datetime.utcnow() or otp.attempts >= 5 or not check_password_hash(otp.code_hash, code):
            if otp: otp.attempts += 1; db.session.commit()
            flash("OTP गलत या expire हो गया है।", "danger")
            return redirect(url_for("verify_otp"))
        customer = Customer.query.filter_by(phone=phone).first()
        if not customer:
            customer = Customer(phone=phone); db.session.add(customer); db.session.commit()
        db.session.delete(otp); db.session.commit()
        session.pop("otp_phone", None); session["customer_id"] = customer.id
        return redirect(request.args.get("next") or url_for("profile"))
    return render_template("verify.html", phone=phone)

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/profile", methods=["GET","POST"])
@login_required
def profile():
    customer = current_customer()
    if request.method == "POST":
        customer.name = request.form.get("name","").strip()
        customer.age = int(request.form["age"]) if request.form.get("age","").isdigit() else None
        customer.gender = request.form.get("gender","")
        customer.address = request.form.get("address","").strip()
        customer.city = request.form.get("city","").strip()
        customer.state = request.form.get("state","").strip()
        customer.pincode = request.form.get("pincode","").strip()
        db.session.commit()
        flash("प्रोफाइल सेव हो गई।", "success")
        return redirect(url_for("profile"))
    return render_template("profile.html", customer=customer)

@app.route("/cart")
def cart():
    cart_data = session.get("cart", {})
    rows=[]; subtotal=0
    for pid, qty in cart_data.items():
        p=Product.query.get(int(pid))
        if p and p.active:
            q=max(1,min(int(qty),p.stock))
            rows.append({"product":p,"qty":q,"line":p.price_paise*q})
            subtotal += p.price_paise*q
    return render_template("cart.html", rows=rows, subtotal=subtotal, prepaid_total=int(subtotal*.70))

@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_cart(product_id):
    p=Product.query.get_or_404(product_id)
    if not p.active or p.stock < 1:
        flash("यह प्रोडक्ट अभी उपलब्ध नहीं है।", "danger")
    else:
        cart_data=session.get("cart",{})
        cart_data[str(p.id)] = min(int(cart_data.get(str(p.id),0))+1,p.stock)
        session["cart"]=cart_data
        flash("प्रोडक्ट कार्ट में जोड़ दिया गया।","success")
    return redirect(request.referrer or url_for("home"))

@app.route("/cart/update", methods=["POST"])
def update_cart():
    cart_data=session.get("cart",{})
    for pid in list(cart_data):
        try:
            qty=int(request.form.get(f"qty_{pid}",0))
            p=Product.query.get(int(pid))
            if not p or qty<=0: cart_data.pop(pid,None)
            else: cart_data[pid]=min(qty,p.stock)
        except ValueError: pass
    session["cart"]=cart_data
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["GET","POST"])
@login_required
def checkout():
    rows=[]; subtotal=0
    for pid,qty in session.get("cart",{}).items():
        p=Product.query.get(int(pid))
        if p and p.active and p.stock >= int(qty):
            rows.append({"product":p,"qty":int(qty),"line":p.price_paise*int(qty)})
            subtotal += p.price_paise*int(qty)
    if not rows:
        flash("आपका कार्ट खाली है या स्टॉक उपलब्ध नहीं है।","warning"); return redirect(url_for("cart"))
    customer=current_customer()
    if request.method=="POST":
        if not customer.name or not customer.address or not customer.pincode:
            flash("पहले प्रोफाइल में नाम, पता और पिनकोड भरें।","warning"); return redirect(url_for("profile"))
        method=request.form.get("payment_method")
        if method not in ("cod","prepaid"): return redirect(url_for("checkout"))
        discount=int(subtotal*DISCOUNT) if method=="prepaid" else 0
        total=subtotal-discount
        order=Order(order_number="SS"+datetime.utcnow().strftime("%y%m%d")+secrets.token_hex(3).upper(),
          customer_id=customer.id,items_json=json.dumps([{"name":r["product"].name,"qty":r["qty"],"unit_price":r["product"].price_paise} for r in rows]),
          subtotal_paise=subtotal,discount_paise=discount,total_paise=total,payment_method=method,
          payment_status="pending" if method=="prepaid" else "cash_on_delivery")
        db.session.add(order); db.session.commit()
        if method=="cod":
            for r in rows: r["product"].stock -= r["qty"]
            db.session.commit(); session["cart"]={}; order_confirmation(order)
            return redirect(url_for("thank_you", order_id=order.id))
        # Create Razorpay order; do not mark paid until signature verification succeeds.
        key=os.getenv("RAZORPAY_KEY_ID",""); secret=os.getenv("RAZORPAY_KEY_SECRET","")
        if not key or not secret:
            db.session.delete(order); db.session.commit()
            flash("Prepaid payment चालू करने के लिए Razorpay API keys .env में सेट करें।","danger")
            return redirect(url_for("checkout"))
        try:
            from razorpay import Client
            rz=Client(auth=(key,secret))
            rz_order=rz.order.create({"amount":total,"currency":"INR","receipt":order.order_number,
                                      "notes":{"order_number":order.order_number}})
            order.razorpay_order_id=rz_order["id"]; db.session.commit()
            return render_template("pay.html", order=order, razorpay_key=key, razorpay_order_id=rz_order["id"], customer=customer)
        except Exception as e:
            app.logger.exception("Razorpay order creation failed")
            db.session.delete(order); db.session.commit()
            flash("Payment शुरू नहीं हो पाया। कृपया दोबारा कोशिश करें।","danger")
            return redirect(url_for("checkout"))
    return render_template("checkout.html", rows=rows, subtotal=subtotal, prepaid_total=int(subtotal*.70), customer=customer)

@app.route("/payment/verify", methods=["POST"])
@login_required
def payment_verify():
    data=request.get_json(force=True)
    order=Order.query.filter_by(razorpay_order_id=data.get("razorpay_order_id"), customer_id=current_customer().id).first_or_404()
    secret=os.getenv("RAZORPAY_KEY_SECRET","")
    body=f'{data.get("razorpay_order_id")}|{data.get("razorpay_payment_id")}'
    expected=hmac.new(secret.encode(),body.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,data.get("razorpay_signature","")):
        return jsonify({"ok":False,"message":"Payment signature verification failed"}),400
    if order.payment_status != "paid":
        order.payment_status="paid"; order.order_status="confirmed"
        for item in json.loads(order.items_json):
            p=Product.query.filter_by(name=item["name"]).first()
            if p: p.stock=max(0,p.stock-item["qty"])
        db.session.commit()
        session["cart"]={}
        order_confirmation(order)
    return jsonify({"ok":True,"redirect":url_for("thank_you",order_id=order.id)})

@app.route("/thank-you/<int:order_id>")
@login_required
def thank_you(order_id):
    order=Order.query.filter_by(id=order_id,customer_id=current_customer().id).first_or_404()
    return render_template("thank_you.html", order=order, items=json.loads(order.items_json))

@app.route("/my-orders")
@login_required
def my_orders():
    orders=Order.query.filter_by(customer_id=current_customer().id).order_by(Order.created_at.desc()).all()
    return render_template("orders.html",orders=orders)

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        if request.form.get("username")==os.getenv("ADMIN_USERNAME","admin") and check_password_hash(
          os.getenv("ADMIN_PASSWORD_HASH",generate_password_hash("change-me")),request.form.get("password","")):
            session["is_admin"]=True; return redirect(url_for("admin_dashboard"))
        flash("गलत Admin Login","danger")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin",None); return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    orders=Order.query.order_by(Order.created_at.desc()).limit(100).all()
    return render_template("admin.html",orders=orders,products=Product.query.order_by(Product.id.desc()).all(),
      customers=Customer.query.count(),sales=sum(o.total_paise for o in Order.query.filter_by(payment_status="paid").all()))

@app.route("/admin/product", methods=["POST"])
@admin_required
def admin_product():
    pid=request.form.get("id")
    p=Product.query.get(int(pid)) if pid else Product()
    p.name=request.form.get("name","").strip()
    p.description=request.form.get("description","").strip()
    p.price_paise=int(float(request.form.get("price","0"))*100)
    p.stock=max(0,int(request.form.get("stock","0")))
    p.image_url=request.form.get("image_url","").strip()
    p.active=True
    db.session.add(p); db.session.commit()
    flash("प्रोडक्ट सेव हो गया।","success"); return redirect(url_for("admin_dashboard"))

@app.route("/admin/product/<int:pid>/delete", methods=["POST"])
@admin_required
def delete_product(pid):
    p=Product.query.get_or_404(pid); p.active=False; db.session.commit()
    flash("प्रोडक्ट छिपा दिया गया।","success"); return redirect(url_for("admin_dashboard"))

@app.route("/admin/order/<int:oid>/status", methods=["POST"])
@admin_required
def update_order_status(oid):
    o=Order.query.get_or_404(oid)
    status=request.form.get("status")
    if status in ("placed","confirmed","processing","shipped","delivered","cancelled"):
        o.order_status=status; db.session.commit()
    return redirect(url_for("admin_dashboard"))

@app.route("/health")
def health(): return {"status":"ok"}

with app.app_context():
    db.create_all()
    if Product.query.count()==0:
        db.session.add_all([
          Product(name="Herbal Wellness Powder",description="हर्बल सामग्री वाला सामान्य वेलनेस पाउडर। उपयोग से पहले लेबल और विशेषज्ञ की सलाह पढ़ें।",price_paise=49900,image_url="https://images.unsplash.com/photo-1603909223429-69bb7101f420?w=800",stock=100),
          Product(name="Ayurvedic Herbal Oil",description="बाहरी उपयोग के लिए हर्बल ऑयल। पैक पर दिए निर्देशों के अनुसार उपयोग करें।",price_paise=34900,image_url="https://images.unsplash.com/photo-1608571423902-eed4a5ad8108?w=800",stock=100),
          Product(name="Herbal Tea Blend",description="हर्बल चाय मिश्रण। सामग्री और एलर्जी संबंधी जानकारी लेबल पर देखें।",price_paise=29900,image_url="https://images.unsplash.com/photo-1544787219-7f47esh?auto=format&fit=crop&w=800",stock=100)
        ])
        db.session.commit()

if __name__=="__main__":
    app.run(host="127.0.0.1",port=int(os.getenv("PORT",5000)),debug=os.getenv("FLASK_DEBUG","0")=="1")
