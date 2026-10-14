"""Local accounts, opaque browser sessions, and resource access policy."""
import argparse
import getpass
import hashlib
import hmac
import secrets
import sqlite3
from uuid import uuid4

from .config import Settings
from .errors import AppError
from .repositories import Repository

SESSION_SECONDS = 7 * 24 * 60 * 60
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
COOKIE_NAME = 'lectureflow_session'


def password_hash(password: str) -> str:
    if not 12 <= len(password) <= 256:
        raise ValueError('Mật khẩu cần từ 12 đến 256 ký tự.')
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return f'scrypt$16384$8$1${salt.hex()}${digest.hex()}'


def verify_password(password: str, stored: str) -> bool:
    try:
        name, n, r, p, salt, expected = stored.split('$')
        if name != 'scrypt' or (int(n), int(r), int(p)) != (16384, 8, 1) or len(password) > 256:
            return False
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(actual, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def create_user(self, email: str, password: str, role: str = 'user') -> dict:
        email = email.strip().lower()
        if role not in ('user', 'admin') or '@' not in email or len(email) > 254:
            raise ValueError('Email hoặc vai trò không hợp lệ.')
        hashed = password_hash(password)
        user = {'id': uuid4().hex, 'email': email, 'role': role, 'active': True}
        try:
            with self.repo.transaction() as db:
                first_admin = role == 'admin' and not db.execute(
                    "SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone()
                db.execute('INSERT INTO users VALUES (?,?,?,?,?,?)',
                           (user['id'], email, hashed, role, 1, self.repo.clock()))
                if first_admin:
                    # Existing demo records have no owner. Keep them private until the
                    # first administrator explicitly claims them during bootstrap.
                    for kind in ('lecture', 'upload'):
                        for record in self.repo.list(kind):
                            if not record.get('owner_id'):
                                record['owner_id'] = user['id']
                                self.repo.save(kind, record)
        except sqlite3.IntegrityError as exc:
            raise ValueError('Email đã tồn tại.') from exc
        return user

    def login(self, email: str, password: str) -> tuple[dict, str, str]:
        email = email.strip().lower()
        with self.repo.connect() as db:
            row = db.execute('SELECT id,email,password_hash,role,active FROM users WHERE email=?', (email,)).fetchone()
            attempts = db.execute('SELECT attempts,window_start,locked_until FROM login_failures WHERE email=?',
                                  (email,)).fetchone()
        if attempts and attempts[2] > self.repo.clock():
            raise AppError('LOGIN_RATE_LIMITED', 'Quá nhiều lần đăng nhập thất bại. Hãy thử lại sau.', status=429)
        if not row or not row[4] or not verify_password(password, row[2]):
            with self.repo.transaction() as db:
                now = self.repo.clock()
                previous = db.execute('SELECT attempts,window_start FROM login_failures WHERE email=?',
                                      (email,)).fetchone()
                count = previous[0] + 1 if previous and now - previous[1] < LOGIN_WINDOW_SECONDS else 1
                window_start = previous[1] if previous and now - previous[1] < LOGIN_WINDOW_SECONDS else now
                db.execute('INSERT OR REPLACE INTO login_failures VALUES (?,?,?,?)',
                           (email, count, window_start, now + LOGIN_WINDOW_SECONDS if count >= LOGIN_MAX_FAILURES else 0))
            raise AppError('INVALID_CREDENTIALS', 'Email hoặc mật khẩu không đúng.', status=401)
        user = {'id': row[0], 'email': row[1], 'role': row[3]}
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.repo.transaction() as db:
            db.execute('DELETE FROM login_failures WHERE email=?', (email,))
            db.execute('DELETE FROM sessions WHERE expires_at<=?', (self.repo.clock(),))
            db.execute('INSERT INTO sessions VALUES (?,?,?,?,?)',
                       (token_hash(token), user['id'], csrf, self.repo.clock() + SESSION_SECONDS, self.repo.clock()))
        return user, token, csrf

    def session(self, token: str | None) -> tuple[dict, str]:
        if not token:
            raise AppError('AUTH_REQUIRED', 'Cần đăng nhập.', status=401)
        with self.repo.connect() as db:
            row = db.execute('''SELECT u.id,u.email,u.role,s.csrf_token FROM sessions s
                JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?
                AND u.active=1''', (token_hash(token), self.repo.clock())).fetchone()
        if not row:
            raise AppError('AUTH_REQUIRED', 'Phiên đăng nhập đã hết hạn.', status=401)
        return {'id': row[0], 'email': row[1], 'role': row[2]}, row[3]

    def logout(self, token: str | None) -> None:
        if token:
            with self.repo.transaction() as db:
                db.execute('DELETE FROM sessions WHERE token_hash=?', (token_hash(token),))

    def set_password(self, email: str, password: str) -> None:
        email = email.strip().lower()
        hashed = password_hash(password)
        with self.repo.transaction() as db:
            row = db.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
            if not row:
                raise KeyError('Không tìm thấy tài khoản.')
            db.execute('UPDATE users SET password_hash=? WHERE id=?', (hashed, row[0]))
            db.execute('DELETE FROM sessions WHERE user_id=?', (row[0],))
            db.execute('DELETE FROM login_failures WHERE email=?', (email,))

    def disable_user(self, email: str) -> None:
        email = email.strip().lower()
        with self.repo.transaction() as db:
            row = db.execute('SELECT id,role,active FROM users WHERE email=?', (email,)).fetchone()
            if not row:
                raise KeyError('Không tìm thấy tài khoản.')
            if row[1] == 'admin' and row[2] and db.execute(
                "SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0] <= 1:
                raise ValueError('Không thể khóa quản trị viên cuối cùng.')
            db.execute('UPDATE users SET active=0 WHERE id=?', (row[0],))
            db.execute('DELETE FROM sessions WHERE user_id=?', (row[0],))

    def require_csrf(self, token: str | None, supplied: str | None) -> dict:
        user, expected = self.session(token)
        if not supplied or not hmac.compare_digest(expected, supplied):
            raise AppError('CSRF_REJECTED', 'Yêu cầu thiếu mã xác thực phiên.', status=403)
        return user

    def require(self, user: dict, kind: str, identifier: str) -> dict:
        if kind == 'job':
            with self.repo.connect() as db:
                row = db.execute('SELECT kind,target_id FROM jobs WHERE id=?', (identifier,)).fetchone()
            if not row:
                raise KeyError(identifier)
            target_kind = 'lecture' if row[0] == 'transcribe' else 'quiz'
            self.require(user, target_kind, row[1])
            return {'id': identifier}
        record = self.repo.get(kind, identifier)
        if kind == 'quiz':
            self.require(user, 'lecture', record['lecture_id'])
        elif kind == 'portal':
            self.require(user, 'lecture', record['lecture_id'])
        elif record.get('owner_id') != user['id'] and user['role'] != 'admin':
            raise KeyError(identifier)
        return record

    def visible(self, user: dict, kind: str) -> list[dict]:
        records = self.repo.list(kind)
        if user['role'] == 'admin':
            return records
        if kind == 'lecture':
            return [r for r in records if r.get('owner_id') == user['id']]
        if kind == 'quiz' or kind == 'portal':
            owned = {r['id'] for r in self.visible(user, 'lecture')}
            return [r for r in records if r.get('lecture_id') in owned]
        raise ValueError('Loại dữ liệu không hợp lệ.')


def main():
    parser = argparse.ArgumentParser(description='Create a local LectureFlow account')
    parser.add_argument('action', choices=['create-user', 'set-password', 'disable-user'])
    parser.add_argument('--email', required=True)
    parser.add_argument('--role', choices=['user', 'admin'], default='user')
    args = parser.parse_args()
    accounts = AuthService(Repository(Settings.load().data_dir / 'lectureflow.sqlite'))
    if args.action == 'disable-user':
        accounts.disable_user(args.email)
        print(f"Disabled account: {args.email}")
        return
    first = getpass.getpass('Password (12+ characters): ')
    second = getpass.getpass('Confirm password: ')
    if first != second:
        parser.error('Passwords do not match')
    if args.action == 'set-password':
        accounts.set_password(args.email, first)
        print(f"Updated password and revoked sessions: {args.email}")
    else:
        user = accounts.create_user(args.email, first, args.role)
        print(f"Created {user['role']} account: {user['email']}")


if __name__ == '__main__':
    main()
