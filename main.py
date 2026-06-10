import hashlib
import pickle
import re
import sqlite3
from datetime import datetime
from urllib.parse import parse_qs, urlparse

import streamlit as st

try:
    import nltk
    from nltk.corpus import stopwords
    from nltk.tokenize import word_tokenize
except ImportError:
    nltk = None
    stopwords = None
    word_tokenize = None

try:
    from googleapiclient.discovery import build
except ImportError:
    build = None


DB_PATH = "app.db"
MODEL_PATH = "trained_models.pkl"
YOUTUBE_API_KEY = "AIzaSyB1yhn7k_RrV_KkPGL-NnYZcSTsl5YX9so"
MODEL_OPTIONS = {
    "Logistic Regression": "logistic_regression",
    "Support Vector Machine": "svm",
    "Naive Bayes": "naive_bayes",
    "XGBoost": "xgboost",
}


# =========================
# Database
# =========================

def get_connection():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_connection()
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

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            original_text TEXT NOT NULL,
            cleaned_text TEXT NOT NULL,
            model_name TEXT NOT NULL,
            sentiment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    conn.commit()
    conn.close()


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def register_user(username, email, password):
    conn = get_connection()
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
    conn = get_connection()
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


def save_prediction(user_id, original_text, cleaned_text, model_name, sentiment):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO predictions (
            user_id, original_text, cleaned_text, model_name, sentiment, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        original_text,
        cleaned_text,
        model_name,
        sentiment,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))
    conn.commit()
    conn.close()


def fetch_prediction_history(user_id, limit=50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT original_text, cleaned_text, model_name, sentiment, created_at
        FROM predictions
        WHERE user_id = ?
        ORDER BY datetime(created_at) DESC, id DESC
        LIMIT ?
    """, (user_id, limit))
    rows = cursor.fetchall()
    conn.close()
    return rows


def fetch_prediction_stats(user_id):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM predictions WHERE user_id = ?", (user_id,))
    total_predictions = cursor.fetchone()[0]

    cursor.execute("""
        SELECT sentiment, COUNT(*)
        FROM predictions
        WHERE user_id = ?
        GROUP BY sentiment
    """, (user_id,))
    sentiment_counts = dict(cursor.fetchall())

    cursor.execute("""
        SELECT model_name, COUNT(*)
        FROM predictions
        WHERE user_id = ?
        GROUP BY model_name
        ORDER BY COUNT(*) DESC, model_name ASC
        LIMIT 1
    """, (user_id,))
    top_model_row = cursor.fetchone()
    conn.close()

    return {
        "total_predictions": total_predictions,
        "sentiment_counts": sentiment_counts,
        "top_model": top_model_row[0] if top_model_row else "-",
    }


# =========================
# NLP / Models
# =========================

def has_nltk_resource(path):
    if nltk is None:
        return False
    try:
        nltk.data.find(path)
        return True
    except LookupError:
        return False


def get_stopword_set():
    if stopwords is None or not has_nltk_resource("corpora/stopwords"):
        return set()
    try:
        return set(stopwords.words("indonesian"))
    except LookupError:
        return set()


STOPWORD_SET = get_stopword_set()


def basic_tokenize(text):
    return re.findall(r"[a-z]+", text)


def tokenize_text(text):
    if word_tokenize is not None and has_nltk_resource("tokenizers/punkt"):
        try:
            return word_tokenize(text)
        except LookupError:
            pass
    return basic_tokenize(text)


@st.cache_resource(show_spinner=False)
def load_model_bundle():
    try:
        with open(MODEL_PATH, "rb") as file:
            loaded_models = pickle.load(file)
    except FileNotFoundError:
        return {
            "available": False,
            "error": f"Model file '{MODEL_PATH}' was not found.",
            "bundle": None,
        }
    except Exception as exc:
        return {
            "available": False,
            "error": f"Failed to load model file: {exc}",
            "bundle": None,
        }

    bundle = loaded_models if isinstance(loaded_models, dict) else {}
    return {
        "available": True,
        "error": None,
        "bundle": bundle,
    }


def get_mapping():
    model_bundle = load_model_bundle()
    if not model_bundle["available"]:
        return {}

    mapping = model_bundle["bundle"].get("mapping", {})
    return mapping if isinstance(mapping, dict) else {}


def preprocess(text):
    mapping = get_mapping()
    text = str(text).lower()
    text = re.sub(r"http\S+|www\S+|https\S+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\S*@\S*\s?", "", text)
    text = re.sub(r"@\w+", "", text)
    text = re.sub(r"[^a-z\s]", " ", text)
    words = tokenize_text(text)
    filtered_words = [w for w in words if w not in STOPWORD_SET]
    mapped_words = [mapping[w] if w in mapping else w for w in filtered_words]
    final_clean_words = [w for w in mapped_words if w.isalpha()]
    return " ".join(final_clean_words)


def resolve_model(bundle, model_name):
    if model_name == "naive_bayes":
        return bundle.get("naive_bayes_model")
    if model_name == "svm":
        return bundle.get("svm_model")
    if model_name == "xgboost":
        return bundle.get("xgb_model")
    if model_name == "logistic_regression":
        return bundle.get("logistic_model")
    return None


def predict_sentiment(text, model_name="logistic_regression"):
    model_bundle = load_model_bundle()
    if not model_bundle["available"]:
        raise RuntimeError(model_bundle["error"])

    bundle = model_bundle["bundle"]
    tfidf_vectorizer = bundle.get("tfidf_vectorizer")
    label_encoder = bundle.get("label_encoder")
    model = resolve_model(bundle, model_name)

    if tfidf_vectorizer is None:
        raise RuntimeError("Missing 'tfidf_vectorizer' in the model bundle.")
    if model is None:
        raise RuntimeError(f"Model '{model_name}' is not available in the model bundle.")

    cleaned_text = preprocess(text)
    if not cleaned_text.strip():
        raise ValueError("The text is empty after preprocessing. Please enter a richer comment.")

    vectorized_text = tfidf_vectorizer.transform([cleaned_text])

    raw_prediction = model.predict(vectorized_text)[0]
    if label_encoder is not None:
        try:
            prediction = label_encoder.inverse_transform([raw_prediction])[0]
        except Exception:
            prediction = raw_prediction
    else:
        prediction = raw_prediction

    return {
        "prediction": str(prediction),
        "cleaned_text": cleaned_text,
    }


# =========================
# YouTube
# =========================

def extract_video_id(video_input):
    value = str(video_input).strip()
    if not value:
        return None

    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return value

    parsed = urlparse(value)
    if parsed.hostname in {"youtu.be"}:
        candidate = parsed.path.strip("/")
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
            return candidate

    if parsed.hostname in {"www.youtube.com", "youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
            if video_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                return video_id
        if parsed.path.startswith("/shorts/") or parsed.path.startswith("/embed/"):
            candidate = parsed.path.strip("/").split("/")[-1]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
                return candidate

    return None


def build_youtube_client():
    if build is None:
        raise RuntimeError("google-api-python-client is not installed.")
    return build("youtube", "v3", developerKey=YOUTUBE_API_KEY)


@st.cache_data(show_spinner=False, ttl=600)
def fetch_video_comments(video_id, max_results):
    youtube = build_youtube_client()
    comments = []
    next_page_token = None

    while len(comments) < max_results:
        request_size = min(100, max_results - len(comments))
        response = youtube.commentThreads().list(
            part="snippet",
            videoId=video_id,
            maxResults=request_size,
            order="relevance",
            textFormat="plainText",
            pageToken=next_page_token
        ).execute()

        items = response.get("items", [])
        for item in items:
            snippet = item["snippet"]["topLevelComment"]["snippet"]
            comments.append({
                "author": snippet.get("authorDisplayName", "-"),
                "text": snippet.get("textDisplay", ""),
                "likes": snippet.get("likeCount", 0),
                "published_at": snippet.get("publishedAt", ""),
            })

        next_page_token = response.get("nextPageToken")
        if not next_page_token or not items:
            break

    return comments


def summarize_sentiments(rows):
    counts = {}
    for row in rows:
        label = row["Sentiment"]
        counts[label] = counts.get(label, 0) + 1
    return counts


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
        "last_prediction": None,
        "last_scan_result": None,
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
    st.session_state.last_prediction = None
    st.session_state.last_scan_result = None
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
        padding-top: 3.5rem;
        padding-bottom: 3.5rem;
        padding-left: 2rem;
        padding-right: 2rem;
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

    div[data-testid="stForm"] {
        border: none !important;
        padding: 0 !important;
        background: transparent !important;
    }

    div[data-testid="stTextInput"] label,
    div[data-testid="stTextArea"] label,
    div[data-testid="stSelectbox"] label {
        color: #e5e7eb !important;
        font-weight: 700 !important;
    }

    div[data-baseweb="input"],
    div[data-baseweb="select"] > div,
    div[data-testid="stTextArea"] textarea {
        background: #020b20 !important;
        border: 1px solid #334155 !important;
        border-radius: 18px !important;
        box-shadow: none !important;
    }

    div[data-testid="stTextArea"] {
        margin-bottom: 1.5rem !important;
    }

    div[data-testid="stSelectbox"] {
        margin-top: 0.5rem !important;
        margin-bottom: 2rem !important;
    }

    div[data-baseweb="input"] > div {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
    }

    div[data-baseweb="input"] input,
    div[data-testid="stTextArea"] textarea {
        background: transparent !important;
        color: #111827 !important;
        border: none !important;
        box-shadow: none !important;
    }

    div[data-testid="stTextArea"] textarea {
        background: #f8fafc !important;
        padding: 18px 20px !important;
        line-height: 1.7 !important;
        caret-color: #111827 !important;
    }

    div[data-testid="stTextArea"] textarea::placeholder {
        color: #6b7280 !important;
    }

    div[data-baseweb="select"] span,
    div[data-baseweb="select"] div {
        color: #f8fafc !important;
    }

    div[data-baseweb="input"] button {
        background: transparent !important;
        color: #94a3b8 !important;
        border: none !important;
        box-shadow: none !important;
    }

    div[data-baseweb="input"]:focus-within,
    div[data-testid="stTextArea"] textarea:focus {
        border: 1px solid #6366f1 !important;
        box-shadow: 0 0 0 1px rgba(99, 102, 241, 0.45) !important;
    }

    div[data-testid="stButton"] > button,
    div[data-testid="stFormSubmitButton"] > button {
        background: linear-gradient(90deg, #315efb, #7c3aed) !important;
        color: white !important;
        border: none !important;
        border-radius: 18px !important;
        padding: 12px 22px !important;
        font-weight: 800 !important;
        box-shadow: none !important;
        width: auto !important;
    }

    div[data-testid="stFormSubmitButton"] {
        margin-top: 0.5rem !important;
    }

    div[data-testid="stButton"] > button:hover,
    div[data-testid="stFormSubmitButton"] > button:hover {
        background: linear-gradient(90deg, #264bdb, #6d28d9) !important;
        color: white !important;
        border: none !important;
    }

    .empty-card,
    .panel-card,
    .metric-card,
    .prediction-card {
        background: rgba(7, 18, 45, 0.78);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 28px;
        box-shadow: 0 24px 70px rgba(0, 0, 0, 0.30);
    }

    .empty-card,
    .panel-card,
    .prediction-card {
        padding: 32px;
        margin-bottom: 1rem;
    }

    .metric-card {
        padding: 24px;
        min-height: 148px;
        margin-bottom: 1rem;
    }

    .empty-title,
    .section-title {
        font-size: 34px;
        font-weight: 900;
        margin-bottom: 10px;
        color: #f8fafc;
    }

    .empty-subtitle,
    .section-subtitle {
        font-size: 16px;
        color: #94a3b8;
        line-height: 1.7;
    }

    .metric-label {
        font-size: 13px;
        letter-spacing: 1.2px;
        text-transform: uppercase;
        color: #94a3b8;
        margin-bottom: 8px;
    }

    .metric-value {
        font-size: 34px;
        font-weight: 900;
        color: #f8fafc;
        margin-bottom: 6px;
    }

    .metric-note {
        color: #cbd5e1;
        font-size: 14px;
    }

    .sentiment-pill {
        display: inline-block;
        width: fit-content;
        padding: 8px 14px;
        border-radius: 999px;
        font-size: 14px;
        font-weight: 800;
        margin-bottom: 18px;
        border: 1px solid transparent;
    }

    .sentiment-positive {
        background: rgba(34, 197, 94, 0.12);
        color: #4ade80;
        border-color: rgba(74, 222, 128, 0.28);
    }

    .sentiment-negative {
        background: rgba(248, 113, 113, 0.12);
        color: #fca5a5;
        border-color: rgba(252, 165, 165, 0.28);
    }

    .sentiment-neutral {
        background: rgba(250, 204, 21, 0.12);
        color: #fde047;
        border-color: rgba(253, 224, 71, 0.28);
    }

    .result-text {
        font-size: 18px;
        color: #e2e8f0;
        line-height: 1.8;
        margin-bottom: 14px;
    }

    .code-chip {
        background: rgba(15, 23, 42, 0.88);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 18px;
        padding: 14px 16px;
        color: #cbd5e1;
        font-family: "SFMono-Regular", Consolas, monospace;
        font-size: 14px;
        line-height: 1.7;
        overflow-wrap: anywhere;
    }

    div[data-testid="stDataFrame"] {
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 24px;
        overflow: hidden;
    }

    @media (max-width: 768px) {
        .block-container {
            padding-left: 1rem;
            padding-right: 1rem;
        }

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

        .section-title,
        .empty-title {
            font-size: 28px;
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


def section_intro(title, subtitle):
    st.markdown(f"""
        <div class="panel-card">
            <div class="section-title">{title}</div>
            <div class="section-subtitle">{subtitle}</div>
        </div>
    """, unsafe_allow_html=True)


def metric_card(label, value, note):
    st.markdown(f"""
        <div class="metric-card">
            <div class="metric-label">{label}</div>
            <div class="metric-value">{value}</div>
            <div class="metric-note">{note}</div>
        </div>
    """, unsafe_allow_html=True)


def sentiment_css_class(sentiment):
    value = str(sentiment).strip().lower()
    if "pos" in value:
        return "sentiment-positive"
    if "neg" in value:
        return "sentiment-negative"
    return "sentiment-neutral"


def render_prediction_result(result):
    sentiment = result["prediction"]
    css_class = sentiment_css_class(sentiment)
    st.markdown(f"""
        <div class="prediction-card">
            <div class="sentiment-pill {css_class}">{sentiment}</div>
            <div class="section-title" style="font-size: 28px; margin-bottom: 12px;">Latest prediction</div>
            <div class="result-text"><strong>Model:</strong> {result["model_label"]}</div>
            <div class="result-text"><strong>Original comment:</strong> {result["original_text"]}</div>
            <div class="result-text"><strong>Cleaned text:</strong></div>
            <div class="code-chip">{result["cleaned_text"]}</div>
        </div>
    """, unsafe_allow_html=True)


def render_history_table(rows):
    headers = ["Original Text", "Cleaned Text", "Model", "Sentiment", "Created At"]
    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        headers[0]: st.column_config.TextColumn(headers[0], width="large"),
        headers[1]: st.column_config.TextColumn(headers[1], width="large"),
        headers[2]: st.column_config.TextColumn(headers[2], width="medium"),
        headers[3]: st.column_config.TextColumn(headers[3], width="small"),
        headers[4]: st.column_config.TextColumn(headers[4], width="medium"),
    })


def render_scan_table(rows):
    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        "Author": st.column_config.TextColumn("Author", width="medium"),
        "Comment": st.column_config.TextColumn("Comment", width="large"),
        "Cleaned Text": st.column_config.TextColumn("Cleaned Text", width="large"),
        "Sentiment": st.column_config.TextColumn("Sentiment", width="small"),
        "Likes": st.column_config.NumberColumn("Likes", width="small"),
        "Published At": st.column_config.TextColumn("Published At", width="medium"),
    })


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
    section_intro(
        "Sentiment prediction workspace",
        "Paste a YouTube comment, choose one of your trained models, and the app will preprocess the text before running inference."
    )

    stats = fetch_prediction_stats(st.session_state.user_id)
    metric_cols = st.columns(3, gap="large")
    with metric_cols[0]:
        metric_card("Total Predictions", stats["total_predictions"], "All predictions saved to your personal history")
    with metric_cols[1]:
        metric_card("Favorite Model", stats["top_model"], "The most-used model in your saved predictions")
    with metric_cols[2]:
        positive_total = stats["sentiment_counts"].get("positive", 0) + stats["sentiment_counts"].get("Positive", 0)
        metric_card("Positive Results", positive_total, "Helpful for spotting strong audience reactions")

    model_state = load_model_bundle()
    if not model_state["available"]:
        st.error(model_state["error"])
        st.info("Place your trained pickle file in the project root as 'trained_models.pkl' to enable inference.")
        return

    left_col, right_col = st.columns([1.1, 0.9], gap="large")

    with left_col:
        with st.form("prediction_form"):
            comment_text = st.text_area(
                "YouTube comment",
                placeholder="Paste a comment here, for example: videonya bagus banget dan sangat membantu",
                height=220
            )
            model_label = st.selectbox("Model", list(MODEL_OPTIONS.keys()), index=0)
            submitted = st.form_submit_button("Run sentiment analysis")

        if submitted:
            if not comment_text.strip():
                st.warning("Please enter a comment before running prediction.")
            else:
                try:
                    result = predict_sentiment(comment_text, MODEL_OPTIONS[model_label])
                    saved_result = {
                        "original_text": comment_text.strip(),
                        "cleaned_text": result["cleaned_text"],
                        "prediction": result["prediction"],
                        "model_label": model_label,
                    }
                    st.session_state.last_prediction = saved_result
                    save_prediction(
                        st.session_state.user_id,
                        saved_result["original_text"],
                        saved_result["cleaned_text"],
                        model_label,
                        saved_result["prediction"]
                    )
                    st.success("Prediction completed and saved to history.")
                except Exception as exc:
                    st.error(f"Prediction failed: {exc}")

    with right_col:
        if st.session_state.last_prediction:
            render_prediction_result(st.session_state.last_prediction)
        else:
            empty_page(
                "No prediction yet",
                "Run your first sentiment analysis to see the cleaned text and detected label here."
            )

    recent_history = fetch_prediction_history(st.session_state.user_id, limit=5)
    if recent_history:
        st.markdown("### Recent predictions")
        recent_rows = [
            {
                "Original Text": row[0],
                "Cleaned Text": row[1],
                "Model": row[2],
                "Sentiment": row[3],
                "Created At": row[4],
            }
            for row in recent_history
        ]
        render_history_table(recent_rows)


def history_page():
    section_intro(
        "Prediction history",
        "Every result you generate is stored here per account, so you can compare comments, models, and sentiment trends."
    )

    stats = fetch_prediction_stats(st.session_state.user_id)
    counts = stats["sentiment_counts"]

    metric_cols = st.columns(4, gap="large")
    with metric_cols[0]:
        metric_card("Saved Results", stats["total_predictions"], "Stored only for your current account")
    with metric_cols[1]:
        metric_card("Positive", counts.get("positive", 0) + counts.get("Positive", 0), "Positive sentiment count")
    with metric_cols[2]:
        metric_card("Negative", counts.get("negative", 0) + counts.get("Negative", 0), "Negative sentiment count")
    with metric_cols[3]:
        neutral_total = counts.get("neutral", 0) + counts.get("Neutral", 0)
        metric_card("Neutral", neutral_total, "Neutral sentiment count")

    history = fetch_prediction_history(st.session_state.user_id, limit=200)
    if not history:
        empty_page(
            "History is empty",
            "Your saved predictions will appear here after you analyze the first YouTube comment."
        )
        return

    rows = [
        {
            "Original Text": row[0],
            "Cleaned Text": row[1],
            "Model": row[2],
            "Sentiment": row[3],
            "Created At": row[4],
        }
        for row in history
    ]
    render_history_table(rows)


def youtube_scan_page():
    section_intro(
        "Scan YouTube video comments",
        "Paste one YouTube video URL or video ID, choose a model, and scan the top-level comments from that single video."
    )

    model_state = load_model_bundle()
    if not model_state["available"]:
        st.error(model_state["error"])
        st.info("Place your trained pickle file in the project root as 'trained_models.pkl' to enable comment scanning.")
        return

    if build is None:
        st.error("Package 'google-api-python-client' is not installed, so YouTube comment scanning is not available yet.")
        return

    left_col, right_col = st.columns([1.05, 0.95], gap="large")

    with left_col:
        with st.form("youtube_scan_form"):
            video_input = st.text_input(
                "YouTube video URL or ID",
                placeholder="https://www.youtube.com/watch?v=VIDEO_ID"
            )
            model_label = st.selectbox("Model for scanning", list(MODEL_OPTIONS.keys()), index=0, key="scan_model")
            max_comments = st.slider("Number of comments", min_value=10, max_value=100, value=30, step=10)
            scan_submitted = st.form_submit_button("Scan video comments")

        if scan_submitted:
            video_id = extract_video_id(video_input)
            if not video_id:
                st.error("Please enter a valid YouTube video URL or an 11-character video ID.")
            else:
                try:
                    with st.spinner("Fetching YouTube comments and running sentiment analysis..."):
                        comments = fetch_video_comments(video_id, max_comments)

                        if not comments:
                            st.warning("No top-level comments were found for this video.")
                        else:
                            scanned_rows = []
                            for comment in comments:
                                try:
                                    result = predict_sentiment(comment["text"], MODEL_OPTIONS[model_label])
                                    scanned_rows.append({
                                        "Author": comment["author"],
                                        "Comment": comment["text"],
                                        "Cleaned Text": result["cleaned_text"],
                                        "Sentiment": result["prediction"],
                                        "Likes": comment["likes"],
                                        "Published At": comment["published_at"],
                                    })
                                except ValueError:
                                    continue

                            st.session_state.last_scan_result = {
                                "video_id": video_id,
                                "model_label": model_label,
                                "rows": scanned_rows,
                            }

                            if not scanned_rows:
                                st.warning("Comments were fetched, but none could be processed by the current preprocessing pipeline.")
                            else:
                                st.success(f"Scanned {len(scanned_rows)} comments from video `{video_id}`.")
                except Exception as exc:
                    st.error(f"Failed to scan YouTube comments: {exc}")

    with right_col:
        scan_result = st.session_state.get("last_scan_result")
        if scan_result:
            sentiment_counts = summarize_sentiments(scan_result["rows"])
            metric_cols = st.columns(3, gap="medium")
            with metric_cols[0]:
                metric_card("Scanned Comments", len(scan_result["rows"]), f"Video ID: {scan_result['video_id']}")
            with metric_cols[1]:
                top_sentiment = max(sentiment_counts, key=sentiment_counts.get) if sentiment_counts else "-"
                metric_card("Dominant Sentiment", top_sentiment, f"Model: {scan_result['model_label']}")
            with metric_cols[2]:
                metric_card("Unique Labels", len(sentiment_counts), "Distinct sentiment labels found in this scan")
        else:
            empty_page(
                "No scan yet",
                "Run a YouTube scan to see the comment summary and sentiment breakdown for one video."
            )

    scan_result = st.session_state.get("last_scan_result")
    if scan_result and scan_result["rows"]:
        sentiment_counts = summarize_sentiments(scan_result["rows"])
        metric_cols = st.columns(4, gap="large")
        positive_total = sentiment_counts.get("positive", 0) + sentiment_counts.get("Positive", 0)
        negative_total = sentiment_counts.get("negative", 0) + sentiment_counts.get("Negative", 0)
        neutral_total = sentiment_counts.get("neutral", 0) + sentiment_counts.get("Neutral", 0)
        with metric_cols[0]:
            metric_card("Positive", positive_total, "Comments predicted as positive")
        with metric_cols[1]:
            metric_card("Negative", negative_total, "Comments predicted as negative")
        with metric_cols[2]:
            metric_card("Neutral", neutral_total, "Comments predicted as neutral")
        with metric_cols[3]:
            metric_card("Other Labels", len(scan_result["rows"]) - positive_total - negative_total - neutral_total, "Any labels outside positive, negative, neutral")

        st.markdown("### Scan results")
        render_scan_table(scan_result["rows"])


def dashboard_page():
    st.sidebar.title("🚀 Sentiment AI")

    selected = st.sidebar.radio(
        "Dashboard",
        ["Predict", "YouTube Scan", "History"]
    )

    st.sidebar.divider()
    st.sidebar.write(f"Logged in as **{st.session_state.username}**")
    st.sidebar.caption(f"Email: {st.session_state.email}")

    model_state = load_model_bundle()
    if model_state["available"]:
        st.sidebar.success("Model bundle ready")
    else:
        st.sidebar.warning("Model bundle missing")

    if st.sidebar.button("Logout"):
        logout()

    if selected == "Predict":
        predict_page()
    elif selected == "YouTube Scan":
        youtube_scan_page()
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
