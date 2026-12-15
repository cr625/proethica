from datetime import datetime, timezone, timedelta
from flask import Blueprint, request, render_template, redirect, url_for, flash, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from flask_wtf.csrf import generate_csrf
from urllib.parse import urlsplit
from app import db
from app.models.user import User
from app.forms import LoginForm
from app.utils.environment_auth import is_demo_user, is_production

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


def _local_redirect_path(target):
    """Return the path and query of a same-site redirect target, or None.

    Accepts a relative path or an absolute URL on this host, which is what the
    auth decorators send as ``next``. Browsers read a backslash as a slash and
    drop tabs and newlines, so ``/\\evil.com`` and ``/\\t/evil.com`` would
    otherwise reach another site as ``//evil.com``.
    """
    if not target or any(ord(char) < 32 or ord(char) == 127 for char in target):
        return None
    try:
        parts = urlsplit(target.replace('\\', '/'))
    except ValueError:
        return None
    if (parts.scheme or parts.netloc) and (
        parts.scheme not in ('http', 'https') or parts.netloc != request.host
    ):
        return None
    if not parts.path.startswith('/') or parts.path.startswith('//'):
        return None
    return parts.path + ('?' + parts.query if parts.query else '')


@auth_bp.get('/session')
def session_status():
    """Provide a fresh form token and the sign-in state for this client."""
    response = jsonify(csrf_token=generate_csrf(), authenticated=current_user.is_authenticated,
                       demo_readonly=is_demo_user(), login_required_for_writes=is_production())
    response.cache_control.no_store = True
    response.cache_control.private = True
    return response

# Marker cookie nginx checks (proxy_cache_bypass $cookie_proeth_auth) to
# skip the anonymous response cache for authenticated users. Value is not
# sensitive; presence alone is the signal.
_AUTH_MARKER_COOKIE = 'proeth_auth'
_AUTH_MARKER_REMEMBER_SECONDS = int(timedelta(days=365).total_seconds())


def _set_auth_marker(response, *, remember: bool):
    response.set_cookie(
        _AUTH_MARKER_COOKIE, '1',
        max_age=_AUTH_MARKER_REMEMBER_SECONDS if remember else None,
        httponly=True,
        samesite='Lax',
        path='/',
    )
    return response


def _clear_auth_marker(response):
    response.delete_cookie(_AUTH_MARKER_COOKIE, path='/')
    return response


def _log_auth_activity(action: str, user_id: int = None, username: str = None):
    """Log authentication activity."""
    try:
        from app.utils.activity_tracker import log_activity
        log_activity(
            action=action,
            category='auth',
            user_id=user_id,
            username=username,
            path=request.path,
            method=request.method,
            remote_addr=request.remote_addr,
            user_agent=request.headers.get('User-Agent', '')
        )
    except Exception:
        pass  # Don't break auth flow for logging

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Handle user login."""
    # Redirect if user is already logged in. Reapply the marker cookie in
    # case it has been lost (e.g., session predates the marker rollout).
    if current_user.is_authenticated:
        return _set_auth_marker(redirect(url_for('index.index')), remember=False)
    
    form = LoginForm()
    if form.validate_on_submit():
        # Find the user by username or email
        login_input = form.username.data
        user = User.query.filter(
            (User.username == login_input) | (User.email == login_input)
        ).first()
        
        # Check if user exists and password is correct
        if user and user.check_password(form.password.data):
            # Update login tracking
            user.last_login = datetime.now(timezone.utc)
            user.login_count = (user.login_count or 0) + 1
            db.session.commit()

            login_user(user, remember=form.remember_me.data)
            _log_auth_activity('Login', user_id=user.id, username=user.username)
            flash('Login successful!', 'success')
            
            # Redirect to the page the user was trying to access
            next_page = _local_redirect_path(request.args.get('next')) or url_for('index.index')
            return _set_auth_marker(
                redirect(next_page), remember=bool(form.remember_me.data)
            )
        else:
            flash('Invalid username or password', 'danger')
    
    return render_template('login.html', form=form)

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Registration is disabled - accounts are created by admin."""
    flash('Registration is currently closed. Please contact the administrator for an account.', 'info')
    return redirect(url_for('auth.login'))

@auth_bp.route('/logout')
@login_required
def logout():
    """Handle user logout."""
    _log_auth_activity('Logout', user_id=current_user.id, username=current_user.username)
    logout_user()
    flash('You have been logged out.', 'info')
    return _clear_auth_marker(redirect(url_for('index.index')))
