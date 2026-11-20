from flask_login import UserMixin
from app.extensions import mongo, login_manager
from bson import ObjectId


class AdminUser(UserMixin):
    def __init__(self, user_data):
        self.id = str(user_data['_id'])
        self.email = user_data['email']
        self.name = user_data['name']
        self.role = user_data.get('role', 'admin')
        self.is_super_admin = user_data.get('is_super_admin', False)

    def get_id(self):
        return 'admin:' + self.id

    def __repr__(self):
        return '<AdminUser ' + self.email + '>'


@login_manager.user_loader
def load_user(user_id):
    if user_id.startswith('admin:'):
        actual_id = user_id[6:]
        try:
            user_data = mongo.db.admins.find_one({'_id': ObjectId(actual_id)})
            if user_data:
                return AdminUser(user_data)
        except Exception:
            pass
    elif user_id.startswith('worker:'):
        actual_id = user_id[7:]
        try:
            from app.models.worker import WorkerUser
            worker_data = mongo.db.workers.find_one({'_id': ObjectId(actual_id)})
            if worker_data and worker_data.get('status') == 'active':
                return WorkerUser(worker_data)
        except Exception:
            pass
    return None
