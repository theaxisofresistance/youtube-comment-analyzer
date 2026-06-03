import streamlit as st
import sqlite3
import hashlib
from datetime import datetime


# =========================
# Database
# =========================

def init_db():
    conn = sqlite3.connect("app.db")
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def register_user(username, email, password):
    conn = sqlite3.connect("app.db")
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO users (username, email, password, created_at)
            VALUES (?, ?, ?, ?)
        """, (
            username,
            email,
            hash_password(password),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))
        conn.commit()
        return True, "Account created successfully"
    except sqlite3.IntegrityError:
        return False, "Username or email already exists"
    finally:
        conn.close()


def login_user(username, password):
    conn = sqlite3.connect("app.db")
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, username, email
        FROM users
        WHERE username = ? AND password = ?
    """, (
        username,
        hash_password(password)
    ))

    user = cursor.fetchone()
    conn.close()
    return user


# =========================
# Session
# =========================

def init_session():
    defaults = {
        "logged_in": False,
        "user_id": None,
        "username": None,
        "email": None,
        "auth_page": "login",
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def logout():
    st.session_state.logged_in = False
    st.session_state.user_id = None
    st.session_state.username = None
    st.session_state.email = None
    st.session_state.auth_page = "login"
    st.rerun()


def go_to_login():
    st.session_state.auth_page = "login"
    st.rerun()


def go_to_register():
    st.session_state.auth_page = "register"
    st.rerun()


# =========================
# CSS
# =========================

def load_css():
    st.markdown("""
    <style>
    .stApp {
        background:
            radial-gradient(circle at top left, rgba(37, 99, 235, 0.18), transparent 28%),
            radial-gradient(circle at bottom right, rgba(124, 58, 237, 0.18), transparent 30%),
            linear-gradient(135deg, #020617 0%, #08142b 45%, #111827 100%);
        color: #f8fafc;
    }

    header[data-testid="stHeader"] {
        background: transparent;
    }

    .block-container {
        max-width: 1180px;
        padding-top: 3rem;
        padding-bottom: 3rem;
    }

    h1, h2, h3, h4, h5, h6, p, span, label {
        color: #f8fafc;
    }

    section[data-testid="stSidebar"] {
        background: #020617;
        border-right: 1px solid rgba(148, 163, 184, 0.14);
    }

    section[data-testid="stSidebar"] * {
        color: #e5e7eb !important;
    }

    .hero-box {
        min-height: 520px;
        display: flex;
        flex-direction: column;
        justify-content: center;
        background: rgba(7, 18, 45, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 30px;
        padding: 46px;
        box-shadow: 0 24px 70px rgba(0, 0, 0, 0.30);
    }

    .badge {
        display: inline-block;
        width: fit-content;
        padding: 8px 14px;
        border-radius: 999px;
        background: rgba(56, 189, 248, 0.10);
        color: #60a5fa;
        border: 1px solid rgba(96, 165, 250, 0.22);
        font-size: 14px;
        font-weight: 800;
        margin-bottom: 18px;
    }

    .hero-title {
        font-size: 58px;
        font-weight: 900;
        line-height: 1.05;
        letter-spacing: -1.5px;
        margin-bottom: 16px;
        background: linear-gradient(90deg, #60a5fa, #818cf8, #a855f7);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }

    .hero-subtitle {
        font-size: 17px;
        line-height: 1.75;
        color: #cbd5e1;
        max-width: 580px;
    }

    .form-title {
        font-size: 52px;
        font-weight: 900;
        line-height: 1.05;
        letter-spacing: -1px;
        color: #f8fafc;
        margin-top: 8px;
        margin-bottom: 10px;
    }

    .form-subtitle {
        color: #94a3b8;
        font-size: 17px;
        margin-bottom: 28px;
    }

    .switch-text {
        text-align: center;
        color: #94a3b8;
        font-size: 15px;
        margin-top: 28px;
        margin-bottom: 10px;
    }

    /* Remove form border */
    div[data-testid="stForm"] {
        border: none !important;
        padding: 0 !important;
        background: transparent !important;
    }

    /* Input label */
    div[data-testid="stTextInput"] label {
        color: #e5e7eb !important;
        font-weight: 700 !important;
    }

    /* Real input wrapper */
    div[data-baseweb="input"] {
        background: #020b20 !important;
        border: 1px solid #334155 !important;
        border-radius: 18px !important;
        box-shadow: none !important;
        min-height: 54px !important;
    }

    /* Inner wrapper */
    div[data-baseweb="input"] > div {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
    }

    /* Text input */
    div[data-baseweb="input"] input {
        background: transparent !important;
        color: #f8fafc !important;
        border: none !important;
        box-shadow: none !important;
        padding-left: 10px !important;
    }

    /* Password toggle button */
    div[data-baseweb="input"] button {
        background: transparent !important;
        color: #94a3b8 !important;
        border: none !important;
        box-shadow: none !important;
    }

    div[data-baseweb="input"] button:hover {
        background: transparent !important;
        color: #cbd5e1 !important;
    }

    /* Focus state */
    div[data-baseweb="input"]:focus-within {
        border: 1px solid #6366f1 !important;
        box-shadow: 0 0 0 1px rgba(99, 102, 241, 0.45) !important;
    }

    /* Buttons */
    div[data-testid="stButton"] > button {
        background: linear-gradient(90deg, #315efb, #7c3aed) !important;
        color: white !important;
        border: none !important;
        border-radius: 18px !important;
        padding: 12px 22px !important;
        font-weight: 800 !important;
        box-shadow: none !important;
        width: auto !important;
    }

    div[data-testid="stButton"] > button:hover {
        background: linear-gradient(90deg, #264bdb, #6d28d9) !important;
        color: white !important;
        border: none !important;
    }

    div[data-testid="stButton"] > button:focus {
        outline: none !important;
        box-shadow: none !important;
        border: none !important;
    }

    .empty-card {
        background: rgba(7, 18, 45, 0.78);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 28px;
        padding: 40px;
        min-height: 380px;
        box-shadow: 0 24px 70px rgba(0, 0, 0, 0.30);
    }

    .empty-title {
        font-size: 40px;
        font-weight: 900;
        margin-bottom: 10px;
        color: #f8fafc;
    }

    .empty-subtitle {
        font-size: 17px;
        color: #94a3b8;
    }

    @media (max-width: 768px) {
        .hero-box {
            min-height: auto;
            padding: 28px;
        }

        .hero-title {
            font-size: 38px;
        }

        .form-title {
            font-size: 38px;
        }
    }
    </style>
    """, unsafe_allow_html=True)


# =========================
# Components
# =========================

def hero_section(title, subtitle, badge):
    st.markdown(f"""
        <div class="hero-box">
            <div class="badge">{badge}</div>
            <div class="hero-title">{title}</div>
            <div class="hero-subtitle">{subtitle}</div>
        </div>
    """, unsafe_allow_html=True)


def empty_page(title, subtitle):
    st.markdown(f"""
        <div class="empty-card">
            <div class="empty-title">{title}</div>
            <div class="empty-subtitle">{subtitle}</div>
        </div>
    """, unsafe_allow_html=True)


# =========================
# Auth Pages
# =========================

def login_page():
    col1, col2 = st.columns([1.15, 0.85], gap="large")

    with col1:
        hero_section(
            title="The best Analyzer for Youtube comments",
            subtitle="We give you the best models for increase your branding",
            badge="🚀 Taher.AI"
        )

    with col2:
        st.markdown('<div class="form-title">Welcome back</div>', unsafe_allow_html=True)
        st.markdown('<div class="form-subtitle">Login to your account</div>', unsafe_allow_html=True)

        username = st.text_input("Username", key="login_username")
        password = st.text_input("Password", type="password", key="login_password")

        left_space, right_btn = st.columns([3.2, 1])

        with right_btn:
            if st.button("Login", key="login_button"):
                if not username or not password:
                    st.error("Please fill in all fields")
                else:
                    user = login_user(username, password)
                    if user:
                        st.session_state.logged_in = True
                        st.session_state.user_id = user[0]
                        st.session_state.username = user[1]
                        st.session_state.email = user[2]
                        st.rerun()
                    else:
                        st.error("Invalid username or password")

        st.markdown('<div class="switch-text">Do not have an account?</div>', unsafe_allow_html=True)

        center1, center2, center3 = st.columns([0.6, 1, 0.5])
        with center2:
            if st.button("Create an account", key="to_register"):
                go_to_register()


def register_page():
    col1, col2 = st.columns([1.15, 0.85], gap="large")

    with col1:
        hero_section(
            title="Start your Taher Dashboard.",
            subtitle="Create an account to access your ML dashboard with our the best prediction models.",
            badge="✨ Create Account"
        )

    with col2:
        st.markdown('<div class="form-title">Create account</div>', unsafe_allow_html=True)
        st.markdown('<div class="form-subtitle">Register your new account</div>', unsafe_allow_html=True)

        username = st.text_input("Username", key="register_username")
        email = st.text_input("Email", key="register_email")
        password = st.text_input("Password", type="password", key="register_password")
        confirm_password = st.text_input("Confirm Password", type="password", key="register_confirm_password")

        left_space, right_btn = st.columns([2.8, 1])

        with right_btn:
            if st.button("Register", key="register_button"):
                if not username or not email or not password or not confirm_password:
                    st.error("Please fill in all fields")
                elif password != confirm_password:
                    st.error("Passwords do not match")
                elif len(password) < 6:
                    st.error("Password must be at least 6 characters")
                else:
                    success, message = register_user(username, email, password)
                    if success:
                        st.success(message)
                        st.info("You can now login")
                    else:
                        st.error(message)

        st.markdown('<div class="switch-text">Already have an account?</div>', unsafe_allow_html=True)

        center1, center2, center3 = st.columns([1, 1, 1])
        with center2:
            if st.button("Back to login", key="to_login"):
                go_to_login()


# =========================
# Dashboard
# =========================

def predict_page():
    empty_page(
        title="Predict",
        subtitle="Empty content. Add your YouTube comment sentiment prediction form here later."
    )


def history_page():
    empty_page(
        title="History",
        subtitle="Empty content. Add your prediction history table here later."
    )


def dashboard_page():
    st.sidebar.title("🚀 Sentiment AI")

    selected = st.sidebar.radio(
        "Dashboard",
        ["Predict", "History"]
    )

    st.sidebar.divider()
    st.sidebar.write(f"Logged in as **{st.session_state.username}**")

    if st.sidebar.button("Logout"):
        logout()

    if selected == "Predict":
        predict_page()
    else:
        history_page()


# =========================
# Main
# =========================

def main():
    st.set_page_config(
        page_title="YouTube Sentiment AI",
        page_icon="🚀",
        layout="wide",
        initial_sidebar_state="collapsed"
    )

    init_db()
    init_session()
    load_css()

    if st.session_state.logged_in:
        dashboard_page()
    else:
        if st.session_state.auth_page == "login":
            login_page()
        else:
            register_page()


if __name__ == "__main__":
    main()