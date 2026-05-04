from flask import Flask, redirect, url_for, session as flask_session, render_template, request, jsonify, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from authlib.integrations.flask_client import OAuth
from werkzeug.middleware.proxy_fix import ProxyFix
from datetime import datetime, timedelta, date
import os
import secrets
import json
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.secret_key = os.getenv('SECRET_KEY', secrets.token_hex(32))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///study_tracker.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=os.getenv('GOOGLE_CLIENT_ID'),
    client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    picture = db.Column(db.String(300))
    daily_goal_minutes = db.Column(db.Integer, default=60)
    reminder_times = db.Column(db.String(200), default='09:00,20:00')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    sessions = db.relationship('StudySession', backref='user', lazy=True, cascade='all, delete-orphan')

    def get_id(self):
        return str(self.id)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def today_minutes(self):
        today = date.today()
        result = db.session.query(db.func.sum(StudySession.duration_minutes)).filter(
            StudySession.user_id == self.id,
            StudySession.end_time.isnot(None),
            db.func.date(StudySession.start_time) == today
        ).scalar()
        return result or 0

    def week_minutes(self):
        week_ago = datetime.utcnow() - timedelta(days=7)
        result = db.session.query(db.func.sum(StudySession.duration_minutes)).filter(
            StudySession.user_id == self.id,
            StudySession.end_time.isnot(None),
            StudySession.start_time >= week_ago
        ).scalar()
        return result or 0

    def streak_days(self):
        streak = 0
        check_date = date.today()
        while True:
            mins = db.session.query(db.func.sum(StudySession.duration_minutes)).filter(
                StudySession.user_id == self.id,
                StudySession.end_time.isnot(None),
                db.func.date(StudySession.start_time) == check_date
            ).scalar() or 0
            if mins > 0:
                streak += 1
                check_date -= timedelta(days=1)
            else:
                break
        return streak


class StudySession(db.Model):
    __tablename__ = 'study_sessions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    subject = db.Column(db.String(100), default='General Study')
    start_time = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    end_time = db.Column(db.DateTime)
    duration_minutes = db.Column(db.Integer)
    notes = db.Column(db.Text)


class Invitation(db.Model):
    __tablename__ = 'invitations'
    id = db.Column(db.Integer, primary_key=True)
    inviter_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    invitee_email = db.Column(db.String(120), nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)
    accepted = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Friendship(db.Model):
    __tablename__ = 'friendships'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    friend_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def _accept_invitation(invitation, invitee_user):
    invitation.accepted = True
    existing = Friendship.query.filter_by(
        user_id=invitation.inviter_id, friend_id=invitee_user.id
    ).first()
    if not existing:
        db.session.add(Friendship(user_id=invitation.inviter_id, friend_id=invitee_user.id))
        db.session.add(Friendship(user_id=invitee_user.id, friend_id=invitation.inviter_id))
    db.session.commit()


@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('login.html')


@app.route('/login')
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('login.html')


@app.route('/auth/google')
def auth_google():
    redirect_uri = url_for('auth_google_callback', _external=True, _scheme='https') if os.environ.get('RENDER') else url_for('auth_google_callback', _external=True)
    return google.authorize_redirect(redirect_uri)


@app.route('/auth/google/callback')
def auth_google_callback():
    try:
        token = google.authorize_access_token()
        user_info = token.get('userinfo')
    except Exception as e:
        print("OAuth ERROR:", str(e))
        flash('Google login failed. Please try again.', 'error')
        return redirect(url_for('login'))

    if not user_info:
        flash('Failed to retrieve user info from Google.', 'error')
        return redirect(url_for('login'))

    user = User.query.filter_by(google_id=user_info['sub']).first()
    if not user:
        user = User(
            google_id=user_info['sub'],
            email=user_info['email'],
            name=user_info['name'],
            picture=user_info.get('picture', '')
        )
        db.session.add(user)
        db.session.commit()

        invite_token = flask_session.pop('invite_token', None)
        if invite_token:
            invitation = Invitation.query.filter_by(token=invite_token, accepted=False).first()
            if invitation and invitation.invitee_email.lower() == user.email.lower():
                _accept_invitation(invitation, user)

    login_user(user)
    return redirect(url_for('dashboard'))


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))


@app.route('/dashboard')
@login_required
def dashboard():
    friendships = Friendship.query.filter_by(user_id=current_user.id).all()
    friends = [db.session.get(User, f.friend_id) for f in friendships]

    active_session = StudySession.query.filter_by(user_id=current_user.id, end_time=None).first()

    weekly_data = []
    for i in range(6, -1, -1):
        day = date.today() - timedelta(days=i)
        minutes = db.session.query(db.func.sum(StudySession.duration_minutes)).filter(
            StudySession.user_id == current_user.id,
            StudySession.end_time.isnot(None),
            db.func.date(StudySession.start_time) == day
        ).scalar() or 0
        weekly_data.append({'date': day.strftime('%a'), 'minutes': int(minutes)})

    recent_sessions = StudySession.query.filter_by(user_id=current_user.id) \
        .filter(StudySession.end_time.isnot(None)) \
        .order_by(StudySession.start_time.desc()) \
        .limit(10).all()

    return render_template('dashboard.html',
        user=current_user,
        friends=friends,
        active_session=active_session,
        weekly_data=json.dumps(weekly_data),
        recent_sessions=recent_sessions
    )


@app.route('/api/session/start', methods=['POST'])
@login_required
def start_session():
    active = StudySession.query.filter_by(user_id=current_user.id, end_time=None).first()
    if active:
        return jsonify({'session_id': active.id, 'start_time': active.start_time.isoformat(), 'already_active': True})

    data = request.json or {}
    sess = StudySession(
        user_id=current_user.id,
        subject=(data.get('subject') or 'General Study').strip(),
        start_time=datetime.utcnow()
    )
    db.session.add(sess)
    db.session.commit()
    return jsonify({'session_id': sess.id, 'start_time': sess.start_time.isoformat()})


@app.route('/api/session/stop', methods=['POST'])
@login_required
def stop_session():
    sess = StudySession.query.filter_by(user_id=current_user.id, end_time=None).first()
    if not sess:
        return jsonify({'error': 'No active session'}), 404

    data = request.json or {}
    sess.end_time = datetime.utcnow()
    sess.duration_minutes = max(1, int((sess.end_time - sess.start_time).total_seconds() / 60))
    sess.notes = data.get('notes', '')
    db.session.commit()

    return jsonify({
        'duration_minutes': sess.duration_minutes,
        'today_total': current_user.today_minutes(),
        'daily_goal': current_user.daily_goal_minutes
    })


@app.route('/api/stats')
@login_required
def get_stats():
    return jsonify({
        'today_minutes': current_user.today_minutes(),
        'week_minutes': current_user.week_minutes(),
        'daily_goal': current_user.daily_goal_minutes,
        'streak': current_user.streak_days(),
        'reminder_times': current_user.reminder_times
    })


@app.route('/api/goals', methods=['POST'])
@login_required
def update_goals():
    data = request.json or {}
    if 'daily_goal_minutes' in data:
        current_user.daily_goal_minutes = max(1, int(data['daily_goal_minutes']))
    if 'reminder_times' in data:
        current_user.reminder_times = data['reminder_times']
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/invite', methods=['POST'])
@login_required
def send_invite():
    data = request.json or {}
    email = data.get('email', '').strip().lower()

    if not email or '@' not in email:
        return jsonify({'error': 'A valid email address is required'}), 400
    if email == current_user.email.lower():
        return jsonify({'error': 'You cannot invite yourself'}), 400

    invited_user = User.query.filter_by(email=email).first()
    if invited_user:
        existing = Friendship.query.filter_by(user_id=current_user.id, friend_id=invited_user.id).first()
        if existing:
            return jsonify({'error': 'You are already study buddies with this person'}), 400

    token = secrets.token_urlsafe(32)
    invite = Invitation(inviter_id=current_user.id, invitee_email=email, token=token)
    db.session.add(invite)
    db.session.commit()

    invite_link = url_for('accept_invite', token=token, _external=True)
    return jsonify({'invite_link': invite_link})


@app.route('/invite/<token>')
def accept_invite(token):
    invitation = Invitation.query.filter_by(token=token, accepted=False).first()
    if not invitation:
        flash('This invitation link is invalid or has already been used.', 'error')
        return redirect(url_for('index'))

    if current_user.is_authenticated:
        if current_user.email.lower() == invitation.invitee_email.lower():
            _accept_invitation(invitation, current_user)
            flash('You are now study buddies!', 'success')
            return redirect(url_for('dashboard'))
        flash(f'This invite was sent to {invitation.invitee_email}. Please sign in with that account.', 'warning')
        return redirect(url_for('login'))

    flask_session['invite_token'] = token
    inviter = db.session.get(User, invitation.inviter_id)
    return render_template('login.html',
        invite_message=f"{inviter.name} invited you to StudyTrack! Sign in with {invitation.invitee_email} to join.")


@app.route('/api/leaderboard')
@login_required
def leaderboard():
    friendships = Friendship.query.filter_by(user_id=current_user.id).all()
    friend_ids = [f.friend_id for f in friendships] + [current_user.id]
    users = User.query.filter(User.id.in_(friend_ids)).all()

    board = sorted([{
        'name': u.name,
        'picture': u.picture or '',
        'today_minutes': u.today_minutes(),
        'week_minutes': u.week_minutes(),
        'streak': u.streak_days(),
        'is_me': u.id == current_user.id
    } for u in users], key=lambda x: x['week_minutes'], reverse=True)

    return jsonify(board)



# Initialize database tables on startup
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5000)
