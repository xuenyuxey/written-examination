from django.core.management.base import BaseCommand, CommandError

from apps.analytics.tasks import collect_daily_instance_stats


class Command(BaseCommand):
    help = "按部门和集群统计实例数量；不传 --date 时统计今天"

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            dest="stat_date",
            help="统计日期，格式 YYYY-MM-DD，默认今天",
        )

    def handle(self, *args, **options):
        try:
            result = collect_daily_instance_stats(options.get("stat_date"))
        except ValueError as exc:
            raise CommandError(f"日期格式不正确，应为 YYYY-MM-DD: {exc}") from exc
        self.stdout.write(self.style.SUCCESS(f"统计完成: {result}"))
