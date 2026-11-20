from flask_login import UserMixin


class WorkerUser(UserMixin):
    def __init__(self, worker_data):
        self.id = str(worker_data['_id'])
        self.worker_id = worker_data.get('worker_id', '')
        self.full_name = worker_data.get('full_name', '')
        self.email = worker_data.get('email', '')
        self.phone = worker_data.get('phone', '')
        self.city = worker_data.get('city', '')
        self.status = worker_data.get('status', 'inactive')
        self.profile_picture = worker_data.get('profile_picture', None)
        self.skills = worker_data.get('skills', [])
        self.experience = worker_data.get('experience', '')
        self.availability = worker_data.get('availability', 'unavailable')
        self.daily_salary = worker_data.get('daily_salary', 0)
        self.hourly_salary = worker_data.get('hourly_salary', 0)
        self.salary_type = worker_data.get('salary_type', 'daily')

    def get_id(self):
        return 'worker:' + self.id

    def __repr__(self):
        return '<WorkerUser ' + self.worker_id + ' - ' + self.full_name + '>'
