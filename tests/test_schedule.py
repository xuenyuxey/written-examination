from django.conf import settings


def test_periodic_tasks_are_configured():
    schedule = settings.CELERY_BEAT_SCHEDULE

    assert (
        schedule["rotate-instance-passwords"]["task"]
        == "apps.credentials.tasks.rotate_all_passwords"
    )
    assert (
        schedule["collect-daily-instance-stats"]["task"]
        == "apps.analytics.tasks.collect_daily_instance_stats"
    )
    assert schedule["rotate-instance-passwords"]["schedule"] is not None
    assert schedule["collect-daily-instance-stats"]["schedule"] is not None
