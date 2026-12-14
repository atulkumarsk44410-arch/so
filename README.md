# SONU SHOP – Ayurvedic / Herbal E-commerce

Lightweight Flask + SQLite starter for Windows. Includes customer OTP login, profile, cart, COD, Razorpay prepaid checkout with 30% discount, order history, admin product/order management, and WhatsApp Cloud API template notification.

## Important before real customers
- This is a starter implementation, not a production-certified commerce platform.
- Configure real SMS OTP (MSG91), Razorpay, and WhatsApp Cloud API credentials.
- Do not collect card details yourself. Razorpay Checkout handles payment details.
- WhatsApp template must be approved by Meta and its parameter order must match the code.
- Add privacy policy, terms, refund/return, shipping, contact and grievance details before launch.
- Confirm applicable Indian laws, GST, FSSAI/AYUSH/labeling and advertising requirements for each product. Avoid unsubstantiated disease-treatment claims.
- Use HTTPS in production; set strong SECRET_KEY and admin password hash. SQLite is suitable for local testing/small starter deployments; use managed PostgreSQL for production.
- This starter does not include an SMS provider webhook, Razorpay webhook, inventory reservation, shipping integration, or email service. Reconcile payment status with Razorpay webhooks before accepting live orders at scale.

## 1. Windows installation
Install Python 3.11 or 3.12 (recommended), then open Command Prompt in this folder:

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` in Notepad. For local testing, keep payment and provider credentials blank. The OTP is printed in the Command Prompt as `[DEV ONLY]`; use it only on your own computer. Never deploy development OTP mode publicly.

Generate admin password hash:

```bat
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YourStrongAdminPassword'))"
```

Paste the printed hash into `ADMIN_PASSWORD_HASH` in `.env`. Change `ADMIN_USERNAME` too.

Run:

```bat
python app.py
```

Open http://127.0.0.1:5000

## 2. First test
1. Open site and select a product.
2. Add it to cart.
3. Login with a 10-digit phone number.
4. Read the development OTP in Command Prompt and enter it.
5. Complete profile (name, address, age, gender, city, state, PIN).
6. Place a COD test order. It will be saved and show thank-you page.
7. Visit `/admin/login` and sign in using values from `.env`.

## 3. Turn on OTP SMS (MSG91)
1. Create/verify a MSG91 account and complete sender/template setup as required.
2. Create an OTP template with the required OTP variable.
3. Put `MSG91_AUTHKEY` and `MSG91_TEMPLATE_ID` into `.env`.
4. Confirm the MSG91 OTP API payload and template configuration for your account/region. Test with your own number first.

## 4. Turn on Razorpay
1. Create a Razorpay account and complete KYC/business verification.
2. Start with Test Mode keys and place them in `.env`.
3. The checkout applies 30% off to prepaid only. The backend calculates the amount; never trust a browser-calculated total.
4. Test successful, failed, cancelled and duplicate payment flows.
5. Before live launch, add Razorpay webhooks (payment.captured / payment.failed), verify webhook signatures, and reconcile payments server-side. Do not fulfill an order based only on the browser callback.
6. Move to Live keys only after approval and testing.

## 5. WhatsApp Cloud API
1. Set up Meta Business Portfolio, WhatsApp Business Account and a phone number.
2. Create and get approval for a utility order-confirmation template with five body variables in this order: customer name, order number, products and quantities, total amount, payment status.
3. Put permanent/system-user access token, Phone Number ID and exact template name in `.env`.
4. This starter sends the template after COD order creation or prepaid payment signature verification. It logs a configuration message if WhatsApp is not configured. For SMS order updates, configure MSG91 Order Flow ID and Sender ID in `.env`; the flow must be an approved DLT transactional template with variables matching customer_name, order_number, products, total_amount and payment_status.
5. Ensure customer opt-in and follow WhatsApp messaging policies. Do not send marketing messages without required consent.

## 6. Admin
- URL: `/admin/login`
- Default username: `admin` (change it in `.env`)
- Admin password: set your own generated hash as described above.
- Add products with name, description, price, stock and image URL.
- Order status can be updated from the dashboard.

## 7. Deploy
Use a Python host that supports Flask and environment variables. Set:
- `gunicorn app:app`
- `SECRET_KEY`, `DATABASE_URL` (prefer PostgreSQL), admin hash, and provider secrets as environment variables.
- HTTPS domain and secure cookie settings (add `SESSION_COOKIE_SECURE=True` in production config).
Never upload `.env` to GitHub or share API keys in chat.

## Folder structure
```
sonu_shop/
  app.py
  requirements.txt
  .env.example
  .gitignore
  README.md
  templates/
  static/
```
