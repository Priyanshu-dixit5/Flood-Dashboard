import os
import sys
from django.apps import AppConfig


class FloodDashboardConfig(AppConfig):
    name = 'flood_dashboard'

    def ready(self):
        enabled = os.getenv('ENABLE_SCHEDULER', 'True').strip().lower() in ('true', '1', 'yes')
        if not enabled:
            return

        # Skip scheduler during CLI management tasks that shouldn't spawn background jobs
        skip_commands = {
            'migrate', 'makemigrations', 'collectstatic', 'check',
            'test', 'shell', 'createsuperuser', 'showmigrations',
        }
        if any(cmd in sys.argv for cmd in skip_commands):
            return

        # In `manage.py runserver`, only start in the reloader worker (or when --noreload is set)
        if 'runserver' in sys.argv and '--noreload' not in sys.argv:
            if os.environ.get('RUN_MAIN') != 'true':
                return

        from . import scheduler
        scheduler.start()
