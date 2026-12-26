from django.core.management.base import BaseCommand
from procurement.demo_seed import DEMO_EMAIL, ensure_demo_workspace


class Command(BaseCommand):
    help = "Menyiapkan akun demo Katering Berkah Cikarang beserta sampel siklus 5 tahap."

    def handle(self, *args, **options):
        user = ensure_demo_workspace()
        self.stdout.write(
            self.style.SUCCESS(
                f"Workspace demo siap: {user.kitchenprofile.kitchen_name} (Login: {DEMO_EMAIL} / kulakai2026)"
            )
        )
